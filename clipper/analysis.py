"""Twice-weekly performance report (Mon + Thu), written by the AI from the stats.

Saves state/reports/<date>.json (numbers + the AI's report) and
state/reports/index.json for Clip Studio's Insights tab, and pushes a short
summary to the phone (ntfy).
"""
import collections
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
    d = collections.defaultdict(lambda: [0, 0, 0])
    for p, pl, v, l in items:
        k = key(p, pl)
        d[k][0] += 1
        d[k][1] += v
        d[k][2] += l
    return {k: {"posts": n, "views": v, "avg": round(v / n) if n else 0, "likes": l}
            for k, (n, v, l) in sorted(d.items(), key=lambda kv: -kv[1][1])}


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
    out["memes_by_format"] = {k: {"n": len(v), "avg": round(sum(v) / len(v))} for k, v in fm.items()}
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
## Experiment for the coming days  (one small A/B idea)
Only use the numbers given; don't invent data. Be direct."""


def main():
    cfg = load_config()
    data = summary(cfg)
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
