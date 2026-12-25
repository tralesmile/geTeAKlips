"""Twice-weekly performance report (Mon + Thu), written by the AI from the stats.

Saves state/reports/<date>.json (numbers + the AI's report) and
state/reports/index.json for Clip Studio's Insights tab, and pushes a short
summary to the phone (ntfy).
"""
import collections
import statistics
import json
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from .common import ROOT, load_config, log_error
from .llm import complete

DAY = 86400


def load(path, default):
    try:
        return json.loads((ROOT / path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def rows(posts, since, until):
    for p in posts:
        if since <= p.get("posted_at", 0) < until:
            for pl, x in (p.get("per_platform") or {}).items():
                yield p, pl, (x or {}).get("views") or 0, (x or {}).get("likes") or 0


def agg(items, key):
    """Per group: posts, total views, MEDIAN views (one viral post can't swing it, owner 25 Dec), the share of
    posts above their own account's median ("hit rate"), likes. "avg" is kept for old readers."""
    items = list(items)
    acc = collections.defaultdict(list)
    for p, pl, v, l in items:
        acc[f"{p.get('profile') or p['streamer']}/{pl}"].append(v)
    normal = {k: statistics.median(v) for k, v in acc.items()}
    d = collections.defaultdict(lambda: [[], 0, 0])
    for p, pl, v, l in items:
        k = key(p, pl)
        d[k][0].append(v)
        d[k][2] += l
        d[k][1] += v > normal[f"{p.get('profile') or p['streamer']}/{pl}"]
    return {k: {"posts": len(vs), "views": sum(vs), "median": round(statistics.median(vs)),
                "above_account_median": f"{round(100 * up / len(vs))}%", "avg": round(sum(vs) / len(vs)),
                "likes": l}
            for k, (vs, up, l) in sorted(d.items(), key=lambda kv: -statistics.median(kv[1][0]))}


def summary(cfg):
    tz = ZoneInfo(cfg["posting"].get("timezone", "UTC"))
    stats = load("state/stats.json", {"posts": []})["posts"]
    now = time.time()
    cur, prev = list(rows(stats, now - 7 * DAY, now)), list(rows(stats, now - 14 * DAY, now - 7 * DAY))
    acct = lambda p, pl: f"{p.get('profile') or p['streamer']}/{pl}"
    out = {
        "period": "last 7 days vs the 7 days before",
        "totals": {"views": sum(r[2] for r in cur), "posts": len(cur),
                   "views_prev": sum(r[2] for r in prev), "posts_prev": len(prev)},
        "by_streamer_platform": agg(cur, lambda p, pl: f"{p['streamer']}/{pl}"),
        "by_streamer_platform_prev": agg(prev, lambda p, pl: f"{p['streamer']}/{pl}"),
        "by_hour_skopje": agg(cur, lambda p, pl: datetime.fromtimestamp(p["posted_at"], tz).strftime("%H:00")),
        "top_posts": [{"hook": p.get("hook"), "streamer": p["streamer"], "platform": pl, "views": v}
                      for p, pl, v, l in sorted(cur, key=lambda r: -r[2])[:12]],
        "worst_posts": [{"hook": p.get("hook"), "streamer": p["streamer"], "platform": pl, "views": v}
                        for p, pl, v, l in sorted(cur, key=lambda r: r[2])[:8]],
    }
    memes = [m for m in load("state/memes.json", []) if m.get("views") is not None][-30:]
    fm = collections.defaultdict(list)
    for m in memes:
        fm[m.get("format")].append(m["views"])
    out["memes_by_format"] = {k: {"n": len(v), "median": round(statistics.median(v)), "avg": round(sum(v) / len(v))}
                              for k, v in fm.items()}
    # real comments: our own first comment is subtracted (66% of posts show exactly 1 = only ours)
    real = [max(0, ((x or {}).get("comments") or 0) - (1 if p.get("hook") else 0))
            for p in stats if now - 7 * DAY <= p.get("posted_at", 0) for x in (p.get("per_platform") or {}).values()]
    out["real_comments_7d"] = {"total": sum(real), "posts_with_any": sum(1 for c in real if c)}
    out["note"] = "Judge by median and above_account_median, never by avg (one viral post swings it)."
    tips = [t for t in load("state/betting.json", {"tips": []})["tips"] if t.get("won") in (True, False)][-21:]
    out["tips_last_21"] = {"won": sum(1 for t in tips if t["won"]), "settled": len(tips),
                           "examples": [f"{t.get('home')}-{t.get('away')} {t.get('tip')}: "
                                        f"{'won' if t['won'] else 'lost'}" for t in tips[-8:]]}
    errs = [e for e in load("state/errors.json", []) if e.get("at", 0) > now - 7 * DAY]
    out["errors_7d"] = collections.Counter(e["source"] for e in errs).most_common(8)
    prof = cfg["posting"]["profiles"]
    out["schedule"] = {n: {"times": p.get("times"), "platforms": p.get("platforms"),
                           "streamers": p.get("streamers"), "paused": p.get("paused", False)}
                       for n, p in prof.items()}
    return out


ALLOWED_HOURS = list(range(13, 24)) + [0, 1, 2, 3]     # hours the posting runs cover (Skopje)


def account_of(post, platform, profs, tz):
    """Which account a post ran on (new posts store it; older ones: nearest slot)."""
    if post.get("profile"):
        return post["profile"]
    at = datetime.fromtimestamp(post["posted_at"], tz)
    m = at.hour * 60 + at.minute
    best, dist = None, 9999
    for name, acct in profs.items():
        if post["streamer"] in acct.get("streamers", []) and platform in acct.get("platforms", []):
            for t in acct.get("times") or []:
                d = abs(int(t[:2]) * 60 + int(t[3:5]) - m)
                d = min(d, 1440 - d)
                if d < dist:
                    best, dist = name, d
    return best


def best_times(cfg):
    """Per clip account: average views by posting hour (last 14 days) and a suggested
    schedule: keep the strong hours, swap the weakest for an untested hour (exploring)."""
    import random
    from .post import profiles
    tz = ZoneInfo(cfg["posting"].get("timezone", "UTC"))
    profs = profiles(cfg)
    stats = load("state/stats.json", {"posts": []})["posts"]
    hours = collections.defaultdict(lambda: collections.defaultdict(list))
    for p in stats:
        if time.time() - p.get("posted_at", 0) > 14 * DAY:
            continue
        for pl, x in (p.get("per_platform") or {}).items():
            acc = account_of(p, pl, profs, tz)
            if acc and pl in (profs.get(acc) or {}).get("platforms", []):
                hours[acc][datetime.fromtimestamp(p["posted_at"], tz).hour].append((x or {}).get("views") or 0)
    out = {}
    for name, acct in profs.items():
        if acct.get("kind", "clips") != "clips" or not acct.get("times"):
            continue
        h = {hr: v for hr, v in hours.get(name, {}).items() if len(v) >= 2}
        if sum(len(v) for v in h.values()) < 8:
            continue
        avg = {hr: statistics.median(v) for hr, v in h.items()}      # median, not mean (25 Dec)
        cur = sorted(acct["times"])
        k = len(cur)
        ranked = sorted(avg, key=lambda hr: -avg[hr])
        keep = []
        for hr in ranked:                       # best measured hours, 2 h apart
            if len(keep) >= max(1, k - 1):
                break
            if all(min(abs(hr - x), 24 - abs(hr - x)) >= 2 for x in keep):
                keep.append(hr)
        night = any(int(t[:2]) < 4 for t in cur)    # US-time accounts may use 00-03
        pool = [hr for hr in ALLOWED_HOURS if hr >= 13 or night]
        untested = [hr for hr in pool if hr not in avg and
                    all(min(abs(hr - x), 24 - abs(hr - x)) >= 2 for x in keep)]
        rnd = random.Random(f"{name}{time.strftime('%Y%W')}")
        while len(keep) < k and untested:       # explore one new hour each time
            keep.append(untested.pop(rnd.randrange(len(untested))))
        sugg = sorted(f"{hr:02d}:07" for hr in keep)
        out[name] = {"current": cur, "suggested": sugg,
                     "avg_by_hour": {f"{hr:02d}:00": round(v) for hr, v in sorted(avg.items())}}
    return out


def statistics_mean(v):
    return sum(v) / len(v) if v else 0


def hook_ab():
    stats = {p["name"]: p for p in load("state/stats.json", {"posts": []})["posts"]}
    res = collections.defaultdict(list)
    for p in load("state/posts.json", []):
        style = p.get("hook_style")
        st = stats.get(p.get("name"))
        if style and st:
            res[style].append(max([(x or {}).get("views") or 0 for x in
                                   (st.get("per_platform") or {}).values()] or [0]))
    return {k: {"posts": len(v), "avg": round(statistics_mean(v))} for k, v in res.items()}


def apply_auto_times(cfg, sugg):
    """Accounts with 'auto times' on in Clip Studio get the suggested schedule."""
    studio_path = ROOT / "studio.json"
    studio = load("studio.json", {})
    changed = []
    for name, s in sugg.items():
        o = (studio.get("profiles") or {}).get(name) or {}
        if o.get("auto_times") and s["suggested"] != s["current"]:
            studio.setdefault("profiles", {}).setdefault(name, {})["times"] = s["suggested"]
            changed.append(f"{name}: {', '.join(s['current'])} -> {', '.join(s['suggested'])}")
    if changed:
        studio_path.write_text(json.dumps(studio, indent=2, ensure_ascii=False) + "\n")
    return changed


PROMPT = """You are the growth analyst for a one-person short-video business (automated
clip accounts on TikTok/Instagram/YouTube, a Serbian meme Instagram "yugoslovenko",
a Serbian football tips Instagram "tipsterko"). Audience is mostly in North Macedonia /
the Balkans, except the Kai Cenat and Biciklom (Dom) accounts which target the US.

Here are the numbers (JSON):
{data}

Write a short report in English, in Markdown, max ~350 words, with these sections:
## Summary  (2-3 sentences: overall trend vs the week before, with numbers)
## What works  (bullets with numbers: streamers, hooks, formats, hours)
## What doesn't  (bullets with numbers)
## Do this next  (3-5 concrete changes: e.g. "move X to 4 posts/day", "pause streamer Y",
   "post at 19:00 instead of 13:00", "more hooks about money"; say which account)
## Experiment for the coming days  (one small A/B idea; mention the hook A/B result
   (A = statement hooks, B = question/curiosity hooks) and the suggested posting times)
Only use the numbers given; don't invent data. Be direct."""


def main():
    from .common import switch
    cfg = load_config()
    if not switch("reports"):
        print("reports are switched off in Clip Studio")
        return
    data = summary(cfg)
    try:
        data["best_times"] = best_times(cfg)
        data["auto_times_applied"] = apply_auto_times(cfg, data["best_times"])
        (ROOT / "state" / "suggested_times.json").write_text(json.dumps(
            {"at": int(time.time()), "accounts": data["best_times"],
             "applied": data["auto_times_applied"]}, indent=1))
    except Exception as e:
        log_error("analysis", f"best times: {e}")
    data["hook_ab_test"] = hook_ab()
    try:
        text = complete(cfg, PROMPT.format(data=json.dumps(data, ensure_ascii=False)[:60000]), 6000)
    except Exception as e:
        log_error("analysis", e)
        text = f"(AI report failed: {e})"
    day = datetime.now(ZoneInfo(cfg["posting"].get("timezone", "UTC"))).strftime("%Y-%m-%d")
    folder = ROOT / "state" / "reports"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{day}.json").write_text(json.dumps({"date": day, "at": int(time.time()),
                                                    "summary": data, "text": text},
                                                   indent=1, ensure_ascii=False), encoding="utf-8")
    idx = load("state/reports/index.json", [])
    idx = [r for r in idx if r["date"] != day] + [{"date": day, "views": data["totals"]["views"],
                                                     "posts": data["totals"]["posts"]}]
    (folder / "index.json").write_text(json.dumps(idx[-60:], indent=1), encoding="utf-8")
    print(text)
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if topic:
        first = text.split("## What works")[0].replace("## Summary", "").strip()[:900]
        try:
            requests.post("https://ntfy.sh/", json={
                "topic": topic, "title": "📊 Weekly report ready", "message": first,
                "click": "https://tralesmile.github.io/geTeAKlips/app.html#insights"}, timeout=20)
        except requests.RequestException:
            pass


if __name__ == "__main__":
    main()
