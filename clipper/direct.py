"""Post straight to Instagram / YouTube accounts connected in Clip Studio (no Upload-Post).

Which account gets what is set in Clip Studio → Accounts and saved in studio.json:
  "direct": {"<posting profile>": {"instagram": "ig:<id>", "youtube": "yt:<id>"}}
Tokens live in the Clip Studio API (Cloudflare Worker); the bot asks it for a fresh one.
Anything that fails here falls back to Upload-Post for that platform.
"""
import json
import os
import time

import requests

from .common import ROOT

IG = "https://graph.instagram.com/v23.0"


def api_url():
    try:
        return json.loads((ROOT / "docs" / "api.json").read_text())["url"].rstrip("/")
    except (OSError, ValueError, KeyError):
        return ""


def target(cfg, profile, platform):
    """Connected account id for this posting profile + platform, or None."""
    d = ((cfg.get("studio") or {}).get("direct") or {}).get(profile) or {}
    return d.get(platform) or None


def token(acc_id):
    url, secret = api_url(), os.environ.get("CS_SECRET", "")
    if not url or not secret:
        raise RuntimeError("Clip Studio API not set up (docs/api.json / CS_SECRET)")
    r = requests.get(f"{url}/bot/token/{acc_id}", headers={"X-Bot-Secret": secret}, timeout=30)
    d = r.json()
    if r.status_code >= 300 or not d.get("token"):
        raise RuntimeError(f"no token for {acc_id}: {d.get('error') or r.status_code}")
    return d


def post_instagram(acc_id, video, caption, first_comment="", cover_ms=None):
    t = token(acc_id)
    uid, tok = t["user_id"], t["token"]
    IG = t.get("api") or "https://graph.instagram.com/v23.0"   # Unified login accounts use graph.facebook.com
    params = {"media_type": "REELS", "upload_type": "resumable", "caption": caption[:2200],
              "share_to_feed": "true", "access_token": tok}
    if cover_ms:
        params["thumb_offset"] = str(int(cover_ms))
    c = requests.post(f"{IG}/{uid}/media", data=params, timeout=60).json()
    if "id" not in c:
        raise RuntimeError(f"instagram container: {c.get('error', c)}")
    size = os.path.getsize(video)
    with open(video, "rb") as f:
        up = requests.post(c.get("uri") or f"https://rupload.facebook.com/ig-api-upload/v23.0/{c['id']}",
                           headers={"Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(size)},
                           data=f, timeout=600)
    if up.status_code >= 300:
        raise RuntimeError(f"instagram upload: {up.status_code} {up.text[:200]}")
    for _ in range(60):                       # Instagram processes the video
        st = requests.get(f"{IG}/{c['id']}", params={"fields": "status_code,status", "access_token": tok},
                          timeout=30).json()
        if st.get("status_code") == "FINISHED":
            break
        if st.get("status_code") == "ERROR":
            raise RuntimeError(f"instagram processing: {st.get('status')}")
        time.sleep(6)
    pub = requests.post(f"{IG}/{uid}/media_publish", data={"creation_id": c["id"], "access_token": tok},
                        timeout=60).json()
    if "id" not in pub:
        raise RuntimeError(f"instagram publish: {pub.get('error', pub)}")
    link = requests.get(f"{IG}/{pub['id']}", params={"fields": "permalink", "access_token": tok},
                        timeout=30).json().get("permalink")
    if first_comment:
        requests.post(f"{IG}/{pub['id']}/comments", data={"message": first_comment, "access_token": tok},
                      timeout=30)
    return {"id": pub["id"], "link": link}


def post_youtube(acc_id, video, title, description):
    t = token(acc_id)
    body = {"snippet": {"title": title[:100], "description": description[:4900], "categoryId": "20"},
            "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False}}
    start = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        headers={"Authorization": f"Bearer {t['token']}", "Content-Type": "application/json",
                 "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(os.path.getsize(video))},
        json=body, timeout=60)
    if start.status_code >= 300:
        raise RuntimeError(f"youtube start: {start.status_code} {start.text[:200]}")
    with open(video, "rb") as f:
        r = requests.put(start.headers["Location"], data=f, headers={"Content-Type": "video/mp4"}, timeout=900)
    d = r.json()
    if r.status_code >= 300 or "id" not in d:
        raise RuntimeError(f"youtube upload: {r.status_code} {str(d)[:200]}")
    return {"id": d["id"], "link": f"https://youtube.com/shorts/{d['id']}",
            "private": (d.get("status") or {}).get("privacyStatus") == "private"}
