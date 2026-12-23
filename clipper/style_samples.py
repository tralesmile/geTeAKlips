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
from .llm import complete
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


def texts_for(meta, words, lang, cfg):
    said = " ".join(w[2] for w in words)[:3000]
    language = "Serbian (latinica, with č ć š ž đ)" if lang == "sr" else "English"
    prompt = f"""A short vertical clip of {meta.get('credit')} (livestream). Hook on screen: "{meta.get('hook')}".
What is said in the clip: {said}

Write in {language}, ONLY as JSON:
{{"backstory": "ONE short line (max 60 characters) of context before the moment, like a friend telling you
what's going on. Only facts the clip itself shows or says; never accuse anyone of anything not shown.",
 "question": "a short 'who is right?' style question for the end card (max 22 characters)",
 "options": ["option 1 (max 16 characters)", "option 2 (max 16 characters)"]}}"""
    m = re.search(r"\{.*\}", complete(cfg, prompt, max_tokens=4000), re.S)
    d = json.loads(m.group(0)) if m else {}
    _, fixed, _ = captions.proofread([], lang, cfg, f"{meta.get('credit')} livestream clip",
                                     {"backstory": d.get("backstory", ""), "question": d.get("question", ""),
                                      "o1": (d.get("options") or ["", ""])[0], "o2": (d.get("options") or ["", ""])[-1]})
    return {"backstory": fixed.get("backstory", ""),
            "verdict": {"question": fixed.get("question", ""),
                        "options": [x for x in (fixed.get("o1"), fixed.get("o2")) if x]}}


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
            extra = texts_for(meta, words, lang, cfg)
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
