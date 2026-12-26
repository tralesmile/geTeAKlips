"""Daily "Top 3 of the day" YouTube Short per channel.

Plain re-uploads of the TikTok clips got ~0 views on YouTube, so YouTube now
gets one ranked compilation a day instead: the 3 clips with the most TikTok
views from the last ~30 hours, each introduced by a "#3 / #2 / #1" card with a
context line, a progress bar along the bottom and a "which was best?" ending.

Clips come from the "posted" release (post.py keeps a copy of every posted clip
of these streamers); copies older than 3 days are deleted here.
"""
import calendar
import json
import os
import subprocess
import sys
import textwrap
import time
import uuid
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont

from .common import log_error, switch, WORK, load_config, run

POSTED = "posted"
STATE = Path("state/compilations.json")
FONT = "fonts/ArchivoBlack-Regular.ttf"
FONT2 = "fonts/Montserrat.ttf"
W, H, FPS = 1080, 1920, 30
CARD_S, END_S = 1.6, 2.2
YELLOW = (255, 214, 10)


def stamp_of(name):
    try:
        return calendar.timegm(time.strptime(name.split("_")[0], "%Y%m%d%H%M%S"))
    except Exception:
        return 0


def assets():
    repo = os.environ["GITHUB_REPOSITORY"]
    try:
        out = run(["gh", "api", f"repos/{repo}/releases/tags/{POSTED}"], capture=True)
    except Exception:
        return []
    return json.loads(out).get("assets", [])


def queued_assets(streamers):
    """Clips still waiting in the queue for these streamers, newest first (to fill a Top 3)."""
    repo = os.environ["GITHUB_REPOSITORY"]
    try:
        out = json.loads(run(["gh", "api", f"repos/{repo}/releases/tags/queue"], capture=True)).get("assets", [])
    except Exception:
        return []
    names = {a["name"] for a in out}
    got = [a for a in out if a["name"].endswith(".mp4") and len(a["name"].split("_")) > 2
           and a["name"].split("_")[2] in streamers and a["name"][:-4] + ".json" in names]
    return sorted(got, key=lambda a: a["name"], reverse=True)


def tiktok_views():
    try:
        posts = json.loads(Path("state/stats.json").read_text())["posts"]
    except Exception:
        return {}, {}
    views, posted_at = {}, {}
    for p in posts:
        pp = p.get("per_platform") or {}
        views[p["name"]] = (pp.get("tiktok") or {}).get("views") or p.get("views") or 0
        posted_at[p["name"]] = p.get("posted_at", 0)
    return views, posted_at


def _font(path, size):
    return ImageFont.truetype(path, size)


def _wrap(draw, text, font, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if draw.textlength(test, font=font) <= width:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def card(path, big, line, sub=""):
    img = Image.new("RGB", (W, H), (12, 12, 16))
    d = ImageDraw.Draw(img)
    for i in range(0, H, 6):                      # subtle vignette stripes
        d.line([(0, i), (W, i)], fill=(14 + i // 160, 14 + i // 200, 20 + i // 120))
    f_big = _font(FONT, 300 if len(big) <= 3 else 120)
    bw = d.textlength(big, font=f_big)
    d.text(((W - bw) / 2, 560), big, font=f_big, fill=YELLOW, stroke_width=6,
           stroke_fill=(0, 0, 0))
    f_line = _font(FONT, 68)
    y = 960
    for ln in _wrap(d, line.upper(), f_line, W - 140)[:4]:
        lw = d.textlength(ln, font=f_line)
        d.text(((W - lw) / 2, y), ln, font=f_line, fill="white", stroke_width=4,
               stroke_fill=(0, 0, 0))
        y += 92
    if sub:
        f_sub = _font(FONT2, 46)
        sw = d.textlength(sub, font=f_sub)
        d.text(((W - sw) / 2, y + 40), sub, font=f_sub, fill=(200, 200, 200))
    img.save(path)


def still_video(png, seconds, out):
    run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", png, "-f", "lavfi",
         "-i", "anullsrc=r=44100:cl=stereo", "-t", f"{seconds}",
         "-vf", f"fps={FPS},format=yuv420p,zoompan=z='min(zoom+0.0012,1.06)':d=1:s={W}x{H}:fps={FPS}",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-ar", "44100",
         "-ac", "2", "-shortest", out])


def norm(src, out):
    run(["ffmpeg", "-y", "-v", "error", "-i", src,
         "-vf", f"scale={W}:{H}:force_original_aspect_ratio=decrease,"
                f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,fps={FPS},format=yuv420p",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-ar", "44100",
         "-ac", "2", out])


def duration(path):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                 "-of", "csv=p=0", str(path)], capture_output=True,
                                text=True).stdout.strip() or 0)


def build(group, picks, folder):
    """picks: [(name, meta)] best first. Returns the final mp4 path."""
    parts = []
    ranked = list(reversed(picks))                 # play #3 first, #1 last
    n = len(ranked)
    for i, (name, meta) in enumerate(ranked):
        rank = n - i
        png = folder / f"card{rank}.png"
        card(png, f"#{rank}", meta.get("title") or meta.get("hook") or "",
             group.get("card_sub", ""))
        cv = folder / f"card{rank}.mp4"
        still_video(png, CARD_S, cv)
        nv = folder / f"clip{rank}.mp4"
        norm(folder / name, nv)
        parts += [cv, nv]
    end = folder / "end.png"
    card(end, group.get("end_big", "1, 2 OR 3?"), group.get("end_line", "Which one was the best? Comment below"))
    ev = folder / "end.mp4"
    still_video(end, END_S, ev)
    parts.append(ev)
    lst = folder / "list.txt"
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
    joined = folder / "joined.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
         joined])
    total = duration(joined)
    out = folder / f"top3_{group['upload_user']}.mp4"
    # progress bar along the bottom + channel tag on top
    run(["ffmpeg", "-y", "-v", "error", "-i", joined, "-f", "lavfi",
         "-i", f"color=c=0xFFD60A:s={W}x14:r={FPS}",
         "-filter_complex",
         f"[0:v][1:v]overlay=x='-W+W*t/{total:.2f}':y=H-14:shortest=1[v]",
         "-map", "[v]", "-map", "0:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-c:a", "aac", "-movflags", "+faststart", out])
    return out


def upload(group, video, picks, cfg):
    who = group["name"]
    day = time.strftime("%d.%m.")
    title = f"Top 3 {who} moments of the day 😂 {day} #shorts"
    if group.get("title"):
        title = group["title"].format(name=who, day=day)
    lines = "\n".join(f"#{i} {m.get('title') or m.get('hook')}" for i, (_, m) in
                      enumerate(picks, 1))
    tags = group.get("tags", "#shorts")
    desc = f"{lines}\n\nCredit: {who}. Clips from their live streams.\n{tags}"
    with open(video, "rb") as f:
        r = requests.post(
            "https://api.upload-post.com/api/upload",
            headers={"Authorization": f"Apikey {os.environ['UPLOAD_POST_API_KEY']}",
                     "Idempotency-Key": str(uuid.uuid5(uuid.NAMESPACE_URL,
                                                       f"top3-{group['upload_user']}-{day}"))},
            data=[("user", group["upload_user"]), ("platform[]", "youtube"),
                  ("title", title[:100]), ("youtube_title", title[:100]),
                  ("youtube_description", desc[:4900]), ("privacyStatus", "public"),
                  ("categoryId", "20"), ("thumb_offset", "1000")],
            files={"video": (video.name, f, "video/mp4")}, timeout=900)
    print(f"[top3 {who}] {r.status_code} {r.text[:400]}")
    if r.status_code < 300:       # into state/posts.json so the daily stats track its views
        from .post import log_post
        log_post(video.name.replace(".mp4", f"_{time.strftime('%Y%m%d')}.mp4"),
                 {"streamer": f"top3-{group['upload_user']}", "title": title,
                  "hook": title, "layout": "top3"}, r, ["youtube"])
    return r.status_code < 300


def winner_names():
    """Posted clips (name without extension) with views >= 2x their account's median."""
    import statistics
    try:
        stats = json.loads(Path("state/stats.json").read_text()).get("posts", [])
    except (OSError, ValueError):
        return set()
    by = {}
    for p in stats:
        v = sum((x or {}).get("views") or 0 for x in (p.get("per_platform") or {}).values())
        by.setdefault(p.get("profile"), []).append((v, p.get("name", "")))
    out = set()
    for rows in by.values():
        med = statistics.median(v for v, _ in rows) if rows else 0
        out |= {n.rsplit(".", 1)[0] for v, n in rows if v >= max(2 * med, 300)}
    return out


def main():
    cfg = load_config()
    groups = cfg.get("youtube_compilations", []) if switch("top3") else []
    all_assets = assets()
    views, posted_at = tiktok_views()
    try:
        done = json.loads(STATE.read_text())
    except Exception:
        done = {}
    now = time.time()
    from datetime import datetime
    from zoneinfo import ZoneInfo
    local = datetime.now(ZoneInfo(cfg["posting"].get("timezone", "UTC")))
    today = local.strftime("%Y-%m-%d")
    # The backup timer starts this every hour: only post between 21:00 and 23:59 Skopje
    if not (21 <= local.hour <= 23) and os.environ.get("FORCE") != "1" \
            and os.environ.get("DRY_RUN") != "1":
        print(f"[top3] {local:%H:%M}: Top 3 goes out between 21:00 and 23:59; not now")
        return
    names = {a["name"] for a in all_assets}
    from_queue = set()
    for g in groups:
        key = g["upload_user"]
        if done.get(key) == today and os.environ.get("FORCE") != "1":
            print(f"[top3 {g['name']}] already posted today")
            continue
        cands = []
        for a in all_assets:
            n = a["name"]
            if not n.endswith(".mp4") or n.split("_")[2] not in g["streamers"]:
                continue
            at = posted_at.get(n) or stamp_of(n)
            if now - at > g.get("hours", 30) * 3600 or n[:-4] + ".json" not in names:
                continue
            cands.append((views.get(n, 0), n))
        cands.sort(reverse=True)
        if len(cands) < 3:                    # not enough posted today: fill with waiting clips
            for a in queued_assets(g["streamers"]):
                if len(cands) >= 3:
                    break
                if a["name"] not in {c[1] for c in cands}:
                    cands.append((-1, a["name"]))
                    from_queue.add(a["name"])
        if len(cands) < 3:
            print(f"[top3 {g['name']}] only {len(cands)} clips in the last day; skipping")
            continue
        folder = WORK / f"top3_{key}"
        folder.mkdir(parents=True, exist_ok=True)
        picks = []
        for v, n in cands[:3]:
            for f in (n, n[:-4] + ".json"):
                run(["gh", "release", "download", "queue" if n in from_queue else POSTED,
                     "-p", f, "-D", folder, "--clobber"])
            picks.append((n, json.loads((folder / (n[:-4] + ".json")).read_text())))
            print(f"[top3 {g['name']}] {v} views: {n}")
        try:
            video = build(g, picks, folder)
            if os.environ.get("DRY_RUN") == "1":
                run(["gh", "release", "upload", "preview", video, "--clobber"], check=False)
                print(f"[top3 {g['name']}] dry run: uploaded to the preview release")
                continue
            if upload(g, video, picks, cfg):
                done[key] = today
        except Exception as e:
            print(f"[top3 {g['name']}] failed: {str(e)[:500]}", file=sys.stderr)
            log_error("youtube-top3", f"{g['name']}: {e}")
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(done, indent=1))
    # forget copies older than 8 days (kept for the Top 3 and for re-posting winners); a clip that beat
    # 2x its account's median is kept 120 days for the backup re-post (post.throwback, owner 26 Dec)
    winners = winner_names()
    for a in all_assets:
        age = now - stamp_of(a["name"])
        base = a["name"].rsplit(".", 1)[0]
        if age > 8 * 86400 and not (base in winners and age < 120 * 86400):
            run(["gh", "api", "-X", "DELETE",
                 f"repos/{os.environ['GITHUB_REPOSITORY']}/releases/assets/{a['id']}"],
                check=False)


if __name__ == "__main__":
    main()
