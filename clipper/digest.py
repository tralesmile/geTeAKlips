"""Small daily summary of everything the bot knows, for the AI agents (and Claude).

The agents read this one file instead of the big raw state files, which keeps every AI
call short (free Gemini quota) and the numbers exact (computed here, not by the AI).
Writes state/agents/digest.json.  Run: python -m clipper.digest
"""
import json
import os
import statistics
import time
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

from .common import ROOT, load_config

TZ = ZoneInfo("Europe/Skopje")
OUT = ROOT / "state" / "agents" / "digest.json"


def load(path, default):
    try:
        return json.loads((ROOT / path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _views(p, platform):
    return int(((p.get("per_platform") or {}).get(platform) or {}).get("views") or 0)


def perf(posts, since, until):
    """Per account (slot) + platform: posts, total, median, best, best hook."""
    groups = defaultdict(list)
    for p in posts:
        if not (since <= p.get("posted_at", 0) < until):
            continue
        for pl in p.get("platforms") or []:
            groups[f"{p.get('profile')}/{pl}"].append((_views(p, pl), p))
    out = {}
    for key, items in groups.items():
        v = [x[0] for x in items]
        best = max(items, key=lambda x: x[0])
        out[key] = {"posts": len(v), "views": sum(v), "median": int(statistics.median(v)),
                    "best": best[0], "best_hook": (best[1].get("hook") or "")[:90],
                    "best_streamer": best[1].get("streamer")}
    return dict(sorted(out.items(), key=lambda kv: -kv[1]["views"]))


def by_key(posts, since, keyfn):
    acc = defaultdict(lambda: [0, 0])
    for p in posts:
        if p.get("posted_at", 0) < since:
            continue
        for pl in p.get("platforms") or []:
            k = keyfn(p, pl)
            acc[k][0] += 1
            acc[k][1] += _views(p, pl)
    return {k: {"posts": n, "avg": int(v / n)} for k, (n, v) in
            sorted(acc.items(), key=lambda kv: -kv[1][1] / max(kv[1][0], 1)) if n}


def audience_summary():
    """Followers now and a short who-watches per account (from state/history, see clipper/history.py)."""
    daily = load("state/history/daily.json", [])
    names = {k: v.get("name", k) for k, v in load("state/history/accounts.json", {}).get("accounts", {}).items()}
    last, week = (daily[-1] if daily else {}), (daily[-8] if len(daily) >= 8 else {})
    fol = {}
    for k, v in (last.get("accounts") or {}).items():
        if isinstance(v, dict) and v.get("followers") is not None:
            before = ((week.get("accounts") or {}).get(k) or {}).get("followers")
            fol[names.get(k, k)] = {"followers": v["followers"], "views_30d": v.get("views"),
                                    "change_7d": v["followers"] - before if before is not None else None}
    top = lambda d, n=3: [f"{k} {round(100 * c / max(1, sum(d.values())))}%" for k, c in   # noqa: E731
                          sorted(d.items(), key=lambda x: -x[1])[:n]] if isinstance(d, dict) else []
    pct = lambda xs, key: [f"{x[key]} {round(100 * float(x.get('percentage') or 0))}%" for x in xs[:3]]  # noqa: E731
    aud = {}
    for k, a in load("state/history/audience.json", {}).items():
        row = {}
        f = a.get("followers") or {}
        if any(f.values()):
            row.update(countries=top(f.get("country")), ages=top(f.get("age")), gender=top(f.get("gender")))
        if a.get("countries"):
            row.update(countries=pct(a["countries"], "country"), ages=pct(a.get("ages") or [], "age"),
                       gender=pct(a.get("genders") or [], "gender"))
        hrs = [h for h in a.get("online_hours") or [] if h.get("followers_online")]
        if hrs:
            row["online_peak"] = [f"{int(h['hour']):02d}:00" for h in sorted(hrs, key=lambda h: -h["followers_online"])[:4]]
        if row:
            aud[names.get(k, k)] = row
    return fol, aud


def build():
    cfg = load_config()
    now = int(time.time())
    day = 86400
    stats = load("state/stats.json", {}).get("posts", [])
    posts = load("state/posts.json", [])
    posts = posts if isinstance(posts, list) else posts.get("posts", [])
    errors = load("state/errors.json", [])
    queue = (load("state/queue.json", {}) or {}).get("clips", [])
    betting = load("state/betting.json", {}).get("tips", [])
    radar = load("state/radar.json", {})
    profs = (cfg.get("posting") or {}).get("profiles") or {}

    # errors in the last 24 h, grouped
    err = defaultdict(lambda: {"count": 0, "last": ""})
    for e in errors:
        if e.get("at", 0) >= now - day:
            g = err[e.get("source", "?")]
            g["count"] += e.get("count", 1)
            g["last"] = str(e.get("message", ""))[:160]

    # queue: clips waiting per streamer, and slots that have nothing to post
    q = defaultdict(int)
    for c in queue:
        q[c.get("streamer")] += 1
    members = {n: list(p.get("streamers") or []) for n, p in profs.items()}
    first = next((n for n, p in profs.items() if p.get("kind", "clips") == "clips" and not p.get("streamers")), None)
    for st in cfg.get("streamers") or []:          # same rule as the website's profilesOf()
        if st.get("paused"):
            continue
        n = st.get("profile") if st.get("profile") in members else first
        if n and st["name"] not in members[n]:
            members[n].append(st["name"])
    slots = {}
    for name, p in profs.items():
        kind = p.get("kind", "clips")
        posted_24h = sum(1 for x in posts if x.get("profile") == name and x.get("posted_at", 0) >= now - day)
        if kind == "memes":      # memes are logged in state/memes.json, not posts.json (27 Dec: false "posted 0" alert)
            try:
                memes = json.loads((ROOT / "state" / "memes.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                memes = []
            posted_24h += sum(1 for x in memes if x.get("posted_at", 0) >= now - day)
        row = {"kind": kind, "times": p.get("times") or [], "platforms": p.get("platforms") or [],
               "paused": bool(p.get("paused")), "posted_24h": posted_24h}
        if kind == "clips":
            row["streamers"] = members[name]
            row["waiting_clips"] = sum(q[s] for s in members[name])
        slots[name] = row

    # tipsterko record
    done = [t for t in betting if t.get("won") in (True, False)]
    wins = sum(1 for t in done if t.get("won") is True)

    memes = [m for m in load("state/memes.json", []) if m.get("posted_at")]   # memes have their own log
    since = lambda rows, days: [r for r in rows if r.get("posted_at", 0) >= now - days * day]   # noqa: E731

    out = {
        "made_at": now,
        "made_local": datetime.fromtimestamp(now, TZ).strftime("%Y-%m-%d %H:%M"),
        "totals": {
            "views_7d": sum(_views(p, pl) for p in since(stats, 7) for pl in p.get("platforms") or [])
            + sum(int(m.get("views") or 0) for m in since(memes, 7)),
            "posts_7d": len(since(posts, 7)) + len(since(memes, 7)),
            "posts_24h": len(since(posts, 1)) + len(since(memes, 1)),
            "queue": len(queue),
        },
        "accounts_7d": perf(stats, now - 7 * day, now),
        "accounts_prev_7d": perf(stats, now - 14 * day, now - 7 * day),
        "streamers_7d": by_key(stats, now - 7 * day, lambda p, pl: f"{p.get('streamer')}/{pl}"),
        "hours_7d": by_key(stats, now - 7 * day,
                           lambda p, pl: datetime.fromtimestamp(p["posted_at"], TZ).strftime("%H:00")),
        "hook_ab_7d": by_key([p for p in stats if p.get("hook_style")], now - 7 * day,
                             lambda p, pl: f"hook {p.get('hook_style')}/{pl}"),
        "top_posts_7d": [{"profile": p.get("profile"), "streamer": p.get("streamer"),
                          "hook": (p.get("hook") or "")[:90], "views": p.get("views", 0)}
                         for p in sorted((p for p in stats if p.get("posted_at", 0) >= now - 7 * day),
                                         key=lambda p: -p.get("views", 0))[:8]],
        "errors_24h": dict(sorted(err.items(), key=lambda kv: -kv[1]["count"])),
        "queue_by_streamer": dict(q),
        "slots": slots,
        "tipsterko": {"settled": len(done), "wins": wins},
        "radar": [{k: r.get(k) for k in ("name", "ours", "paused", "perf", "suggestion", "vods_7d")}
                  for r in (radar.get("rows") or [])[:14]],
        "audience_notes": cfg.get("audience_notes") or (cfg.get("agents") or {}).get("audience_notes") or [],
    }
    out["followers"], out["audience"] = audience_summary()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    return out


if __name__ == "__main__":
    d = build()
    print(f"digest: {d['totals']} · {len(d['errors_24h'])} error sources · {len(d['slots'])} slots")
