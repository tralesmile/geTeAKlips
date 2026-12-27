"""Gemini watches a video (Create page): a YouTube link directly, any other link or file after a small copy is made.

Same keys, models and rotation as llm.py. Big files go through Google's Files API; a file is only visible to the
key that uploaded it, so upload and question use the same key.
"""
import base64
import json
import re
import time
from pathlib import Path

import requests

from . import llm
from .common import run, ytdlp_base
from .dub import jtext

MODELS = ["gemini-3.6-flash", "gemini-3.8-flash", "gemini-3.5-flash-lite"]     # 3.6 first: 3.8 often hangs for minutes
API = "https://generativelanguage.googleapis.com"
YOUTUBE = re.compile(r"(youtube\.com|youtu\.be)/")


class CantOpen(RuntimeError):
    """A link our server can't open; the message is written for the owner."""


def studio_keys(cfg):
    """Also use the Gemini keys saved in Clip Studio."""
    from .agents import load_studio_keys
    try:
        load_studio_keys(cfg)
    except Exception as e:
        print(f"[watch] studio keys: {str(e)[:120]}")


def plain_reason(url, err):
    e = str(err).lower()
    site = "Instagram" if "instagram.com" in url else "YouTube" if YOUTUBE.search(url) else \
        "TikTok" if "tiktok.com" in url else "This site"
    if "private" in e:
        return f"{site} says this video is private, so I can't open it. Save it on your phone and upload the file."
    if any(w in e for w in ("login", "logged-in", "cookies", "not a bot", "rate-limit", "empty media", "403", "blocked")):
        return f"{site} doesn't let our server open this link. Save the video on your phone and upload the file here."
    if site == "YouTube" and ("unavailable" in e or "isn’t available" in e or "isn't available" in e):
        return ("YouTube doesn't let our server open this video (it blocks us often), or it was removed. Save the video on your "
                "phone and upload the file here.")
    if "404" in e or "not available" in e or "unavailable" in e or "does not exist" in e:
        return "This video isn't there any more (removed, or the link is wrong). Check the link."
    if "unsupported url" in e or "no video" in e:
        return "There is no video at this link. Open the video itself, tap Share, and copy that link."
    return f"{site}: the video could not be opened. Try once more, or save it and upload the file."


def ytdlp(args, url, timeout=600):
    """yt-dlp with its own error text kept (common.run only shows it in the log)."""
    import subprocess
    cmd = [str(x) for x in ytdlp_base() + args + [url]]
    print("+", " ".join(cmd)[:260], flush=True)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise CantOpen("The download took too long. Give a shorter part (from – to), or upload the file.")
    if p.returncode:
        print(p.stderr[-1200:])
        raise CantOpen(plain_reason(url, p.stderr[-3000:]))
    return p.stdout


def info(url):
    d = json.loads(ytdlp(["-J", "--no-playlist", "--playlist-items", "1"], url, 180) or "{}")
    if d.get("entries"):
        d = d["entries"][0] or {}
    return {"title": d.get("title") or "", "seconds": float(d.get("duration") or 0), "live": bool(d.get("is_live")),
            "by": d.get("uploader") or d.get("channel") or "", "id": str(d.get("id") or ""),
            "views": d.get("view_count"), "text": (d.get("description") or "")[:600]}


def fetch(url, out, height=1080):
    out = Path(out)
    out.unlink(missing_ok=True)
    from .make import kick_fix
    ytdlp(kick_fix(url) + ["-f", f"bv*[height<={height}]+ba/b[height<={height}]/b", "--merge-output-format", "mp4",
                           "--no-playlist", "--playlist-items", "1", "--max-filesize", "1900M", "-o", str(out)], url, 1200)
    if not out.exists() or out.stat().st_size < 10_000:
        raise CantOpen(plain_reason(url, "empty media"))
    return out


def small_copy(src, seconds):
    out = Path(str(src) + ".small.mp4")
    width, fps = (480, 12) if seconds <= 240 else (360, 5)
    run(["ffmpeg", "-y", "-v", "error", "-i", src, "-vf", f"scale={width}:-2,fps={fps}", "-c:v", "libx264", "-crf", "31",
         "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "48k", "-ac", "1", out], timeout=1500)
    return out


def _upload(path, key):
    size = path.stat().st_size
    start = requests.post(f"{API}/upload/v1beta/files", headers={
        "x-goog-api-key": key, "X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
        "X-Goog-Upload-Header-Content-Length": str(size), "X-Goog-Upload-Header-Content-Type": "video/mp4",
        "Content-Type": "application/json"}, json={"file": {"display_name": path.name}}, timeout=60)
    start.raise_for_status()
    with open(path, "rb") as f:
        up = requests.post(start.headers["x-goog-upload-url"], headers={
            "Content-Length": str(size), "X-Goog-Upload-Offset": "0", "X-Goog-Upload-Command": "upload, finalize"},
            data=f, timeout=900)
    up.raise_for_status()
    meta = up.json()["file"]
    for _ in range(60):
        if meta.get("state") == "ACTIVE":
            return meta["uri"]
        if meta.get("state") == "FAILED":
            break
        time.sleep(4)
        meta = requests.get(f"{API}/v1beta/{meta['name']}", headers={"x-goog-api-key": key}, timeout=30).json()
    raise RuntimeError("Google could not read the video")


def _body(part, prompt, tokens, seconds):
    cfg = {"maxOutputTokens": max(tokens, 8192), "temperature": 0.4}
    if seconds > 240:
        cfg["mediaResolution"] = "MEDIA_RESOLUTION_LOW"
    return {"contents": [{"role": "user", "parts": [part, {"text": prompt}]}], "generationConfig": cfg}


def ask(source, prompt, seconds=0, tokens=8000):
    """JSON answer about a video. `source` = YouTube link or a local file."""
    last = "no answer"
    is_yt = isinstance(source, str) and YOUTUBE.search(source)
    if is_yt:
        part = {"file_data": {"file_uri": source}}
    else:
        small = small_copy(source, seconds)
        part = None
        if small.stat().st_size < 14_000_000:
            part = {"inline_data": {"mime_type": "video/mp4", "data": base64.b64encode(small.read_bytes()).decode()}}
    for round_ in range(2):
        with llm.no_wait():
            if part:
                for model in MODELS:
                    try:
                        r = llm.gemini_request(_body(part, prompt, tokens, seconds), model, timeout=100 if seconds <= 240 else 300)
                        if r is not None and r.status_code < 300:
                            return jtext(llm.reply_text(r.json()))
                        last = f"{model} {getattr(r, 'status_code', '')}: {getattr(r, 'text', '')[:200]}"
                    except Exception as e:
                        last = f"{model}: {str(e)[:200]}"
                    print(f"[watch] {last}")
            else:
                for key in llm.gemini_keys():
                    try:
                        uri = _upload(small, key)
                    except Exception as e:
                        last = f"upload: {str(e)[:150]}"
                        continue
                    for model in MODELS:
                        r = requests.post(f"{API}/v1beta/models/{model}:generateContent", headers={"x-goog-api-key": key},
                                          json=_body({"file_data": {"mime_type": "video/mp4", "file_uri": uri}}, prompt,
                                                     tokens, seconds), timeout=600)
                        if r.status_code < 300:
                            try:
                                return jtext(llm.reply_text(r.json()))
                            except ValueError as e:
                                last = f"{model}: {e}"
                                continue
                        last = f"{model} {r.status_code}: {r.text[:200]}"
                        print(f"[watch] {last}")
        if round_ == 0:
            time.sleep(60)                       # per-minute limits are fine again after a minute
    if is_yt and ("403" in last or "400" in last):
        raise CantOpen("The AI can't watch this YouTube video (private, age-limited or too new). Save it and upload the file.")
    raise RuntimeError(f"The AI could not watch the video: {last}")
