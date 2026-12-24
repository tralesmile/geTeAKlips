"""Sample videos of the new editing options for the owner to review (24 Dec 2026).

Takes the newest queued clip of a few streamers, cuts the same moment again from the stream and renders it
with: A backstory card, B karaoke captions, E zoom + shake, F progress bar, G loop ending, H "who is right?"
card. Uploads the results to the GitHub release "samples". Nothing is posted and the queue is not touched.

  STREAMERS="bakaprase ljatif kaicenat" python -m clipper.style_samples
"""
import json
import os
import re
import subprocess
from pathlib import Path

from . import captions, edit
from .common import WORK, load_config, run
from .make import clip_words, download_section

REPO = os.environ.get("GITHUB_REPOSITORY", "tralesmile/geTeAKlips")
STYLE = {"karaoke": True, "shake": True, "progress": True, "loop": True}


def newest_meta(streamer, folder):
    names = json.loads(subprocess.run(["gh", "release", "view", "queue", "-R", REPO, "--json", "assets"],
                                      capture_output=True, text=True, check=True).stdout)["assets"]
    js = sorted((a["name"] for a in names if a["name"].endswith(".json") and f"_{streamer}_" in a["name"]),
                reverse=True)
    for name in js:
        run(["gh", "release", "download", "queue", "-R", REPO, "-p", name, "-D", str(folder), "--clobber"])
        meta = json.loads((folder / name).read_text())
        if meta.get("vod") and meta.get("start") is not None and meta.get("end"):
            return name, meta
    return None, None


def main():
    cfg = load_config()
    folder = WORK / "samples"
    folder.mkdir(parents=True, exist_ok=True)
    made = []
    for name in (os.environ.get("STREAMERS") or "bakaprase ljatif kaicenat").split():
        streamer = next((s for s in cfg["streamers"] if s["name"] == name), {"name": name})
        js, meta = newest_meta(name, folder)
        if not meta:
            print(f"{name}: no queued clip with a source")
            continue
        try:
            raw = download_section(meta["vod"], meta["start"], meta["end"], folder / f"{name}_raw.mp4")
            words = clip_words(raw, cfg, streamer)
            lang = streamer.get("language", "en")
            from .style import ai_texts
            extra = ai_texts(meta.get("hook", ""), meta.get("credit", name), words, lang, cfg)
            print(f"{name}: {extra}")
            words, _, _ = captions.proofread(words, lang, cfg, f"{meta.get('credit')} livestream clip", {})
            peak = meta["peak"] - meta["start"] if meta.get("peak") else None
            out = folder / f"sample_{name}.mp4"
            safe = meta.get("safety")
            if not safe:                    # clips made before 23 Dec: run the new safety check too
                from . import safety
                safe = safety.check(raw, meta["end"] - meta["start"], cfg)
                print(f"{name} safety: {safe}")
            edit.render(raw, out, words, meta["hook"], meta.get("credit", name), peak=peak,
                        facecam=streamer.get("facecam"), streamer=streamer.get("cam_key", name),
                        tag="", safety=safe, style=dict(STYLE, **extra))
            made.append(out)
            before = js[:-5] + ".mp4"
            run(["gh", "release", "download", "queue", "-R", REPO, "-p", before, "-D", str(folder), "--clobber"])
            b = folder / f"before_{name}.mp4"
            (folder / before).replace(b)
            made.append(b)
        except Exception as e:
            print(f"{name}: failed: {e}")
    if made:
        subprocess.run(["gh", "release", "create", "samples", "-R", REPO, "--title", "Style samples (not posted)",
                        "--notes", "Review samples. Nothing here is posted."], capture_output=True)
        run(["gh", "release", "upload", "samples", "-R", REPO, *map(str, made), "--clobber"])
    print("samples:", [Path(m).name for m in made])


if __name__ == "__main__":
    main()
