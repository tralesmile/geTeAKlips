"""🌱 Grower (owner, 1 Jan 2027): find what is working right now and do more of it.

Code part (no AI, runs inside the Grower agent job and on its own with `python -m clipper.growth`):
  - per slot, the median views of the last 14 days, and its "winners" of the last 7 days: posts with at least
    3x the slot's median (and at least `growth.min_views`, 800), posted more than 24 h ago
  - which streamer / hour / hook style / layout beats the slot's median (groups of 3+ posts)
  - saves it all in state/agents/growth.json

Automatic, because the owner agreed on 1 Jan (no settings change):
  - recycle.py also re-posts these relative winners to sister accounts (small accounts never reached the
    5,000-view bar), still within recycle.max_per_day
  - analyze.py tells the clip picker what is working now (winners_note), so new clips lean that way

Bigger moves (more clips of a streamer, other posting times) go to the owner as suggestions through the
Grower agent (agents.py → grower), which the Checker checks first.
"""
import json
import statistics
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from .common import ROOT, load_config

OUT = ROOT / "state" / "agents" / "growth.json"


def _hour(ts):
    return (datetime.fromtimestamp(ts, timezone.utc) + timedelta(hours=1)).strftime("%H:00")


def build(cfg=None):
    from .history import recent_posts
    cfg = cfg or load_config()
    g = cfg.get("growth") or {}
    floor = int(g.get("min_views", 800))
    ratio = float(g.get("ratio", 3))
    now = time.time()
    names = {}
    try:
        for p in json.loads((ROOT / "state" / "posts.json").read_text()):
            if p.get("request_id"):
                names[p["request_id"]] = p.get("name")
    except (OSError, ValueError):
        pass
    by_slot = defaultdict(list)
    for r in recent_posts(14):
        if r.get("slot") and r.get("views") is not None:
            by_slot[r["slot"]].append(r)
    slots, winners, patterns = {}, [], []
    for slot, rows in by_slot.items():
        if len(rows) < 5:
            continue
        med = statistics.median(r["views"] for r in rows)
        recent = [r for r in rows if now - 7 * 86400 <= r["at"] <= now - 86400]
        wins = sorted([r for r in recent if r["views"] >= max(ratio * med, floor)], key=lambda r: -r["views"])
        slots[slot] = {"posts_14d": len(rows), "median": int(med),
                       "winners": [{"hook": r.get("hook"), "views": r["views"], "streamer": r.get("streamer"),
                                    "hour": _hour(r["at"]), "name": names.get(r.get("id"))} for r in wins[:5]]}
        winners += [names[r["id"]] for r in wins if names.get(r.get("id"))]
        for key, fn in (("streamer", lambda r: r.get("streamer")), ("hour", lambda r: _hour(r["at"])),
                        ("hook style", lambda r: r.get("hook_style")), ("layout", lambda r: r.get("layout"))):
            groups = defaultdict(list)
            for r in rows:
                if fn(r):
                    groups[fn(r)].append(r["views"])
            if len(groups) < 2 or med < 20:      # tiny medians give silly ratios
                continue
            for val, vs in groups.items():
                if len(vs) >= 3 and med > 0:
                    x = statistics.median(vs) / med
                    if x >= 1.5 or x <= 0.5:
                        patterns.append({"slot": slot, "what": f"{key} {val}", "posts": len(vs),
                                         "median": int(statistics.median(vs)), "vs_slot": round(x, 1)})
    patterns.sort(key=lambda p: -p["vs_slot"])
    out = {"at": int(now), "slots": slots, "winners": sorted(set(winners)), "patterns": patterns[:30]}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    return out


def load():
    try:
        return json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def note_for_clips():
    """Short 'what works now' text for the clip picker (analyze.winners_note)."""
    g = load()
    if not g or time.time() - g.get("at", 0) > 3 * 86400:
        return ""
    good = [p for p in g.get("patterns", []) if p["vs_slot"] >= 1.5 and p["what"].split(" ")[0] in
            ("streamer", "layout")][:4]
    if not good:
        return ""
    return ("What is working on our accounts this week (pick moments that fit these when the stream has them):\n"
            + "\n".join(f"- {p['slot']}: {p['what']} gets {p['vs_slot']}x the account's usual views"
                        for p in good) + "\n\n")


if __name__ == "__main__":
    o = build()
    print(f"{len(o['winners'])} relative winners, {len(o['patterns'])} patterns")
    for s, v in o["slots"].items():
        print(s, v["median"], [w["views"] for w in v["winners"]])
