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


# ── photos, carousels, stories (Instagram needs a public link to each image) ──

MEDIA_TAG = "media"


def public_url(path):
    """Put an image on the public 'media' release and return its link (old ones are cleaned up)."""
    import subprocess
    repo = os.environ.get("GITHUB_REPOSITORY", "tralesmile/geTeAKlips")
    name = f"{int(time.time())}_{os.path.basename(path)}"
    tmp = f"/tmp/{name}"
    subprocess.run(["cp", path, tmp], check=True)
    if subprocess.run(["gh", "release", "view", MEDIA_TAG], capture_output=True).returncode:
        subprocess.run(["gh", "release", "create", MEDIA_TAG, "--title", "media (temporary links for Instagram)",
                        "--notes", "Images Instagram downloads while posting. Cleaned up after 3 days."],
                       capture_output=True)
    subprocess.run(["gh", "release", "upload", MEDIA_TAG, tmp, "--clobber"], check=True, capture_output=True)
    try:                                              # clean up images older than 3 days
        out = subprocess.run(["gh", "release", "view", MEDIA_TAG, "--json", "assets"],
                             capture_output=True, text=True).stdout
        for a in json.loads(out or "{}").get("assets", []):
            stamp = a["name"].split("_", 1)[0]
            if stamp.isdigit() and time.time() - int(stamp) > 3 * 86400:
                subprocess.run(["gh", "release", "delete-asset", MEDIA_TAG, a["name"], "-y"], capture_output=True)
    except Exception:
        pass
    return f"https://github.com/{repo}/releases/download/{MEDIA_TAG}/{name}"


def _wait(api, cid, tok):
    for _ in range(40):
        st = requests.get(f"{api}/{cid}", params={"fields": "status_code,status", "access_token": tok},
                          timeout=30).json()
        if st.get("status_code") in ("FINISHED", None) and "error" not in st:
            return
        if st.get("status_code") == "ERROR":
            raise RuntimeError(f"instagram processing: {st.get('status')}")
        time.sleep(4)


def post_instagram_photos(acc_id, photos, caption="", first_comment="", story=False):
    """One photo, a carousel (2-10 photos) or a Story, straight to Instagram."""
    t = token(acc_id)
    uid, tok = t["user_id"], t["token"]
    api = t.get("api") or IG
    urls = [public_url(p) for p in photos[:10]]

    def container(**kw):
        c = requests.post(f"{api}/{uid}/media", data=dict(kw, access_token=tok), timeout=90).json()
        if "id" not in c:
            raise RuntimeError(f"instagram container: {c.get('error', c)}")
        return c["id"]

    if story:
        cid = container(image_url=urls[0], media_type="STORIES")
    elif len(urls) == 1:
        cid = container(image_url=urls[0], caption=caption[:2200])
    else:
        kids = [container(image_url=u, is_carousel_item="true") for u in urls]
        for k in kids:
            _wait(api, k, tok)
        cid = container(media_type="CAROUSEL", children=",".join(kids), caption=caption[:2200])
    _wait(api, cid, tok)
    pub = requests.post(f"{api}/{uid}/media_publish", data={"creation_id": cid, "access_token": tok},
                        timeout=60).json()
    if "id" not in pub:
        raise RuntimeError(f"instagram publish: {pub.get('error', pub)}")
    link = requests.get(f"{api}/{pub['id']}", params={"fields": "permalink", "access_token": tok},
                        timeout=30).json().get("permalink")
    if first_comment and not story:
        requests.post(f"{api}/{pub['id']}/comments", data={"message": first_comment, "access_token": tok},
                      timeout=30)
    return {"id": pub["id"], "link": link}


def insights(acc_id, media_id):
    """Views / likes / comments / shares of one post we made directly."""
    t = token(acc_id)
    api, tok = t.get("api") or IG, t["token"]
    out = {"views": 0, "likes": 0, "comments": 0, "shares": 0}
    r = requests.get(f"{api}/{media_id}/insights", params={"metric": "views,likes,comments,shares,saved",
                                                           "access_token": tok}, timeout=30).json()
    for m in r.get("data", []):
        if m.get("name") in out:
            out[m["name"]] = int((m.get("values") or [{}])[0].get("value") or m.get("total_value", {}).get("value") or 0)
    if "error" in r:                                   # fall back to the basic counters
        f = requests.get(f"{api}/{media_id}", params={"fields": "like_count,comments_count",
                                                      "access_token": tok}, timeout=30).json()
        out["likes"], out["comments"] = int(f.get("like_count") or 0), int(f.get("comments_count") or 0)
    return out


class Resp:
    """Looks like an Upload-Post response, for posts made only through the direct APIs."""
    status_code = 200

    def __init__(self, links):
        self._d = {"success": True, "results": {k: {"success": True, "url": v} for k, v in links.items()}}
        self.text = json.dumps(self._d)

    def json(self):
        return self._d


def try_instagram(cfg, slot, platforms, *, video=None, photos=None, caption="", comment="", story=False,
                  cover_ms=None):
    """If this slot's Instagram is connected in Clip Studio, post there directly.
    Returns (remaining platforms, {"instagram": {...}} or {})."""
    acc = target(cfg, slot, "instagram")
    if not acc or "instagram" not in platforms:
        return platforms, {}
    try:
        if video:
            r = post_instagram(acc, video, caption, comment, cover_ms)
        else:
            r = post_instagram_photos(acc, photos, caption, comment, story)
        print(f"[{slot}] instagram direct: {r}")
        return [p for p in platforms if p != "instagram"], {"instagram": dict(r, acc=acc)}
    except Exception as e:
        from .common import log_error
        print(f"[{slot}] instagram direct failed, using Upload-Post: {e}")
        log_error(f"direct/{slot}", f"instagram: {e}")
        return platforms, {}
