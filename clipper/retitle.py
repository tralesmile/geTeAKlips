"""Fix YouTube titles that name GTA 6 when the video isn't GTA (owner, 21 Dec 2026).

For each of our YouTube posts (of the given streamers) whose title mentions GTA, Gemini watches the
video on YouTube and says whether GTA is really shown or talked about. If not, the title and
description are replaced with an honest one through Upload-Post's edit API. Titles of real GTA
moments stay as they are. Each video is checked once (state/retitled.json).

  DRY_RUN=1 STREAMERS=kaicenat python -m clipper.retitle     # only print what would change
"""
import json
import os
import re
import time

import requests

from .analyze_video import video_part
from .common import ROOT, load_config, log_error
from .llm import gemini_request, reply_text

UP = "https://api.upload-post.com/api"
LOG = ROOT / "state" / "retitled.json"
MODELS = ["gemini-3.6-flash", "gemini-3.8-flash", "gemini-3.5-flash-lite"]
PROMPT = """Watch this YouTube Short by {credit}. Is Grand Theft Auto (GTA) gameplay shown on screen,
or is GTA clearly talked about? Then write an honest YouTube title for what really happens.
Return ONLY JSON: {{"gta": true or false, "what": "one sentence: what happens",
"title": "max 70 characters, names {credit}, describes the moment in plain words. Name ONLY {credit}:
no other people, no games, films, shows, brands or places (a wrong guess would mislead). No emojis"}}"""


def headers():
    return {"Authorization": f"Apikey {os.environ['UPLOAD_POST_API_KEY']}"}


def youtube_id(request_id):
    """The YouTube video id of an Upload-Post upload (searched in its status and analytics)."""
    for url in (f"{UP}/uploadposts/status?request_id={request_id}",
                f"{UP}/uploadposts/post-analytics/{request_id}"):
        try:
            text = requests.get(url, headers=headers(), timeout=60).text
        except requests.RequestException:
            continue
        m = re.search(r"(?:youtube\.com/(?:shorts/|watch\?v=)|youtu\.be/)([A-Za-z0-9_-]{11})", text)
        if m:
            return m.group(1)
        m = re.search(r'"(?:video_id|platform_post_id|post_id)"\s*:\s*"([A-Za-z0-9_-]{11})"', text)
        if m:
            return m.group(1)
    return None


def judge(video_id, credit):
    body = {"contents": [{"role": "user", "parts": [video_part(f"https://www.youtube.com/watch?v={video_id}"),
                                                    {"text": PROMPT.format(credit=credit)}]}],
            "generationConfig": {"maxOutputTokens": 4096, "temperature": 0.2}}
    last = ""
    for model in MODELS:
        r = gemini_request(body, model, timeout=300)
        if r.status_code < 300:
            m = re.search(r"\{.*\}", reply_text(r.json()), re.S)
            if m:
                return json.loads(m.group(0))
        last = f"{model} {r.status_code}: {r.text[:200]}"
    raise RuntimeError(last or "no answer")


def main():
    cfg = load_config()
    dry = os.environ.get("DRY_RUN", "1") != "0"
    names = set((os.environ.get("STREAMERS") or "kaicenat").split())
    done = json.loads(LOG.read_text()) if LOG.exists() else {}
    posts = json.loads((ROOT / "state" / "posts.json").read_text())
    posts = posts if isinstance(posts, list) else posts.get("posts", [])
    todo = [p for p in posts if p.get("streamer") in names and "youtube" in (p.get("platforms") or [])
            and "gta" in (p.get("title") or "").lower() and p.get("request_id") and p["name"] not in done]
    print(f"{len(todo)} YouTube posts with GTA in the title to check ({'dry run' if dry else 'editing'})")
    changed = 0
    for p in todo:
        streamer = next((s for s in cfg["streamers"] if s["name"] == p["streamer"]), {})
        credit = streamer.get("credit", p["streamer"])
        vid = youtube_id(p["request_id"])
        if not vid:
            print(f"- {p['title']}: YouTube id not found")
            continue
        try:
            v = judge(vid, credit)
        except Exception as e:
            print(f"- {p['title']}: AI failed: {str(e)[:150]}")
            continue
        entry = {"video": vid, "old": p["title"], "gta": bool(v.get("gta")), "what": v.get("what", "")}
        if v.get("gta"):
            print(f"= keep  {p['title']}  (GTA really shown: {v.get('what', '')[:80]})")
        else:
            new = re.sub(r"\s+", " ", str(v.get("title") or "")).strip()[:90]
            if not new or "gta" in new.lower():
                print(f"- {p['title']}: no usable new title")
                continue
            entry["new"] = new
            print(f"~ {p['title']}\n    -> {new}   ({v.get('what', '')[:80]})")
            if not dry:
                user = (cfg["posting"]["profiles"].get(p.get("profile") or streamer.get("profile") or "", {})
                        .get("upload_user")) or p.get("profile") or streamer.get("profile") or "default"
                desc = f"{v.get('what') or new} 🎥 {credit}\n{streamer.get('hashtags', '')}".strip()
                r = requests.post(f"{UP}/uploadposts/posts/edit", headers=headers(), timeout=60,
                                  json={"platform": "youtube", "user": user, "video_id": vid,
                                        "title": f"{new} #shorts"[:100], "description": desc[:4900]})
                entry["result"] = f"{r.status_code} {r.text[:150]}"
                print(f"    edit: {entry['result']}")
                if r.status_code >= 300:
                    log_error("retitle", f"{p['title']}: {entry['result']}")
                    continue
                changed += 1
                time.sleep(11)                       # Upload-Post: ~10 s between edits
        if not dry:
            done[p["name"]] = entry
    if not dry:
        LOG.write_text(json.dumps(done, indent=1, ensure_ascii=False))
    print(f"done: {changed} titles changed")


if __name__ == "__main__":
    main()
