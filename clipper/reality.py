"""Reality-show and Balkan viral clips (added 19 Dec 2026, owner's request): Zadruga/Elita, Pinkove
Zvezde, Zvezde Granda, IDJ show, Balkan humour.

Every clip run (make-clips.yml) checks the TikTok pages in config `reality.sources`, takes the
fastest-rising fresh videos (views per hour, not older than `max_age_hours`), and makes each one
ours: cut to max `max_seconds`, reframed on a blurred background with a slight zoom, a Serbian hook
on top (AI) and a small source credit. Clips go to the `queue` release as streamer "reality";
the posting slots `yugo_reality` (yugoslovenko IG) and `reality_yt` (new YouTube channel) post them.

Copyright note: this is TV footage (TV Pink, Grand). Expect some removals; it is kept on its own
YouTube channel so strikes can't hurt the other accounts.
"""
import json
import math
import random
import sys
import time

from . import edit
from .common import ROOT, WORK, load_config, log_error, make_thumb, queue_assets, run, switch, ytdlp_base

NAME = "reality"
STATE = ROOT / "state" / "reality.json"

HOOK_PROMPT = """Ovo je opis kratkog klipa sa TikToka (rijaliti / Balkan): "{title}"
Izvor: {source}. Napiši na srpskom, LATINICOM:
- "hook": udica za vrh ekrana, max 7 reči, bez emotikona, ne laži šta se desilo;
- "caption": 1 rečenica + pitanje za komentare;
- "title": naslov za YouTube Shorts, max 70 znakova.
Bez vređanja ljudi. Vrati SAMO JSON: {{"hook": "...", "caption": "...", "title": "..."}}"""


def load_state():
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {"done": []}


def candidates(rc):
    now = time.time()
    out = []
    for src in rc.get("sources", []):
        try:
            raw = run(ytdlp_base() + ["--flat-playlist", "-J", "--playlist-end", "15", src], capture=True,
                      timeout=180)
            entries = (json.loads(raw or "{}") or {}).get("entries") or []
        except Exception as e:
            print(f"[reality] {src}: {str(e)[-200:]}")
            continue
        handle = src.rstrip("/").split("/")[-1].lstrip("@")
        why = {"old": 0, "length": 0, "views": 0, "ok": 0}
        for e in entries:
            ts = e.get("timestamp")
            if not ts and str(e.get("id", "")).isdigit():       # TikTok ids hold the upload time
                ts = int(e["id"]) >> 32
            age_h = (now - (ts or 0)) / 3600
            dur = e.get("duration") or 0
            views = e.get("view_count") or 0
            if age_h > rc.get("max_age_hours", 72):
                why["old"] += 1
                continue
            if dur and not 6 <= dur <= 240:          # 0 = length not in the listing: checked later
                why["length"] += 1
                continue
            if views < rc.get("min_views", 2000):
                why["views"] += 1
                continue
            why["ok"] += 1
            out.append({"id": str(e.get("id")), "url": e.get("url") or e.get("webpage_url"), "views": views,
                        "age_h": age_h, "dur": dur, "title": (e.get("title") or "")[:300],
                        # hashtag feeds (tiktok.com/tag/...) hold many pages: credit the real uploader
                        "source": (e.get("uploader") or e.get("channel") or handle) if "/tag/" in src else handle,
                        "score": views / math.pow(age_h + 2, 0.8)})
        print(f"[reality] @{handle}: {len(entries)} videos, {why}")
    return sorted(out, key=lambda c: -c["score"])


def video_area(path, dur):
    """Rows where the picture actually moves. Many reposts put the TV clip in the middle with static
    text bands above/below; we keep only the moving part so their text and branding are gone."""
    import numpy as np
    frames = []
    for k in range(10):
        t = dur * (0.08 + 0.84 * k / 9)
        import subprocess
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(path), "-frames:v", "1",
                              "-vf", "scale=270:480,format=gray", "-f", "rawvideo", "-"],
                             capture_output=True, timeout=60).stdout
        if len(raw) == 270 * 480:
            frames.append(np.frombuffer(raw, np.uint8).reshape(480, 270).astype(np.float32))
    if len(frames) < 4:
        return None
    motion = np.stack(frames).std(axis=0).mean(axis=1)          # per row: how much it changes over time
    rows = np.where(motion > max(6.0, motion.max() * 0.25))[0]
    if len(rows) < 60:
        return None
    top, bottom = rows.min(), rows.max()
    if bottom - top > 440:                                       # already full screen: keep as is
        return None
    return int(top / 480 * 10000), int((bottom + 1) / 480 * 10000)  # in 1/10000 of the height


def make_clip(c, folder, rc, cfg):
    from .formats import ask
    raw = folder / f"raw_{c['id']}.mp4"
    if not raw.exists():
        run(ytdlp_base() + ["-f", "best[ext=mp4]/best", "-o", str(raw), c["url"]], timeout=600)
    length = min(c["dur"], rc.get("max_seconds", 60))
    try:
        txt = ask(cfg, HOOK_PROMPT.format(title=c["title"], source=c["source"]))
    except Exception:
        txt = {}
    hook = (txt.get("hook") or c["title"].split("#")[0])[:60].strip()
    ass = folder / f"{c['id']}.ass"
    edit.write_ass(ass, [], hook.upper(), "", length, "irl", min(length, 4.5))   # no "izvor" on the video (owner)
    out = folder / f"{c['id']}.mp4"
    z = random.choice([1.04, 1.06, 1.08])
    area = video_area(raw, length)
    if area:              # cut the other page's text bands away first
        a, b = area
        pre = f"[0:v]crop=iw:ih*{(b - a) / 10000:.4f}:0:ih*{a / 10000:.4f}[src];[src]split[s1][s2];"
        bgin, fgin = "[s1]", "[s2]"
    else:
        pre = "[0:v]split[s1][s2];"
        bgin, fgin = "[s1]", "[s2]"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-t", f"{length:.2f}", "-filter_complex", pre +
         # blurred fill + the video a bit zoomed in the middle (also crops edge watermarks)
         f"{bgin}scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24:2,eq=brightness=-0.08[bg];"
         f"{fgin}scale=iw*{z}:ih*{z},crop=iw/{z}:ih/{z},scale=1080:1920:force_original_aspect_ratio=decrease[fg];"
         f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,subtitles=filename='{ass.resolve()}':fontsdir='{edit.FONT_DIR}'[v];"
         "[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]",
         "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "160k", str(out)], timeout=1200)
    raw.unlink(missing_ok=True)
    return out, {"streamer": NAME, "credit": f"@{c['source']}", "hook": hook,
                 "title": txt.get("title") or hook, "caption": txt.get("caption") or hook,
                 "comment": "Šta vi kažete? 👇", "tags": rc.get("hashtags", ""), "notify": False,
                 "media_type": "REELS", "vod": c["url"], "layout": "reality", "category": "24", "cover_ms": 1200,
                 "source": c["source"], "views_at_source": c["views"], "made_at": int(time.time()),
                 "duration": round(length, 1)}


def main():
    cfg = load_config()
    rc = cfg.get("reality") or {}
    if not rc.get("sources") or not switch("reality"):
        print("[reality] off")
        return
    waiting = [a for a in queue_assets() if a["name"].endswith(".mp4") and f"_{NAME}_" in a["name"]]
    need = rc.get("queue_target", 8) - len(waiting)
    if need <= 0:
        print(f"[reality] {len(waiting)} waiting, enough")
        return
    st = load_state()
    done = set(st.get("done", []))
    picks, per_source = [], {}
    for c in candidates(rc):
        if c["id"] in done or per_source.get(c["source"], 0) >= 2:
            continue
        picks.append(c)
        per_source[c["source"]] = per_source.get(c["source"], 0) + 1
        if len(picks) >= min(need, rc.get("per_run", 4)):
            break
    folder = WORK / "reality"
    folder.mkdir(parents=True, exist_ok=True)
    made = 0
    for c in picks:
        try:
            out, meta = make_clip(c, folder, rc, cfg)
            base = f"{time.strftime('%Y%m%d%H%M%S')}_00_{NAME}_{c['id']}_{int(meta['duration'])}"
            mp4 = folder / f"{base}.mp4"
            out.rename(mp4)
            (folder / f"{base}.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
            thumb = make_thumb(mp4, meta["cover_ms"])
            run(["gh", "release", "upload", "queue", str(mp4), str(folder / f"{base}.json"),
                 *([str(thumb)] if thumb else []), "--clobber"], timeout=600)
            done.add(c["id"])
            made += 1
            print(f"[reality] queued {base} from @{c['source']} ({c['views']} views, {c['age_h']:.0f}h): {meta['hook']}")
        except Exception as e:
            print(f"[reality] {c['url']} failed: {str(e)[-300:]}", file=sys.stderr)
            log_error("clips/reality", f"{c['source']}: {str(e)[-200:]}")
    st["done"] = list(done)[-500:]
    STATE.write_text(json.dumps(st, indent=1))
    print(f"[reality] made {made}")


if __name__ == "__main__":
    main()
