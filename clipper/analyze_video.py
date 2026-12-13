"""AI breakdown of any video link (YouTube, TikTok, Instagram, Kick...).

Started from Clip Studio (Insights → Analyze a video). YouTube links go straight to
Gemini; other links are downloaded with yt-dlp and sent as a file. The result is
saved to state/analyses/ and shown in the app.
"""
import base64
import json
import os
import re
import time
from pathlib import Path

import requests

from .common import ROOT, WORK, load_config, log_error, run, ytdlp_base
from .llm import gemini_keys, gemini_request, reply_text

MODELS = ["gemini-3.6-flash", "gemini-3.8-flash", "gemini-3.5-flash-lite"]

PROMPT = """You are an expert in short-form video (TikTok, Reels, Shorts). Analyze this video
for someone who runs clip and meme accounts aimed at a Balkan and US audience.

Answer in English, Markdown, max ~400 words:
## What happens  (2-3 sentences)
## Hook  (first 3 seconds: does it stop the scroll? why / why not)
## Why it works / doesn't  (pacing, captions, emotion, topic, length, sound)
## Score  (x/10 for virality, one line why)
## How we could copy it  (3 concrete ideas for our accounts: hook text, format, editing)
{question}"""


def upload_file(path):
    key = gemini_keys()[0]
    size = path.stat().st_size
    start = requests.post(
        "https://generativelanguage.googleapis.com/upload/v1beta/files",
        headers={"x-goog-api-key": key, "X-Goog-Upload-Protocol": "resumable",
                 "X-Goog-Upload-Command": "start", "X-Goog-Upload-Header-Content-Length": str(size),
                 "X-Goog-Upload-Header-Content-Type": "video/mp4", "Content-Type": "application/json"},
        json={"file": {"display_name": path.name}}, timeout=60)
    start.raise_for_status()
    url = start.headers["x-goog-upload-url"]
    with open(path, "rb") as f:
        up = requests.post(url, headers={"Content-Length": str(size), "X-Goog-Upload-Offset": "0",
                                         "X-Goog-Upload-Command": "upload, finalize"},
                           data=f, timeout=600)
    up.raise_for_status()
    info = up.json()["file"]
    for _ in range(60):
        if info.get("state") == "ACTIVE":
            return info["uri"]
        time.sleep(5)
        info = requests.get(f"https://generativelanguage.googleapis.com/v1beta/{info['name']}",
                            headers={"x-goog-api-key": key}, timeout=30).json()
    raise RuntimeError("Gemini file processing timed out")


def video_part(url):
    if re.search(r"(youtube\.com|youtu\.be)/", url):
        return {"file_data": {"file_uri": url}}
    folder = WORK / "analyze"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "video.mp4"
    path.unlink(missing_ok=True)
    run(ytdlp_base() + ["-f", "b[height<=720][ext=mp4]/bv*[height<=720]+ba/b", "--merge-output-format",
                        "mp4", "--max-filesize", "300M", "-o", str(path), url])
    if path.stat().st_size < 18_000_000:
        return {"inline_data": {"mime_type": "video/mp4",
                                "data": base64.b64encode(path.read_bytes()).decode()}}
    return {"file_data": {"mime_type": "video/mp4", "file_uri": upload_file(path)}}


def main():
    url = os.environ.get("VIDEO_URL", "").strip()
    question = os.environ.get("QUESTION", "").strip()
    load_config()
    if not url:
        raise SystemExit("no VIDEO_URL")
    text, err = "", ""
    try:
        body = {"contents": [{"role": "user", "parts": [video_part(url), {"text": PROMPT.format(
            question=f"\nAlso answer this question from the owner: {question}" if question else "")}]}],
            "generationConfig": {"maxOutputTokens": 8192}}
        for model in MODELS:
            r = gemini_request(body, model, timeout=600)
            if r.status_code < 300 and reply_text(r.json()).strip():
                text = reply_text(r.json())
                break
            err = f"{model} {r.status_code}: {r.text[:300]}"
    except Exception as e:
        err = str(e)[:500]
    if not text:
        log_error("video-analysis", f"{url}: {err}")
        text = f"Analysis failed: {err}"
    folder = ROOT / "state" / "analyses"
    folder.mkdir(parents=True, exist_ok=True)
    at = int(time.time())
    (folder / f"{at}.json").write_text(json.dumps({"at": at, "url": url, "question": question,
                                                   "text": text}, indent=1, ensure_ascii=False),
                                       encoding="utf-8")
    idx_path = folder / "index.json"
    try:
        idx = json.loads(idx_path.read_text())
    except (OSError, ValueError):
        idx = []
    idx.append({"at": at, "url": url, "question": question, "ok": not text.startswith("Analysis failed")})
    idx_path.write_text(json.dumps(idx[-100:], indent=1), encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
