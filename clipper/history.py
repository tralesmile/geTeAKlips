"""Long-term history for the Reports tab: everything the dashboards and reports need, kept forever.

stats.json only holds the last 7 days, so without this nothing older than a week could be compared.
Writes (state/history/):
  posts-YYYY-MM.json  every post's latest numbers (clips, toons, quizzes, memes ...), one file per month
  daily.json          one row per day: followers / views / reach per account, posts made, queue, errors,
                      job results and AI quota problems
  audience.json       newest audience per account: TikTok countries/ages/genders/online hours/follower
                      gains (Upload-Post audience), Instagram follower demographics, YouTube watch time
  alerts.json         alerts already sent (so each goes out once)
Run by stats.yml (evening, after the view counts) and by the agents workflow (reporter/snapshot, morning).
  python -m clipper.history [--no-fetch]
"""
import argparse
import json
import os
import re
import statistics
import time
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from .common import ROOT, load_config, log_error

TZ = ZoneInfo("Europe/Skopje")
DIR = ROOT / "state" / "history"
UP = "https://api.upload-post.com/api"
APP = "https://tralesmile.github.io/geTeAKlips/app.html#reports"
PLAT_NAME = {"tiktok": "TikTok", "instagram": "IG", "youtube": "YouTube"}


def jload(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def jsave(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


def day_of(ts):
    return datetime.fromtimestamp(ts, TZ).strftime("%Y-%m-%d")


def today():
    return datetime.now(TZ).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- accounts

def accounts(cfg):
    """Every real account = Upload-Post profile + platform, with its posting slots and a readable name."""
    names = (cfg.get("reports") or {}).get("accounts") or {}
    labels = (cfg.get("studio") or {}).get("labels") or {}
    out = {}
    for slot, p in ((cfg.get("posting") or {}).get("profiles") or {}).items():
        user = p.get("upload_user", slot)
        for pl in p.get("platforms") or []:
            a = out.setdefault(f"{user}/{pl}", {"user": user, "platform": pl, "slots": [], "paused_slots": []})
            a["slots"].append(slot)
            if p.get("paused"):
                a["paused_slots"].append(slot)
    for key, a in out.items():
        if key in names:
            a["name"] = names[key]
        else:
            lab = next((labels.get(s) for s in a["slots"] if labels.get(s)), a["user"])
            base = re.sub(r"\s*(TikTok|IG|YouTube|Instagram)\b.*$", "", lab.split(" (")[0]).strip() or a["user"]
            a["name"] = f"{base} {PLAT_NAME.get(a['platform'], a['platform'])}"
        a["active"] = len(a["paused_slots"]) < len(a["slots"])
    return out


# ---------------------------------------------------------------- post archive

def slot_kind(cfg, slot):
    p = ((cfg.get("posting") or {}).get("profiles") or {}).get(slot) or {}
    k = p.get("kind") or "clips"
    return "clip" if k == "clips" else k


def archive_posts(cfg):
    """Upsert the newest numbers of every tracked post into posts-YYYY-MM.json. Returns all rows touched."""
    stats = jload(ROOT / "state" / "stats.json", {}).get("posts", [])
    memes = jload(ROOT / "state" / "memes.json", [])
    by_month = defaultdict(list)
    for p in stats:
        if not p.get("posted_at"):
            continue
        row = {"id": p.get("request_id") or f"{p.get('name')}@{p['posted_at']}", "at": p["posted_at"],
               "slot": p.get("profile"), "user": p.get("user"), "kind": slot_kind(cfg, p.get("profile")),
               "streamer": p.get("streamer"), "hook": (p.get("hook") or p.get("title") or "")[:140],
               "hook_style": p.get("hook_style"), "layout": p.get("layout"), "source": p.get("source"),
               "recycled": bool(p.get("recycled_from")), "platforms": p.get("platforms") or [],
               "per_platform": p.get("per_platform") or {},
               **{m: int(p.get(m) or 0) for m in ("views", "likes", "comments", "shares")}}
        by_month[day_of(p["posted_at"])[:7]].append(row)
    for m in memes:
        if not m.get("posted_at") or not (m.get("views") or m.get("likes")):
            continue
        slot = m.get("profile") or "tips"
        row = {"id": m.get("request_id") or f"meme@{m['posted_at']}", "at": m["posted_at"], "slot": slot,
               "user": m.get("user") or "tips", "kind": f"meme:{m.get('format') or 'meme'}",
               "hook": (m.get("topic") or m.get("title") or m.get("caption") or "")[:140],
               "platforms": m.get("platforms") or ["instagram"], "per_platform": {},
               "views": int(m.get("views") or 0), "likes": int(m.get("likes") or 0), "comments": 0, "shares": 0}
        by_month[day_of(m["posted_at"])[:7]].append(row)
    for month, rows in by_month.items():
        path = DIR / f"posts-{month}.json"
        old = {r["id"]: r for r in jload(path, [])}
        for r in rows:
            prev = old.get(r["id"], {})
            r["first_seen"] = prev.get("first_seen") or int(time.time())
            # numbers only go up; keep the best seen (Upload-Post sometimes returns 0 for a day)
            for m in ("views", "likes", "comments", "shares"):
                r[m] = max(r[m], int(prev.get(m) or 0))
            old[r["id"]] = {**prev, **r}
        jsave(path, sorted(old.values(), key=lambda r: r["at"]))
    return sum(len(v) for v in by_month.values())


def recent_posts(days=60):
    cutoff = time.time() - days * 86400
    rows = []
    for path in sorted(DIR.glob("posts-*.json"))[-3:]:
        rows += [r for r in jload(path, []) if r.get("at", 0) >= cutoff]
    return rows


# ---------------------------------------------------------------- account numbers (Upload-Post)

def _up(path, params):
    key = os.environ.get("UPLOAD_POST_API_KEY")
    if not key:
        return None
    r = requests.get(f"{UP}{path}", params=params, headers={"Authorization": f"Apikey {key}"}, timeout=60)
    if r.status_code >= 300:
        print(f"[history] {path}: {r.status_code} {r.text[:160]}")
        return None
    return r.json()


def fetch_accounts(accs):
    """Followers, reach, views ... per account + audience. Returns ({acc: metrics}, {acc: audience})."""
    metrics, audience = {}, {}
    users = defaultdict(set)
    for key, a in accs.items():
        users[a["user"]].add(a["platform"])
    for user, plats in users.items():
        try:
            data = _up(f"/analytics/{user}", {"platforms": ",".join(sorted(plats))}) or {}
        except (requests.RequestException, ValueError) as e:
            print(f"[history] analytics {user}: {e}")
            data = {}
        for pl in plats:
            d = data.get(pl) if isinstance(data.get(pl), dict) else {}
            if not d:
                continue
            key = f"{user}/{pl}"
            if d.get("error") or d.get("message") and not d.get("followers"):
                metrics[key] = {"error": str(d.get("error") or d.get("message"))[:160]}
                continue
            num = lambda k: int(d[k]) if isinstance(d.get(k), (int, float)) else None   # noqa: E731
            metrics[key] = {k: v for k, v in {
                "followers": num("followers"), "views": num("views") or num("impressions"), "reach": num("reach"),
                "profile_views": num("profileViews"), "likes": num("likes"), "comments": num("comments"),
                "shares": num("shares"), "saves": num("saves"), "watch_min": num("watch_time_minutes"),
                "avg_view_s": num("average_view_duration_seconds")}.items() if v is not None}
            aud = {}
            if any((d.get("follower_demographics") or {}).values()):
                aud["followers"] = d["follower_demographics"]
            if any((d.get("engaged_audience_demographics") or {}).values()):
                aud["engaged"] = d["engaged_audience_demographics"]
            if d.get("reach_timeseries"):
                aud["timeseries"] = {"metric": d.get("metric_type"), "points": d["reach_timeseries"][-30:]}
            if aud:
                audience[key] = aud
        if "tiktok" in plats:                       # TikTok audience (countries, ages, online hours ...)
            try:
                t = _up("/uploadposts/audience", {"platform": "tiktok", "user": user}) or {}
            except (requests.RequestException, ValueError):
                t = {}
            if t.get("success") or t.get("audience"):
                key = f"{user}/tiktok"
                au = t.get("audience") or {}
                audience.setdefault(key, {}).update({
                    "countries": au.get("countries") or [], "ages": au.get("ages") or [],
                    "genders": au.get("genders") or [], "cities": au.get("cities") or [],
                    "online_hours": t.get("activity_by_hour") or [], "followers_daily": t.get("followers_daily") or [],
                    "range": t.get("range")})
                fd = [x for x in t.get("followers_daily") or [] if x.get("total") is not None]
                if fd and "followers" not in metrics.get(key, {}):
                    metrics.setdefault(key, {})["followers"] = int(fd[-1]["total"])
        time.sleep(1)
    return metrics, audience


# ---------------------------------------------------------------- jobs + errors

def job_results():
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY", "tralesmile/geTeAKlips")
    if not tok:
        return {}
    since = (datetime.now(ZoneInfo("UTC")) - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {}
    try:
        for page in (1, 2, 3):
            r = requests.get(f"https://api.github.com/repos/{repo}/actions/runs",
                             params={"per_page": 100, "page": page, "created": f">={since}"},
                             headers={"Authorization": f"Bearer {tok}"}, timeout=30).json()
            runs = r.get("workflow_runs") or []
            for w in runs:
                o = out.setdefault(w["name"], {"ok": 0, "failed": 0, "other": 0, "last": None})
                c = w.get("conclusion")
                o["ok" if c == "success" else "failed" if c in ("failure", "timed_out") else "other"] += 1
                if not o["last"] or w["created_at"] > o["last"]["at"]:
                    o["last"] = {"at": w["created_at"], "result": c or w.get("status"), "url": w["html_url"]}
            if len(runs) < 100:
                break
    except (requests.RequestException, ValueError):
        pass
    return out


# ---------------------------------------------------------------- the daily row

def fix_post_counts(daily, log):
    """Posts per day, counted again for every day the post log still covers. The evening job often runs after
    midnight, so a day's own row was last written in the morning, before most of its posts."""
    days = [day_of(p["posted_at"]) for p in log if p.get("posted_at")]
    if not days:
        return
    first = min(days)                              # the oldest day in the log may be cut off: leave it
    memes = [day_of(m["posted_at"]) for m in jload(ROOT / "state" / "memes.json", []) if m.get("posted_at")]
    for r in daily:
        if r["date"] > first:
            r.setdefault("totals", {})["posts"] = days.count(r["date"]) + memes.count(r["date"])


def snapshot(cfg, fetch=True):
    accs = accounts(cfg)
    n = archive_posts(cfg)
    metrics, audience = fetch_accounts(accs) if fetch else ({}, {})
    now = int(time.time())
    posts = recent_posts(2)
    d = today()
    made = defaultdict(lambda: {"posts": 0, "views": 0})
    for r in posts:
        if day_of(r["at"]) != d:
            continue
        for pl in r.get("platforms") or []:
            m = made[f"{r.get('user') or r.get('slot')}/{pl}"]
            m["posts"] += 1
            m["views"] += int(((r.get("per_platform") or {}).get(pl) or {}).get("views") or 0)
    errors = [e for e in jload(ROOT / "state" / "errors.json", []) if e.get("at", 0) >= now - 86400]
    err_by = defaultdict(int)
    for e in errors:
        err_by[e.get("source", "?")] += e.get("count", 1)
    quota = sum(e.get("count", 1) for e in errors if re.search(r"quota|429|credit balance", str(e.get("message")), re.I))
    queue = (jload(ROOT / "state" / "queue.json", {}) or {}).get("clips") or []
    log = jload(ROOT / "state" / "posts.json", [])
    log = log if isinstance(log, list) else log.get("posts", [])

    daily = jload(DIR / "daily.json", [])
    row = next((r for r in daily if r.get("date") == d), None)
    if not row:
        row = {"date": d}
        daily.append(row)
    # keep account numbers from an earlier run today if this run could not fetch them
    acc_rows = row.get("accounts") or {}
    for k, v in metrics.items():
        if "error" in v and k in acc_rows and "error" not in acc_rows[k]:
            continue
        acc_rows[k] = v
    row.update({
        "updated": now, "accounts": acc_rows, "made": dict(made),
        "totals": {"posts": sum(1 for p in log if day_of(p.get("posted_at", 0)) == d),
                   "queue": len(queue),
                   "followers": sum(v.get("followers", 0) for v in acc_rows.values() if isinstance(v, dict)),
                   "errors": sum(err_by.values()), "ai_quota_errors": quota},
        "errors": dict(err_by),
        "jobs": job_results() or row.get("jobs") or {},
    })
    daily.sort(key=lambda r: r["date"])
    fix_post_counts(daily, log)
    jsave(DIR / "daily.json", daily)
    if audience:
        old = jload(DIR / "audience.json", {})
        for k, v in audience.items():
            old[k] = {**old.get(k, {}), **v, "updated": now}
        jsave(DIR / "audience.json", old)
    jsave(DIR / "accounts.json", {"updated": now, "accounts": accs})
    print(f"[history] {n} posts archived · {len(metrics)} accounts measured · {len(audience)} audiences · {d}")
    return row


# ---------------------------------------------------------------- alerts (phase 2)

def alerts(cfg, row):
    """Push an alert (once a day each) for things the owner should know right away."""
    accs = accounts(cfg)
    rules = (cfg.get("reports") or {}).get("alerts") or {}
    out = []
    # 1. an account's views dropped by half: last 3 days vs the 3 days before (posted content)
    posts = recent_posts(8)
    now = time.time()
    for key, a in accs.items():
        if not a["active"]:
            continue
        mine = [r for r in posts if f"{r.get('user')}/{a['platform']}" == key and a["platform"] in r.get("platforms", [])]
        v = lambda lo, hi: [int(((r.get("per_platform") or {}).get(a["platform"]) or {}).get("views") or r["views"])  # noqa: E731
                            for r in mine if now - hi * 86400 <= r["at"] < now - lo * 86400]
        last, before = v(1, 4), v(4, 7)          # skip the last 24 h: young posts are still growing
        if len(last) >= 3 and len(before) >= 3:
            ml, mb = statistics.median(last), statistics.median(before)
            if mb >= 200 and ml < mb * float(rules.get("drop_ratio", 0.5)):
                out.append(("drop:" + key, f"📉 {a['name']}: median views fell from {int(mb):,} to {int(ml):,}"))
    # 2. a clip account has nothing to post
    dg = jload(ROOT / "state" / "agents" / "digest.json", {})
    # 30 Dec: digest.json can be many hours old (made by the agents run), which gave false "only 2 waiting" and
    # "posted 0" alerts. Recount the queue and the last 24 h of posts right now.
    try:
        from .common import clip_streamer
        from .health import queue_assets
        names = [x["name"] for x in queue_assets() if x["name"].endswith(".mp4")]
        live = {slot: sum(1 for n in names if clip_streamer(n) in (s.get("streamers") or []))
                for slot, s in (dg.get("slots") or {}).items() if s.get("streamers")}
    except Exception:
        live = {}
    plog = jload(ROOT / "state" / "posts.json", [])
    plog = plog if isinstance(plog, list) else plog.get("posts", [])
    for slot, s in (dg.get("slots") or {}).items():
        if slot in live:
            s["waiting_clips"] = live[slot]
        fresh = sum(1 for x in plog if x.get("profile") == slot and x.get("posted_at", 0) >= now - 86400)
        if fresh:
            s["posted_24h"] = fresh
    # 1 Jan (owner): empty/low queues and failing jobs are handled by the Investigator (clipper/investigator.py),
    # which fixes them or tells the owner; here they are only recorded (no phone push).
    quiet = {"empty", "low", "zero", "job", "drop", "quota"}
    for slot, s in (dg.get("slots") or {}).items():
        if s.get("kind") == "clips" and not s.get("paused") and s.get("waiting_clips") == 0:
            out.append(("empty:" + slot, f"📭 {slot}: no clips waiting, its next posts will be skipped"))
        elif (s.get("kind") == "clips" and not s.get("paused")
              and 0 < s.get("waiting_clips", 99) < int(rules.get("low_queue", 4))):
            out.append(("low:" + slot, f"🪫 {slot}: only {s['waiting_clips']} clip(s) waiting, the queue is almost empty"))
        if not s.get("paused") and s.get("posted_24h") == 0 and s.get("times"):
            out.append(("zero:" + slot, f"🕳️ {slot}: posted 0 times in the last 24 h"))
    # 3. a job failed 3+ times in 24 h
    for name, j in (row.get("jobs") or {}).items():
        if j.get("failed", 0) >= int(rules.get("job_failures", 3)):
            out.append(("job:" + name, f"🔴 {name} failed {j['failed']}× in 24 h"))
    # 4. AI quota
    if (row.get("totals") or {}).get("ai_quota_errors", 0) >= int(rules.get("quota_errors", 5)):
        out.append(("quota", "🤖 Gemini quota used up today: AI captions, memes and the AI team are failing. "
                             "Add a 2nd free Gemini key in Clip Studio → Control."))
    # 5. follower drop on any account (day vs day)
    daily = jload(DIR / "daily.json", [])
    if len(daily) >= 2:
        y = (daily[-2].get("accounts") or {})
        for k, v in (row.get("accounts") or {}).items():
            a, b = (y.get(k) or {}).get("followers"), (v or {}).get("followers")
            if a and b is not None and a - b >= max(20, a * 0.03):
                out.append(("fol:" + k, f"👥 {accs.get(k, {}).get('name', k)} lost {a - b:,} followers since yesterday"))

    sent = jload(DIR / "alerts.json", [])
    done = {s["key"] for s in sent if s.get("date") == today()}
    new = [(k, t) for k, t in out if k not in done]
    for k, t in new:
        sent.append({"date": today(), "at": int(now), "key": k, "text": t})
    jsave(DIR / "alerts.json", sent[-300:])
    new = [(k, t) for k, t in new if k.split(":")[0] not in quiet]
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if new and topic:
        try:
            requests.post("https://ntfy.sh/", json={"topic": topic, "title": f"⚠️ {len(new)} alert(s) from Clip Studio",
                          "message": "\n".join(t for _, t in new)[:1500], "tags": ["warning"], "click": APP},
                          timeout=20)
        except requests.RequestException:
            pass
    return new


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-fetch", action="store_true", help="skip Upload-Post / GitHub calls (local test)")
    ap.add_argument("--no-alerts", action="store_true")
    a = ap.parse_args()
    cfg = load_config()
    try:
        row = snapshot(cfg, fetch=not a.no_fetch)
        if not a.no_alerts:
            print("[history] alerts:", [t for _, t in alerts(cfg, row)])
    except Exception as e:                    # never break the stats job
        log_error("history", f"{type(e).__name__}: {e}")
        raise


if __name__ == "__main__":
    main()
