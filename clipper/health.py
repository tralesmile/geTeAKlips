"""Twice-daily health report sent to your phone (ntfy).

Run by .github/workflows/health-check.yml.
"""
import json
import os
from datetime import datetime, timedelta, timezone

import requests

from .common import load_state, queue_assets, run

HOURS = 13


def low_accounts(cfg=None):
    """{slot: {"have", "need", "streamers"}} for clip slots with less than one day of clips waiting.
    Used by the morning report and by the backup ladder (make.py, post.py; owner, 26 Dec)."""
    from .common import clip_streamer, load_config
    from .post import profiles
    names = [a["name"] for a in queue_assets() if a["name"].endswith(".mp4")]
    out = {}
    for prof, acct in profiles(cfg or load_config()).items():
        if acct["kind"] != "clips" or not acct["streamers"] or not acct["times"]:
            continue
        have = sum(1 for n in names if clip_streamer(n) in acct["streamers"])
        if have < len(acct["times"]):
            out[prof] = {"have": have, "need": len(acct["times"]), "streamers": acct["streamers"]}
    return out


def low_slots():
    """Clip slots with less than one day of clips waiting (owner, 25 Dec: a missed day costs 80-95% of views)."""
    try:
        return [f"⚠️ {p}: only {a['have']} clip(s) waiting for {a['need']} posts a day"
                for p, a in low_accounts().items()]
    except Exception as e:      # the report must still go out
        return [f"⚠️ queue check failed: {e}"]


def recent_runs(repo, since):
    out = run(["gh", "api", f"repos/{repo}/actions/runs?per_page=100&created=>={since}"],
              capture=True, check=False)
    runs = json.loads(out).get("workflow_runs", []) if out else []
    return [r for r in runs if r["name"] != "Health check"]


def main():
    repo = os.environ["GITHUB_REPOSITORY"]
    since_dt = datetime.now(timezone.utc) - timedelta(hours=HOURS)
    since = since_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    runs = recent_runs(repo, since)
    # manual test jobs: a failure only matters if the latest run of that job also failed
    tests = {"Test a new format", "AI check", "Probe sources", "Preview clips"}
    latest = {}
    for r in sorted(runs, key=lambda r: r["created_at"]):
        latest[r["name"]] = r
    by_name = {}
    for r in runs:
        if r["name"] in tests and r["conclusion"] not in ("success", None) and \
                latest[r["name"]].get("conclusion") == "success":
            continue
        stats = by_name.setdefault(r["name"], {"ok": 0, "failed": [], "running": 0})
        if r["status"] != "completed":
            stats["running"] += 1
        elif r["conclusion"] in ("success", "skipped", "neutral"):
            stats["ok"] += 1
        elif r["conclusion"] == "cancelled":
            continue  # replaced by a newer run or stopped on purpose: not a problem
        else:
            stats["failed"].append(r["html_url"])

    queued = sum(1 for a in queue_assets() if a["name"].endswith(".mp4"))

    state = load_state()
    cutoff = since_dt.strftime("%Y-%m-%d %H:%M")
    recent = [p for p in state.get("processed", []) if p.get("at", "") >= cutoff]
    made = sum(int(p["result"].split(":")[1]) for p in recent
               if str(p.get("result", "")).startswith("ok:"))
    errors = [f"{p['streamer']}: {p['result'][6:90]}" for p in recent
              if str(p.get("result", "")).startswith("error")]

    problems, lines = [], []
    make, post = by_name.get("Make clips", {}), by_name.get("Post clip", {})
    lines.append(f"🎬 Clips made: {made}   📦 In queue: {queued}")
    lines.append(f"📤 Posts OK: {post.get('ok', 0)}   🛠 Clip runs OK: {make.get('ok', 0)}")
    try:                                   # Claude (paid backup) spend, owner 29 Dec
        from .llm import claude_spent
        import time as _t
        yday = _t.strftime("%Y-%m-%d", _t.gmtime(_t.time() + 3600 - 86400))
        lines.append(f"🧠 Claude (paid backup): ${claude_spent():.2f} today, ${claude_spent(yday):.2f} yesterday")
    except Exception:
        pass
    for name, stats in by_name.items():
        for url in stats["failed"]:
            problems.append(f"❌ {name} failed: {url}")
    problems += [f"⚠️ {e}" for e in errors]
    if queued == 0:
        problems.append("⚠️ Queue is empty: nothing left to post")
    problems += low_slots()
    try:                                   # downloader probe (Kick/Twitch/YouTube listing), Claude Director
        from .downloadcheck import check, problems as dl_problems
        check()
        problems += dl_problems()
    except Exception as e:
        problems.append(f"⚠️ downloader check failed: {str(e)[:80]}")
    if not runs:
        problems.append("⚠️ No workflow ran in the last 13h (are Actions enabled?)")

    title = "✅ Clip bot healthy" if not problems else f"⚠️ Clip bot: {len(problems)} problem(s)"
    body = "\n".join(lines + problems[:8])
    if problems:
        body += "\n👉 Send this to Claude to fix."
    print(title)
    print(body)

    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if topic:
        msg = {"topic": topic, "title": title, "message": body, "tags": ["robot"],
               "priority": 4 if problems else 3}
        email = os.environ.get("ALERT_EMAIL", "").strip()
        if problems and email:
            msg["email"] = email  # ntfy forwards problem reports by email too
        requests.post("https://ntfy.sh/", json=msg, timeout=20).raise_for_status()


if __name__ == "__main__":
    main()
