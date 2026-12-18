"""Background gameplay for narrated videos (stories, quizzes).

A pool of ~75-second muted vertical gameplay cuts lives on the `bg` GitHub release.
`refill()` (run by make-clips.yml) tops it up from Twitch VODs listed in
config `formats.bg_sources`; `pick(dst)` downloads a random one for a render, or makes
an abstract animated background with ffmpeg if the pool is empty.
"""
import json
import os
import random
import re
import time
from pathlib import Path

from .common import WORK, run, ytdlp_base

TAG = "bg"
DEFAULT_SOURCES = ["https://www.twitch.tv/clix/videos?filter=archives",
                   "https://www.twitch.tv/lacy/videos?filter=archives"]


def _assets():
    try:
        out = run(["gh", "release", "view", TAG, "--json", "assets"], capture=True, check=False)
        return [a["name"] for a in json.loads(out or "{}").get("assets", []) if a["name"].endswith(".mp4")]
    except Exception:
        return []


def _ensure_release():
    if run(["gh", "release", "view", TAG], capture=True, check=False):
        return
    run(["gh", "release", "create", TAG, "--title", "bg (gameplay backgrounds)",
         "--notes", "Muted vertical gameplay used behind narrated stories and quizzes."], check=False)


def refill(cfg, want=None):
    """Add background cuts until the pool has `formats.bg_pool` (default 14)."""
    fcfg = cfg.get("formats") or {}
    want = want or int(fcfg.get("bg_pool", 14))
    have = _assets()
    if len(have) >= want:
        print(f"[bg] pool full ({len(have)})")
        return
    _ensure_release()
    folder = WORK / "bg"
    folder.mkdir(parents=True, exist_ok=True)
    sources = fcfg.get("bg_sources") or DEFAULT_SOURCES
    for _ in range(min(4, want - len(have))):      # at most 4 per run
        src = random.choice(sources)
        try:
            out = run(ytdlp_base() + ["--flat-playlist", "-J", "--playlist-end", "6", src], capture=True,
                      timeout=180)
            vods = [e for e in json.loads(out).get("entries") or [] if (e.get("duration") or 0) > 1800]
            if not vods:
                continue
            v = random.choice(vods)
            # Twitch marks which game was played when (chapters): only take real gameplay
            info = json.loads(run(ytdlp_base() + ["-J", v["url"]], capture=True, timeout=180) or "{}")
            chapters = [c for c in info.get("chapters") or []
                        if not re.search(r"just chatting|irl|special events|talk|music|asmr|food|travel",
                                         c.get("title", ""), re.I)
                        and (c.get("end_time", 0) - c.get("start_time", 0)) > 300]
            if not chapters:
                print(f"[bg] no gameplay chapter in {v.get('title', '')[:50]}; skipping")
                continue
            ch = random.choice(chapters)
            start = int(random.uniform(ch["start_time"] + 30, ch["end_time"] - 120))
            raw = folder / f"raw_{int(time.time())}.mp4"
            run(ytdlp_base() + ["-f", "best[height<=720]/best", "--download-sections",
                                f"*{start}-{start + 80}", "-o", str(raw), v["url"]], timeout=600)
            name = f"bg_{int(time.time())}_{random.randint(100, 999)}.mp4"
            dst = folder / name
            # centre 9:16 crop of the gameplay, muted, slightly darker so captions read well
            run(["ffmpeg", "-y", "-v", "error", "-ss", "2", "-i", str(raw), "-t", "75", "-an",
                 "-vf", "crop=ih*9/16:ih,scale=1080:1920,eq=brightness=-0.06:saturation=1.1,fps=30",
                 "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", str(dst)], timeout=900)
            run(["gh", "release", "upload", TAG, str(dst), "--clobber"], timeout=600)
            print(f"[bg] added {name} ({ch.get('title')}) from {v.get('title', '')[:50]}")
            raw.unlink(missing_ok=True)
            dst.unlink(missing_ok=True)
        except Exception as e:
            print(f"[bg] source {src} failed: {str(e)[-300:]}")
    names = sorted(_assets())
    for old in names[:-max(want + 6, 20)]:          # keep the pool fresh and small
        run(["gh", "release", "delete-asset", TAG, old, "-y"], check=False)


def pick(dst, seconds):
    """Write a background video of at least `seconds` to dst (Path)."""
    names = _assets()
    if names:
        name = random.choice(names)
        try:
            run(["gh", "release", "download", TAG, "-p", name, "-D", str(Path(dst).parent), "--clobber"],
                timeout=300)
            got = Path(dst).parent / name
            got.rename(dst)
            return dst
        except Exception as e:
            print(f"[bg] download failed, using an animated background: {e}")
    colors = random.choice([("0x1a2030", "0x9aa8ff"), ("0x101a14", "0x43d19e"), ("0x24101c", "0xff8fd6")])
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
         f"life=s=216x384:mold=12:r=24:ratio=0.08:death_color={colors[0]}:life_color={colors[1]}",
         "-t", str(int(seconds) + 2), "-vf", "scale=1080:1920:flags=neighbor,boxblur=6:1,fps=30",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", str(dst)], timeout=900)
    return dst


def main():
    import sys
    from .common import load_config
    if "--reset" in sys.argv:              # throw the whole pool away and rebuild it
        for name in _assets():
            run(["gh", "release", "delete-asset", TAG, name, "-y"], check=False)
    refill(load_config())


if __name__ == "__main__":
    main()
