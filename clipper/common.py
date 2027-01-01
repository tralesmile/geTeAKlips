"""Shared helpers: config, state file, shell commands, GitHub release queue."""
import json
import os
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
STATE_FILE = ROOT / "state" / "processed.json"
WORK = ROOT / "work"
QUEUE_TAG = "queue"


def load_config():
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    return apply_studio(cfg)


STREAMER_KEYS = ("paused", "queue_target", "profile", "hashtags", "credit", "url", "youtube", "twitch",
                 "kick", "focus", "language", "facecam", "tags", "tag", "notify", "whisper_model",
                 "campaigns")
PROFILE_KEYS = ("times", "platforms", "paused", "approval", "auto_times", "upload_user", "streamers")


def deep_merge(base, patch):
    """Dicts merge key by key; anything else (lists, numbers, text) is replaced. None deletes."""
    for k, v in (patch or {}).items():
        if v is None:
            base.pop(k, None)
        elif isinstance(v, dict) and isinstance(base.get(k), dict):
            deep_merge(base[k], v)
        else:
            base[k] = v
    return base


def apply_studio(cfg):
    """Settings changed in the Clip Studio website (studio.json) win over config.yaml:
    "config" (any setting), slots, streamers (changed or added)."""
    try:
        studio = json.loads((ROOT / "studio.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return cfg
    deep_merge(cfg, studio.get("config") or {})
    profs = cfg.setdefault("posting", {}).setdefault("profiles", {})
    for name, o in (studio.get("profiles") or {}).items():
        if name in profs:
            for k in PROFILE_KEYS:
                if k in o:
                    profs[name][k] = o[k]
    known = {st["name"] for st in cfg.get("streamers", [])}
    for st in studio.get("streamers_new") or []:      # streamers added in Clip Studio
        if st.get("name") and st["name"] not in known:
            cfg.setdefault("streamers", []).append(dict(st))
    for st in cfg.get("streamers", []):
        o = (studio.get("streamers") or {}).get(st["name"]) or {}
        for k in STREAMER_KEYS:
            if k in o:
                st[k] = o[k]
    cfg["studio"] = studio
    return cfg


SWITCH_DEFAULTS = {"posting": True, "clip_making": True, "memes": True, "tips": True,
                   "top3": True, "pinkove_zvezde": True, "recycle": True, "backup_repost": True, "depth_motion": True, "kaggle_video": True, "radar": True,
                   "reports": True, "formats": True, "reality": True, "radar_auto": False,
                   "agents": True, "alerts": True, "caption_check": True,
                   "clip_safety": True, "edit_style": True, "create": True,
                   "investigator": True}


def switch(name):
    """Global on/off switches from Clip Studio's Settings (studio.json "switches")."""
    try:
        studio = json.loads((ROOT / "studio.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        studio = {}
    return bool((studio.get("switches") or {}).get(name, SWITCH_DEFAULTS.get(name, True)))


def make_thumb(video, at_ms=500):
    """Small cover image next to a clip (for Clip Studio's queue). Returns the path."""
    jpg = Path(str(video)[:-4] + ".jpg")
    try:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(at_ms, 0) / 1000:.2f}",
                        "-i", str(video), "-frames:v", "1", "-vf", "scale=360:-2", "-q:v", "5",
                        str(jpg)], check=True, capture_output=True)
        return jpg
    except Exception:
        return None


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"processed": []}


def save_state(state):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2))


def run(cmd, capture=False, check=True, timeout=None):
    print("+", " ".join(str(c) for c in cmd)[:300], flush=True)
    # never let one download/encode hang the whole job (it used to block runs for hours)
    if timeout is None:
        timeout = 1500 if str(cmd[0]) in ("yt-dlp", "ffmpeg") else 2700
    try:
        res = subprocess.run([str(c) for c in cmd], text=True,
                             capture_output=capture, check=False, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"command timed out after {timeout // 60} min: {cmd[0]}")
    if check and res.returncode != 0:
        err = res.stderr[-2000:] if capture and res.stderr else ""
        raise RuntimeError(f"command failed ({res.returncode}): {cmd[0]}\n{err}")
    return res.stdout if capture else res.returncode


def ytdlp_base():
    """yt-dlp command with optional cookies (needed for YouTube from CI)."""
    cmd = ["yt-dlp", "--no-progress", "--no-warnings", "--socket-timeout", "30", "--retries", "3"]
    cookies = os.environ.get("YTDLP_COOKIES", "").strip()
    if cookies:
        path = WORK / "cookies.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(cookies + "\n")
        cmd += ["--cookies", str(path)]
    return cmd


# ── Queue = assets on a GitHub release tagged "queue" ──────────────────

def ensure_queue_release():
    res =subprocess.run(["gh", "release", "view", QUEUE_TAG],
                         capture_output=True, text=True)
    if res.returncode != 0:
        run(["gh", "release", "create", QUEUE_TAG, "--title", "Clip queue",
             "--notes", "Clips waiting to be posted. Managed automatically.",
             "--prerelease"])


def queue_assets():
    """Return queue assets as a list of dicts with name/id, oldest first."""
    repo = os.environ["GITHUB_REPOSITORY"]
    out = run(["gh", "api", f"repos/{repo}/releases/tags/{QUEUE_TAG}"],
              capture=True, check=False)
    if not out:
        return []
    assets = json.loads(out).get("assets", [])
    return sorted(assets, key=lambda a: a["name"])


def clip_streamer(name):
    """Clip files are named <stamp>_<index>_<streamer>_<video id>_<start>.mp4"""
    parts = name.split("_")
    return parts[2] if len(parts) > 2 else ""


def clip_age_hours(name):
    """Clip names start with the UTC time they were made: YYYYmmddHHMMSS."""
    from datetime import datetime, timezone
    try:
        made = datetime.strptime(name[:14], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return 0
    return (datetime.now(timezone.utc) - made).total_seconds() / 3600


def queued_clip_count(streamer=None, max_age_hours=None):
    """Clips waiting for this streamer. With max_age_hours, clips that the
    poster will drop as stale don't count (so fresh ones get made in time)."""
    return sum(1 for a in queue_assets() if a["name"].endswith(".mp4")
               and (streamer is None or clip_streamer(a["name"]) == streamer)
               and (max_age_hours is None or clip_age_hours(a["name"]) <= max_age_hours))


def alert(key, title, message, priority=4, link=None):
    """Phone alert (ntfy) for things the owner must know: a missed post, a job that keeps failing,
    suggestions waiting. At most once per key per day (state/alerts.json). Switch "alerts". Never raises."""
    import time as _t
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic or not switch("alerts"):
        return False
    path = ROOT / "state" / "alerts.json"
    day = _t.strftime("%Y-%m-%d", _t.gmtime(_t.time() + 3600))
    try:
        sent = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        sent = {}
    sent = {k: v for k, v in sent.items() if v == day}
    if key in sent:
        return False
    try:
        import requests
        from . import hide_emails
        msg = {"topic": topic, "title": title[:120], "message": hide_emails(str(message))[:600],
               "tags": ["rotating_light"], "priority": priority,
               "click": link or "https://tralesmile.github.io/geTeAKlips/app.html#agents"}
        requests.post("https://ntfy.sh/", json=msg, timeout=15).raise_for_status()
    except Exception:
        return False
    sent[key] = day
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(sent, indent=1), encoding="utf-8")
    return True


def log_error(source, message, **extra):
    """Record a problem in state/errors.json (shown in Clip Studio). Never raises."""
    from . import hide_emails
    message = hide_emails(str(message))          # state/errors.json is public
    try:
        import time as _t
        path = ROOT / "state" / "errors.json"
        try:
            items = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            items = []
        msg = str(message)[:500]
        last = items[-1] if items else {}
        if last.get("source") == source and last.get("message") == msg and \
                _t.time() - last.get("at", 0) < 3600:
            last["count"] = last.get("count", 1) + 1        # same error again: count it
            last["at"] = int(_t.time())
        else:
            items.append(dict({"at": int(_t.time()), "source": source, "message": msg,
                               "run": os.environ.get("GITHUB_RUN_ID")}, **extra))
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(items[-300:], indent=1, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
