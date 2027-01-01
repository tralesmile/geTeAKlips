"""Downloader health check (built by Claude Director from an owner-approved proposal).

Once per health run, ask yt-dlp for the newest video of ONE active streamer per source site
(Kick, Twitch, YouTube). If a site fails, the owner sees it in Clip Studio "Problems" and in the
phone health report, before clip making runs into it. Nothing is downloaded: only a listing.
Result is saved in state/downloader_health.json.
"""
import json
import time

from .common import ROOT, load_config, log_error

FILE = ROOT / "state" / "downloader_health.json"


def site(url):
    u = url.lower()
    for name, key in (("kick", "kick.com"), ("twitch", "twitch.tv"), ("youtube", "youtube.com")):
        if key in u:
            return name
    return None


def pick_sources(cfg):
    """{site: (streamer, url)}: the first active streamer for each site."""
    out = {}
    for s in cfg.get("streamers", []):
        if s.get("paused") or not s.get("url"):
            continue
        name = site(s["url"])
        if name and name not in out:
            out[name] = (s["name"], s["url"])
    return out


def check(cfg=None):
    from .make import list_vods
    res = {}
    for name, (streamer, url) in pick_sources(cfg or load_config()).items():
        try:
            n = len(list_vods(url, "1"))
            res[name] = {"ok": n > 0, "streamer": streamer, "error": "" if n else "empty listing"}
        except Exception as e:
            res[name] = {"ok": False, "streamer": streamer, "error": str(e)[:200]}
        if not res[name]["ok"]:
            log_error("downloader/" + name, f"{streamer}: {res[name]['error']}")
    FILE.write_text(json.dumps({"at": int(time.time()), "sites": res}, indent=1))
    return res


def problems():
    """Lines for the phone health report (reads the last saved result)."""
    try:
        data = json.loads(FILE.read_text())
    except Exception:
        return []
    return [f"⚠️ Downloader {n} ({r['streamer']}) not working: {r['error'][:80]}"
            for n, r in data.get("sites", {}).items() if not r.get("ok")]


if __name__ == "__main__":
    for k, v in check().items():
        print(k, "OK" if v["ok"] else "FAILED", v["streamer"], v["error"])
