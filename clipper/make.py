import os
import random
"""Find new VODs, cut the best moments into vertical clips, push them to the queue.

Run by .github/workflows/make-clips.yml.
"""
import json
import shutil
import sys
import time
from pathlib import Path
from urllib.parse import urljoin

import requests

from . import analyze, edit, popular
from .common import (log_error, make_thumb, switch, STATE_FILE, WORK, ensure_queue_release, load_config, load_state,
                     queued_clip_count, run, save_state, ytdlp_base)


def list_vods(url, n):
    # Kick's JSON sometimes times out ("Read timed out"): try again a few times
    # before giving up, so one slow answer doesn't cost a whole run for the streamer.
    out, last = None, None
    for attempt in range(1, 4):
        try:
            out = run(ytdlp_base() + ["--extractor-retries", "3", "--flat-playlist", "-J",
                                      "--playlist-end", n, url], capture=True, timeout=300)
            break
        except RuntimeError as e:
            last = e
            if attempt < 3:
                print(f"listing failed (try {attempt}/3), retrying: {str(e)[:120]}", file=sys.stderr)
                time.sleep(10 * attempt)
    if out is None:
        raise last
    entries = json.loads(out).get("entries") or []
    vods = []
    for e in entries:
        vid = e.get("id")
        link = e.get("url") or e.get("webpage_url")
        if vid and link:
            vods.append({"id": str(vid), "url": link, "title": e.get("title", ""),
                         "duration": float(e.get("duration") or 0)})
    return vods


def vod_duration(url):  # kept for compatibility
    out = run(ytdlp_base() + ["-J", "--no-playlist", url], capture=True)
    info = json.loads(out)
    return float(info.get("duration") or 0)


def kick_fix(url):
    """Kick's CDN now serves HLS segments without a file extension; new ffmpeg
    refuses them ("not in allowed_segment_extensions") unless told not to."""
    return ["--downloader-args", "ffmpeg_i:-extension_picky 0"] if "kick.com" in url else []


def _download(cmd, find, tries=3, timeout=None):
    """Run yt-dlp until it writes a non-empty file. Kick sometimes hands out a
    playlist that ffmpeg can't seek in ("Output file is empty, nothing was
    encoded") and a fresh request usually gets a working one."""
    for attempt in range(1, tries + 1):
        for f in find():
            f.unlink(missing_ok=True)
        run(cmd, timeout=timeout)
        files = [f for f in find() if f.stat().st_size > 20_000]
        if files:
            return files[0]
        print(f"download came back empty (try {attempt}/{tries})", file=sys.stderr)
        time.sleep(5 * attempt)
    raise RuntimeError("download came back empty after retries")


def section_timeout(start, end):
    """Short pieces finish in a minute or two. Twitch recordings that aren't closed yet
    can make ffmpeg wait forever (20 Dec: 2 x 25 min lost), so give up sooner on those."""
    # longer pieces get 15 min (was the 25 min default, which cost 2 x 25 min on 20 Dec)
    return 480 if end - start <= 600 else 900


def download_audio(url, start, end, folder):
    # Kick VODs that jump between two CDNs mid-stream break when ffmpeg copies the
    # audio into .mp4 ("Error parsing ADTS frame header"). The audio is only used
    # for transcription, so save it as MPEG-TS, which takes the jump fine.
    ts = ["--hls-use-mpegts"] if "kick.com" in url else []
    cmd = ytdlp_base() + kick_fix(url) + ts + ["-f", "bestaudio/worst",
                        "--download-sections", f"*{start:.0f}-{end:.0f}",
                        "-o", str(folder / "audio.%(ext)s"), url]
    return _download(cmd, lambda: list(folder.glob("audio.*")),
                     timeout=section_timeout(start, end))


def download_section(url, start, end, dst):
    cmd = ytdlp_base() + kick_fix(url) + [
        "-f", "bv*[height<=1080]+ba/b[height<=1080]/b",
        "--download-sections", f"*{start:.1f}-{end:.1f}",
        "--force-keyframes-at-cuts", "--merge-output-format", "mp4",
        "-o", str(dst), url]
    try:
        return _download(cmd, lambda: [dst] if dst.exists() else [],
                         timeout=section_timeout(start, end))
    except RuntimeError as e:
        if "kick.com" not in url or "came back empty" not in str(e):
            raise
        print("Kick stream starts with an inserted part; cutting from its playlist instead", file=sys.stderr)
        return download_kick_section(url, start, end, dst)


def trim_playlist(text, base, start, end, margin=12):
    """Keep only the HLS segments around start..end. Returns (playlist, seconds skipped)."""
    head, segs, tags, pos, part = [], [], [], 0.0, 0
    for line in (x.strip() for x in text.splitlines()):
        if not line or line == "#EXT-X-ENDLIST":
            continue
        if not line.startswith("#"):
            dur = next(float(t[8:].split(",")[0]) for t in tags if t.startswith("#EXTINF:"))
            segs.append((pos, pos + dur, part, tags + [urljoin(base, line)]))
            pos, tags = pos + dur, []
        elif line == "#EXT-X-DISCONTINUITY":
            part += 1
        elif line.startswith(("#EXTM3U", "#EXT-X-VERSION", "#EXT-X-TARGETDURATION", "#EXT-X-MEDIA-SEQUENCE",
                              "#EXT-X-PLAYLIST-TYPE", "#EXT-X-INDEPENDENT")):
            head.append(line)
        else:
            tags.append(line)
    keep = [s for s in segs if s[1] > start - margin and s[0] < end + margin]
    # never mix two parts: each has its own clock. Use the part the clip ends in.
    last = [s for s in keep if s[0] < end]
    if not last:
        raise RuntimeError("clip is outside the Kick playlist")
    keep = [s for s in keep if s[2] == last[-1][2]]
    return "\n".join(head + [x for s in keep for x in s[3]] + ["#EXT-X-ENDLIST", ""]), keep[0][0]


def download_kick_section(url, start, end, dst):
    """Some Kick VODs start with a short inserted part whose clock differs from the stream's
    (always the case for lux27, Dec 2026). ffmpeg then seeks to the wrong time and writes an
    empty file. Cut from a playlist with only the needed segments, which has one clock."""
    link = run(ytdlp_base() + ["-f", "b[height<=1080]/b", "-g", url], capture=True).strip().splitlines()[0]
    r = requests.get(link, timeout=60)
    r.raise_for_status()
    text, skipped = trim_playlist(r.text, r.url, start, end)
    m3u8 = dst.with_suffix(".m3u8")
    m3u8.write_text(text)
    try:
        run(["ffmpeg", "-y", "-v", "error", "-protocol_whitelist", "file,crypto,data,http,https,tcp,tls",
             "-allowed_extensions", "ALL", "-extension_picky", "0", "-ss", f"{max(start - skipped, 0):.2f}",
             "-i", m3u8, "-t", f"{end - max(start, skipped):.2f}", "-c:v", "libx264", "-preset", "veryfast",
             "-crf", "18", "-c:a", "aac", "-b:a", "160k", dst], timeout=600)
    finally:
        m3u8.unlink(missing_ok=True)
    if not dst.exists() or dst.stat().st_size < 20_000:
        raise RuntimeError("download came back empty after retries (playlist cut too)")
    return dst


def lang_cfg(cfg, streamer):
    """Non-English streamers (language: sr): multilingual Whisper models, Serbian text."""
    lang = streamer.get("language")
    if not lang:
        return cfg
    return dict(cfg, language=lang, whisper_model=streamer.get("whisper_model", "small"),
                caption_model=streamer.get("caption_model", "large-v3-turbo"),   # subtitles: accurate model
                chunk_hours=streamer.get("chunk_hours", 1.5),
                look_back_vods=streamer.get("look_back_vods", cfg.get("look_back_vods", 2)),
                clips_per_vod=streamer.get("clips_per_vod", 2))   # only the best moments


def clip_words(path, cfg, streamer=None):
    """Word-level captions for one short clip. Uses a more accurate model than the
    long-stream transcript, and primes it with names and GTA words so they're
    spelled right."""
    model = analyze.whisper_model(cfg.get("caption_model", "small.en"))
    names = ", ".join(x.get("credit", x["name"]) for x in cfg["streamers"])
    prompt = (f"{streamer.get('credit', '') if streamer else ''} streaming GTA 6. "
              f"{names}. Vice City, Leonida, Jason, Lucia, chat, bro, cops, mission.")
    if cfg.get("language") == "sr":
        prompt = (f"{streamer.get('credit', '') if streamer else ''} strimuje. "
                  "Srpski, latinica. Brate, čet, aj, ajde, šta, kako, jao.")
    segments, _ = model.transcribe(
        analyze.load_audio_16k(path), language=cfg.get("language"), word_timestamps=True,
        beam_size=5, vad_filter=True, condition_on_previous_text=False,
        initial_prompt=prompt)
    # drop words whisper is unsure about (often game audio / music, not the streamer)
    return [(w.start, w.end, w.word) for s in segments for w in (s.words or [])
            if getattr(w, "probability", 1.0) >= (0.25 if cfg.get("language") else 0.4)]


def media_duration(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "csv=p=0", path], capture=True)
    return float(out.strip())


def process_window(streamer, vod, start, end, cfg):
    """Clip the part of a VOD between start and end (seconds)."""
    folder = WORK / vod["id"]
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    credit = streamer.get("credit") or "@" + streamer["name"]

    audio = download_audio(vod["url"], start, end, folder)
    transcript = analyze.build_transcript(audio, cfg, offset=start)
    (folder / "transcript.txt").write_text(transcript)
    clips = analyze.pick_clips(transcript, cfg, credit, end, window_start=start,
                               focus=streamer.get("focus", "(any game, IRL or just chatting)"))
    print(f"picked {len(clips)} clips")
    audio.unlink(missing_ok=True)

    stamp = time.strftime("%Y%m%d%H%M%S", time.gmtime())
    made = 0
    for i, c in enumerate(clips):
        base = f"{stamp}_{i:02d}_{streamer['name']}_{vod['id']}_{int(start)}"
        made += render_clip(streamer, vod["url"], c, folder, base, cfg)
    shutil.rmtree(folder, ignore_errors=True)
    return f"ok:{made}"


def render_clip(streamer, url, c, folder, base, cfg):
    """Download, caption, edit and queue one clip. Returns 1 on success."""
    credit = streamer.get("credit") or "@" + streamer["name"]
    # hook A/B test: half the clips use the second hook style; the report compares them
    c = dict(c, hook_style="A")
    if c.get("hook_b") and random.random() < cfg.get("hook_ab_share", 0.5):
        c.update(hook=c["hook_b"], hook_style="B")
    try:
        raw = download_section(url, c["start"], c["end"], folder / f"{base}_raw.mp4")
        words = clip_words(raw, cfg, streamer)
        if streamer.get("skip_gambling"):
            from . import gambling
            said = gambling.words(c["hook"], c.get("title"), c.get("caption"), " ".join(w[2].strip() for w in words))
            if said or gambling.on_screen(raw, c["end"] - c["start"], cfg):
                print(f"clip {base} skipped: gambling ({said or 'on screen'})")
                raw.unlink(missing_ok=True)
                return 0
        safe = None
        if switch("clip_safety"):        # AI: wide or vertical frame, blur risky areas, skip unsafe clips
            from . import safety
            safe = safety.check(raw, c["end"] - c["start"], cfg)
            print(f"clip {base} safety: {safe}")
            if safe and safe["skip"]:
                print(f"clip {base} skipped: not safe to post ({safe['why']})")
                raw.unlink(missing_ok=True)
                return 0
        # owner's rule: check subtitles + texts before they go on the video
        from . import captions
        ctx = (f"{credit} livestream clip. {streamer.get('focus', '')} Tag: {streamer.get('tag', '')}. "
               f"Names that may appear: {', '.join(x.get('credit', x['name']) for x in cfg['streamers'])}")
        words, texts, check = captions.proofread(
            words, cfg.get("language") or "en", cfg, ctx,
            {k: c.get(k) for k in ("hook", "title", "caption", "comment")})
        c.update(texts)
        c["caption_check"] = check
        peak = c["peak"] - c["start"] if c.get("peak") else None
        from .style import extras          # A B E F G H edits (owner, 24 Dec)
        look = extras(c["hook"], credit, words, cfg.get("language") or "en", cfg)
        out, layout = edit.render(raw, folder / f"{base}.mp4", words, c["hook"], credit,
                                  peak=peak, facecam=streamer.get("facecam"),
                                  streamer=streamer.get("cam_key", streamer["name"]),
                                  tag=streamer.get("tag", ""), safety=safe, style=look)
        meta = dict(c, credit=credit, streamer=streamer["name"], vod=url, layout=layout,
                    safety=safe, style=look,
                    cover_ms=getattr(edit.render, "cover_ms", 500),
                    said=" ".join(w[2].strip() for w in words)[:700],   # real words, for the AI Creator + Checker
                    duration=round(c["end"] - c["start"], 1) if c.get("end") and c.get("start") is not None else None,
                    made_at=int(time.time()))
        if streamer.get("tags") is not None:   # own hashtags (e.g. Balkan account)
            meta["tags"] = streamer["tags"]
        (folder / f"{base}.json").write_text(json.dumps(meta, indent=2))
        thumb = make_thumb(out, meta["cover_ms"])
        run(["gh", "release", "upload", "queue", out, folder / f"{base}.json",
             *([thumb] if thumb else []), "--clobber"])
        raw.unlink(missing_ok=True)
        return 1
    except Exception as e:  # one bad clip shouldn't kill the run
        print(f"clip {base} failed: {str(e)[:500]}", file=sys.stderr)
        log_error("clips", f"clip {base}: {e}")
        return 0


def process_moment(streamer, m, cfg, index):
    """Cut the best 15-35 s from one popular stretch of a stream."""
    folder = WORK / f"m{index}"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    credit = streamer.get("credit") or "@" + streamer["name"]
    audio = download_audio(m["url"], m["start"], m["end"], folder)
    transcript = analyze.build_transcript(audio, cfg, offset=m["start"])
    clips = analyze.pick_clips(transcript, cfg, credit, m["end"], window_start=m["start"],
                               focus=streamer.get("focus", "(any game, IRL or just chatting)"),
                               n=1, hint=m["hint"])
    if not clips:
        return 0
    c = dict(clips[0], source=m["source"], popularity=m["score"])
    stamp = time.strftime("%Y%m%d%H%M%S", time.gmtime())
    base = f"{stamp}_{index:02d}_{streamer['name']}_{m['vod']}_{int(c['start'])}"
    made = render_clip(streamer, m["url"], c, folder, base, cfg)
    shutil.rmtree(folder, ignore_errors=True)
    return made


def api_failure(e):
    """True for errors from the Claude API or the network (outage, rate limit,
    billing): the footage itself is fine, so it should be tried again later
    instead of being marked as done."""
    from .llm import LLMError
    if isinstance(e, (requests.ConnectionError, requests.Timeout, LLMError)):
        return True
    resp = getattr(e, "response", None)
    return isinstance(e, requests.HTTPError) and resp is not None and \
        "api.anthropic.com" in str(getattr(resp, "url", ""))


def overlaps(m, done_windows):
    for a, b in done_windows.get(m["vod"], []):
        inter = min(b, m["end"]) - max(a, m["start"])
        if inter > 0.4 * (m["end"] - m["start"]):
            return True
    return False


def clip_popular(streamer, need, state, cfg):
    """Make up to `need` clips from the most popular moments. Returns clips made."""
    done = set(state.setdefault("moments_done", []))
    windows = state.setdefault("moment_windows", {})
    try:
        moments = popular.popular_moments(streamer)
    except Exception as e:
        print(f"{streamer['name']}: popularity lookup failed: {e}", file=sys.stderr)
        return 0
    fresh = [m for m in moments if m["key"] not in done and not overlaps(m, windows)]
    print(f"{streamer['name']}: {len(moments)} popular moments, {len(fresh)} new")
    made = 0
    stuck = set()   # streams whose download hung in this run
    for i, m in enumerate(fresh[: cfg.get("moments_per_run", 5)]):
        if made >= need:
            break
        if m["vod"] in stuck:     # not marked as done, so the next run tries it again
            continue
        if overlaps(m, windows):  # same moment as one clipped earlier in this run
            continue
        print(f"== {streamer['name']} popular ({m['source']}, score {m['score']:.0f}): "
              f"{m['hint'][:80]}")
        who = streamer
        if m.get("credit"):  # pooled account: credit the streamer in this moment
            who = dict(streamer, credit=m["credit"], cam_key=m.get("login", streamer["name"]))
        try:
            made += process_moment(who, m, cfg, i)
        except Exception as e:
            print(f"moment failed: {str(e)[:300]}", file=sys.stderr)
            log_error(f"clips/{streamer['name']}", f"moment: {e}")
            if "timed out after" in str(e):
                stuck.add(m["vod"])
            if api_failure(e):
                continue  # try this moment again next run
        state["moments_done"] = (state["moments_done"] + [m["key"]])[-500:]
        windows.setdefault(m["vod"], []).append([m["start"], m["end"]])
        windows[m["vod"]] = windows[m["vod"]][-100:]
        save_state(state)
    return made


def next_window(vod, duration, progress, cfg):
    """Newest unclipped stretch of a VOD, at most chunk_hours long."""
    chunk = cfg.get("chunk_hours", 3) * 3600
    done_until = progress.get(vod["id"], 0.0)
    start = max(done_until, duration - chunk)
    if duration - start < cfg.get("min_new_minutes", 20) * 60:
        return None
    return start, duration


def earlier_window(vod, duration, state, cfg):
    """Next older unclipped stretch of a finished VOD (before the earliest
    window already processed), at most chunk_hours long."""
    chunk = cfg.get("chunk_hours", 3) * 3600
    starts = [w["window"][0] for w in state.get("processed", [])
              if w.get("id") == vod["id"] and w.get("window")]
    if not starts:
        return None
    end = min(starts)
    if end < cfg.get("min_new_minutes", 20) * 60:
        return None
    return max(0.0, end - chunk), end


def video_info(url):
    out = run(ytdlp_base() + ["-J", "--no-playlist", url], capture=True)
    info = json.loads(out)
    return {"id": str(info.get("id")), "url": url, "title": info.get("title") or "",
            "duration": float(info.get("duration") or 0)}


def is_gta(title):
    t = (title or "").lower()
    return "gta" in t or "grand theft auto" in t


def candidate_videos(streamer, cfg):
    """Videos you added by hand (newest added first), then the channel's newest
    VODs. GTA videos go before the rest; otherwise order is kept."""
    vids = [{"url": u, "id": None, "title": ""} for u in reversed(streamer.get("videos") or [])]
    if streamer.get("url"):
        try:
            listed = list_vods(streamer["url"], cfg.get("look_back_vods", 2))
            if not listed:
                print(f"{streamer['name']}: no public videos found at {streamer['url']}")
            vids += listed
        except Exception as e:
            print(f"could not list {streamer['name']}: {e}", file=sys.stderr)
            log_error(f"clips/{streamer['name']}", f"could not list videos: {e}")
    manual = [v for v in vids if v["id"] is None]
    listed = sorted([v for v in vids if v["id"] is not None], key=lambda v: not is_gta(v["title"]))
    return manual + listed


def main():
    cfg = load_config()
    state = load_state()
    progress = state.setdefault("progress", {})
    ensure_queue_release()
    target = cfg.get("clips_per_streamer", 8)

    base_cfg = cfg
    if not switch("clip_making"):
        print("clip making is switched off in Clip Studio")
        return
    try:                                         # AI check first: no point transcribing
        from .llm import complete                # hours of stream if no AI can pick moments
        complete(base_cfg, "Reply with OK.", 50)
    except Exception as e:
        print(f"AI not available, skipping this run: {e}")
        log_error("clips", f"skipped: no AI available ({str(e)[:200]})")
        return
    started = time.time()
    budget = float(os.environ.get("MAKE_BUDGET_MIN", "100")) * 60
    # Backup ladder (owner, 26 Dec): an account with less than a day of clips first digs into OLDER streams
    # of its streamers (step 1); reserve streamers (`reserve: true`) are clipped only while it is still low (step 2)
    try:
        from .health import low_accounts
        low = low_accounts(base_cfg)
    except Exception as e:
        print(f"low-queue check failed: {e}", file=sys.stderr)
        low = {}
    deep = {s for a in low.values() for s in a["streamers"]}
    if low:
        print(f"backup ladder: low accounts {sorted(low)}; older streams for {sorted(deep)}")
    for streamer in base_cfg["streamers"]:
        if time.time() - started > budget:     # save progress; the next run continues
            print(f"time budget used ({budget / 60:.0f} min); the next run continues")
            break
        cfg = lang_cfg(base_cfg, streamer)
        if streamer.get("paused"):
            continue
        if streamer.get("reserve"):
            try:
                still = streamer.get("profile") in low_accounts(base_cfg)   # fresh count after step 1
            except Exception:
                still = False
            if not still:
                print(f"{streamer['name']}: reserve streamer, not needed now")
                continue
            print(f"{streamer['name']}: reserve streamer used, {streamer.get('profile')} is low on clips")
            log_error(f"backup/{streamer.get('profile')}", f"backup step 2: making clips from reserve streamer "
                      f"{streamer.get('credit') or streamer['name']} (main streamers have no new streams)")
        backup = streamer["name"] in deep
        if backup:
            cfg = dict(cfg, look_back_vods=base_cfg.get("backup_look_back_vods", 8))
        # don't count clips that will go stale before the next posting slot
        # (scheduled runs can be hours late), so replacements are made in time
        have = queued_clip_count(streamer["name"],
                                 max(cfg.get("max_clip_age_hours", 36) - 6, 1))
        if have >= streamer.get("queue_target", target):
            print(f"{streamer['name']}: {have} clips waiting, enough for now")
            continue
        # 1) moments viewers liked most (Twitch clips, YouTube most-replayed)
        if clip_popular(streamer, target - have, state, cfg) > 0:
            continue
        # 2) backup: let Claude scan the newest stretch of the stream
        for vod in candidate_videos(streamer, cfg):
            try:
                info = video_info(vod["url"])
            except Exception as e:
                print(f"could not read {vod['url']}: {str(e)[:300]}", file=sys.stderr)
                continue
            manual = vod["id"] is None
            vod = dict(vod, id=info["id"], title=vod["title"] or info["title"])
            # some sites (Kick) give the length only in the channel listing
            duration = info["duration"] or vod.get("duration") or 0
            window = next_window(vod, duration, progress, cfg) if duration else None
            # Balkan streamers (language set): also work back through older parts
            # of their last streams, otherwise there aren't enough clips for 8 slots
            if streamer.get("skip_gambling") and duration:
                from . import gambling                  # only the parts without a casino on screen
                try:
                    window = gambling.next_clean_window(vod, duration, state, cfg)
                except Exception as e:
                    print(f"{streamer['name']}: gambling check of {vod['id']} failed: {str(e)[:300]}", file=sys.stderr)
                    log_error(f"clips/{streamer['name']}", f"gambling check: {e}")
                    window = None
                save_state(state)
            elif not window and (manual or streamer.get("language") or backup) and duration:
                # hand-added VODs are finished streams: once the newest part is
                # done, keep going backwards chunk by chunk (older parts)
                window = earlier_window(vod, duration, state, cfg)
            if not window:
                continue
            start, end = window
            print(f"== {streamer['name']}: {vod['title'][:80]} "
                  f"({vod['id']}) {start / 3600:.1f}h-{end / 3600:.1f}h")
            try:
                result = process_window(streamer, vod, start, end, cfg)
            except Exception as e:
                print(f"window failed: {e}", file=sys.stderr)
                log_error(f"clips/{streamer['name']}", f"stream part: {e}")
                if api_failure(e):
                    break  # Claude API/network problem: retry this window next run
                result = f"error:{str(e)[:120]}"
            progress[vod["id"]] = max(progress.get(vod["id"], 0.0), end)
            state["processed"].append({"id": vod["id"], "streamer": streamer["name"],
                                       "window": [int(start), int(end)], "result": result,
                                       "at": time.strftime("%Y-%m-%d %H:%M")})
            state["processed"] = state["processed"][-200:]
            save_state(state)
            break  # one window per streamer per run keeps runs short


if __name__ == "__main__":
    main()
