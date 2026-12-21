"""Weekly (Mondays) and monthly (1st) reports for Clip Studio → Reports, from state/history.

All numbers are computed here in code; the AI only adds a short comment on top (one call, optional).
Writes state/history/reports/<id>.json and reports/index.json, and pushes a summary to the phone.
  python -m clipper.periodic week|month [--date YYYY-MM-DD] [--no-ai]
"""
import argparse
import json
import os
import statistics
import time
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from .common import ROOT, load_config
from .history import DIR, accounts, jload, jsave

TZ = ZoneInfo("Europe/Skopje")
OUT = DIR / "reports"
APP = "https://tralesmile.github.io/geTeAKlips/app.html#reports"


def period(kind, ref):
    """The last full week (Mon-Sun) or month before `ref` (a date)."""
    if kind == "week":
        end = ref - timedelta(days=ref.weekday())           # this Monday
        start = end - timedelta(days=7)
        rid = f"week-{start.isocalendar()[0]}-W{start.isocalendar()[1]:02d}"
        title = f"Week {start.isocalendar()[1]} ({start:%d %b} – {end - timedelta(days=1):%d %b %Y})"
    else:
        end = ref.replace(day=1)
        start = (end - timedelta(days=1)).replace(day=1)
        rid = f"month-{start:%Y-%m}"
        title = f"{start:%B %Y}"
    return start, end, rid, title


def ts(d):
    return int(datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp())


def load_posts(start, end):
    rows = []
    m = start.replace(day=1)
    while m < end:
        rows += jload(DIR / f"posts-{m:%Y-%m}.json", [])
        m = (m + timedelta(days=32)).replace(day=1)
    return [r for r in rows if ts(start) <= r["at"] < ts(end)]


def pviews(r, pl):
    return int(((r.get("per_platform") or {}).get(pl) or {}).get("views") or (r["views"] if len(r.get("platforms") or []) <= 1 else 0))


def summarize(rows, key):
    out = {}
    for k, items in rows.items():
        v = [x[0] for x in items]
        eng = sum(x[1] for x in items)
        out[k] = {"posts": len(v), "views": sum(v), "median": int(statistics.median(v)) if v else 0,
                  "engagement": round(100 * eng / max(1, sum(v)), 2),
                  "best": max(items, key=lambda x: x[0])[2] if items else None}
    return dict(sorted(out.items(), key=lambda kv: -kv[1][key]))


def build(kind, ref, ai=True):
    cfg = load_config()
    start, end, rid, title = period(kind, ref)
    prev_start, prev_end = (start - (end - start), start) if kind == "week" else \
        ((start - timedelta(days=1)).replace(day=1), start)
    accs = accounts(cfg)

    def per_account(rows):
        g = defaultdict(list)
        for r in rows:
            for pl in r.get("platforms") or []:
                key = f"{r.get('user') or r.get('slot')}/{pl}"
                g[key].append((pviews(r, pl), r.get("likes", 0) + r.get("comments", 0) + r.get("shares", 0),
                               {"hook": r.get("hook"), "views": pviews(r, pl), "slot": r.get("slot")}))
        return summarize(g, "views")

    rows, prev = load_posts(start, end), load_posts(prev_start, prev_end)
    cur_a, prev_a = per_account(rows), per_account(prev)
    by_kind = defaultdict(list)
    by_streamer = defaultdict(list)
    for r in rows:
        by_kind[r.get("kind") or "clip"].append((r["views"], r["likes"] + r["comments"] + r["shares"], {"hook": r.get("hook"), "views": r["views"]}))
        if r.get("streamer"):
            by_streamer[r["streamer"]].append((r["views"], r["likes"] + r["comments"] + r["shares"], {"hook": r.get("hook"), "views": r["views"]}))

    # followers: first and last known value inside the period
    daily = [d for d in jload(DIR / "daily.json", []) if start.isoformat() <= d["date"] < end.isoformat()]
    fol = {}
    for key in accs:
        vals = [(d["date"], (d.get("accounts") or {}).get(key, {}).get("followers")) for d in daily]
        vals = [v for v in vals if v[1] is not None]
        if vals:
            fol[key] = {"start": vals[0][1], "end": vals[-1][1], "change": vals[-1][1] - vals[0][1]}

    accounts_out = {}
    for key, a in accs.items():
        c, p = cur_a.get(key), prev_a.get(key)
        if not (c or fol.get(key)):
            continue
        accounts_out[key] = {"name": a["name"], **(c or {"posts": 0, "views": 0, "median": 0, "engagement": 0}),
                             "prev_views": (p or {}).get("views", 0), "prev_median": (p or {}).get("median", 0),
                             "followers": fol.get(key)}
        pv, cv = accounts_out[key]["prev_median"], accounts_out[key]["median"]
        accounts_out[key]["trend"] = "new" if not p else "up" if cv > pv * 1.15 else "down" if cv < pv * 0.85 else "flat"

    jobs = defaultdict(lambda: [0, 0])
    errs = defaultdict(int)
    for d in daily:
        for n, j in (d.get("jobs") or {}).items():
            jobs[n][0] += j.get("ok", 0)
            jobs[n][1] += j.get("failed", 0)
        for s, c in (d.get("errors") or {}).items():
            errs[s] += c
    props = [p for p in jload(ROOT / "state" / "agents" / "proposals.json", []) if ts(start) <= p.get("at", 0) < ts(end)]
    tips = [t for t in jload(ROOT / "state" / "betting.json", {}).get("tips", [])
            if start.isoformat() <= str(t.get("date", "")) < end.isoformat() and t.get("won") in (True, False)]
    goals = goal_progress(cfg, accs)

    rep = {
        "id": rid, "kind": kind, "title": title, "start": start.isoformat(), "end": end.isoformat(),
        "made_at": int(time.time()),
        "totals": {"posts": len(rows), "views": sum(r["views"] for r in rows),
                   "prev_posts": len(prev), "prev_views": sum(r["views"] for r in prev),
                   "followers_change": sum(f["change"] for f in fol.values())},
        "accounts": accounts_out,
        "kinds": summarize(by_kind, "median"),
        "streamers": dict(list(summarize(by_streamer, "median").items())[:12]),
        "top": [{"hook": r.get("hook"), "slot": r.get("slot"), "kind": r.get("kind"), "views": r["views"]}
                for r in sorted(rows, key=lambda r: -r["views"])[:10]],
        "health": {"jobs": {n: {"ok": o, "failed": f} for n, (o, f) in jobs.items()
                            if n != "pages build and deployment"},
                   "errors": dict(sorted(errs.items(), key=lambda kv: -kv[1])[:12])},
        "team": {"proposals": len(props), "approved": sum(p["status"] in ("approved", "applied", "done") for p in props),
                 "rejected": sum(p["status"] == "rejected" for p in props)},
        "tips": {"settled": len(tips), "won": sum(t["won"] is True for t in tips)},
        "goals": goals,
    }
    if ai:
        rep["comment"] = ai_comment(cfg, rep)
    OUT.mkdir(parents=True, exist_ok=True)
    jsave(OUT / f"{rid}.json", rep)
    idx = [x for x in jload(OUT / "index.json", []) if x["id"] != rid]
    idx.append({"id": rid, "kind": kind, "title": title, "made_at": rep["made_at"],
                "views": rep["totals"]["views"], "posts": rep["totals"]["posts"]})
    jsave(OUT / "index.json", sorted(idx, key=lambda x: x["id"]))
    push(rep)
    return rep


def goal_progress(cfg, accs):
    """Goals set in Clip Studio (studio.json → goals) with their current value."""
    goals = (cfg.get("studio") or {}).get("goals") or []
    daily = jload(DIR / "daily.json", [])
    last = daily[-1] if daily else {}
    week_ago = time.time() - 7 * 86400
    recent = []
    for path in sorted(DIR.glob("posts-*.json"))[-2:]:
        recent += [r for r in jload(path, []) if r["at"] >= week_ago]
    out = []
    for g in goals:
        key, metric = g.get("account"), g.get("metric", "followers")
        mine = [pviews(r, key.split("/")[1]) for r in recent
                if key and f"{r.get('user')}/{key.split('/')[1]}" == key and key.split("/")[1] in (r.get("platforms") or [])]
        cur = {"followers": ((last.get("accounts") or {}).get(key) or {}).get("followers"),
               "views_week": sum(mine), "median_views": int(statistics.median(mine)) if mine else 0,
               "posts_week": len(mine)}.get(metric)
        out.append({**g, "name": accs.get(key, {}).get("name", key), "current": cur,
                    "pct": round(100 * cur / g["target"]) if cur is not None and g.get("target") else None})
    return out


def date_min():
    return datetime(2026, 11, 1).date()


def rep_end(rep):
    return datetime.strptime(rep["end"], "%Y-%m-%d").date()


def ai_comment(cfg, rep):
    try:
        from .llm import complete
        slim = {k: rep[k] for k in ("title", "totals", "accounts", "kinds", "top", "tips", "goals")}
        daily = jload(DIR / "daily.json", [])
        notes = (f"Post history starts {datetime.fromtimestamp(min((r['at'] for r in load_posts(date_min(), rep_end(rep))), default=0), TZ):%d %b %Y}; "
                 f"follower history starts {daily[0]['date'] if daily else 'today'}. If the 'before' numbers are tiny or 0, "
                 "the history is too short: do not call that growth. followers_change 0 or null = no follower history "
                 "yet, not a loss. Only say an account grew or fell when its prev_views/prev_median are above 0. "
                 "Goals: only mention goals listed under goals.")
        txt = complete(cfg, "You write the short comment on top of a social media report for the owner (not a "
                       "programmer, reads on his phone). Using ONLY these numbers, write 4-6 short bullet lines in "
                       "plain English: what worked best (account, type, post), what is weak, the one best thing to do "
                       "next, and any goal at risk. Name accounts. Never invent numbers. No intro.\n"
                       f"Data notes: {notes}\n\n" + json.dumps(slim, ensure_ascii=False)[:9000], max_tokens=800)
        return txt.replace("**", "").replace("`", "").strip()
    except Exception as e:                      # the report works without it
        print(f"[periodic] no AI comment: {e}")
        return ""


def push(rep):
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return
    t = rep["totals"]
    ch = lambda a, b: f"{'+' if a >= b else ''}{round(100 * (a - b) / b)}%" if b else "new"   # noqa: E731
    best = sorted(rep["accounts"].values(), key=lambda a: -a["views"])[:3]
    lines = [f"{t['posts']} posts · {t['views']:,} views ({ch(t['views'], t['prev_views'])})",
             f"Followers {t['followers_change']:+,}" if t["followers_change"] else ""]
    lines += [f"• {a['name']}: {a['views']:,} views, median {a['median']:,} ({a['trend']})" for a in best]
    if rep.get("comment"):
        lines += ["", rep["comment"][:600]]
    try:
        requests.post("https://ntfy.sh/", json={"topic": topic, "title": f"📑 {rep['title']} report",
                      "message": "\n".join(x for x in lines if x is not None)[:1800], "tags": ["bar_chart"],
                      "click": APP}, timeout=20)
    except requests.RequestException:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=["week", "month"])
    ap.add_argument("--date", help="pretend today is this date (YYYY-MM-DD)")
    ap.add_argument("--no-ai", action="store_true")
    a = ap.parse_args()
    ref = datetime.strptime(a.date, "%Y-%m-%d").date() if a.date else datetime.now(TZ).date()
    rep = build(a.kind, ref, ai=not a.no_ai)
    print(f"[periodic] {rep['id']}: {rep['totals']}")


if __name__ == "__main__":
    main()
