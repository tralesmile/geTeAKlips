"""What the AI team learns: did an approved change work, and what should every agent remember.

results(cfg): 7 days after a change went live, compare it with the 7 days before (adjusted for how all other
  posts moved in the same time) → proposal["outcome"]. A change that clearly hurt gets an "Undo" suggestion.
memory(cfg): state/agents/memory.json, read by every agent before it works. Only facts go in, never an AI's
  own opinion: measured results, the owner's rejections, what the Checker blocked, and rules the owner typed.
  Everything except the owner's rules expires. The owner can remove a lesson (studio.json agents.forget).
"""
import json
import statistics
import time

from .common import ROOT, log_error

DAY = 86400
WAIT = 8 * DAY            # 7 days of posts + 1 day so the last ones get their views
GOOD, BAD = 0.20, -0.20   # smaller moves are normal ups and downs
MIN_POSTS = 5
PROPS = ROOT / "state" / "agents" / "proposals.json"
MEMORY = ROOT / "state" / "agents" / "memory.json"


def _load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


def what_to_measure(p):
    """(metric, names) for a proposal, or (None, why it can't be measured)."""
    patch = p.get("patch") or {}
    slots, streamers = patch.get("profiles") or {}, patch.get("streamers") or {}
    if any(o.get("paused") is True for o in [*slots.values(), *streamers.values()]):
        return None, "paused, so there are no new posts to compare"
    if slots:
        return "median_views", sorted(slots)
    if streamers:
        return "views", sorted(streamers)
    m = p.get("measure") or {}
    on = m.get("on")
    on = [on] if isinstance(on, str) else [str(x) for x in on or []]
    if m.get("metric") in ("median_views", "views", "errors") and on:
        return m["metric"], on
    return None, "no number to compare for this one"


def _views(r):
    return int(r.get("views") or 0)


def _posts_metric(rows, metric):
    v = [_views(r) for r in rows]
    if not v:
        return 0
    return int(statistics.median(v)) if metric == "median_views" else sum(v)


def evaluate(p, rows, daily, now):
    metric, on = what_to_measure(p)
    t = p.get("done_at") or 0
    if not metric:
        return {"state": "not_measured", "why": on}
    if now < t + WAIT:
        return {"state": "measuring", "metric": metric, "on": on, "until": t + WAIT}
    out = {"state": "measured", "metric": metric, "on": on, "at": now}
    if metric == "errors":
        def avg(lo, hi):
            days = [d for d in daily if lo <= d.get("updated", 0) < hi]
            n = sum(c for d in days for s, c in (d.get("errors") or {}).items() if any(s.startswith(x) for x in on))
            return (n / len(days), len(days)) if days else (0, 0)
        (b, nb), (a, na) = avg(t - 7 * DAY, t), avg(t + DAY, t + WAIT)
        out.update(before=round(b, 1), after=round(a, 1), n_before=nb, n_after=na)
        if nb < 2 or na < 4 or not b:
            return dict(out, verdict="unclear", why="too few days with these errors before the change")
        ch = (b - a) / b                                     # fewer errors = better
    else:
        mine = lambda r: r.get("slot") in on or r.get("streamer") in on   # noqa: E731
        before = [r for r in rows if t - 7 * DAY <= r["at"] < t]
        after = [r for r in rows if t <= r["at"] < t + 7 * DAY]
        mb, ma = [r for r in before if mine(r)], [r for r in after if mine(r)]
        b, a = _posts_metric(mb, metric), _posts_metric(ma, metric)
        out.update(before=b, after=a, n_before=len(mb), n_after=len(ma))
        if len(mb) < MIN_POSTS or len(ma) < MIN_POSTS or not b:
            return dict(out, verdict="unclear", why="too few posts to be sure")
        ch = a / b - 1
        ob, oa = [r for r in before if not mine(r)], [r for r in after if not mine(r)]
        cb, ca = _posts_metric(ob, metric), _posts_metric(oa, metric)
        if len(ob) >= 10 and len(oa) >= 10 and cb and ca:    # was it just a good or bad week for everyone?
            out["others"] = round(ca / cb - 1, 2)
            ch = (a / b) / (ca / cb) - 1
    out["change"] = round(ch, 2)
    out["verdict"] = "worked" if ch >= GOOD else "hurt" if ch <= BAD else "no_effect"
    return out


def results(cfg):
    from . import history
    props = _load(PROPS, [])
    if not props:
        return []
    history.archive_posts(cfg)
    rows, daily, now = history.recent_posts(40), _load(history.DIR / "daily.json", []), int(time.time())
    fresh, extra = [], []
    for p in props:
        if p.get("status") not in ("applied", "done") or (p.get("outcome") or {}).get("state") == "measured":
            continue
        p["outcome"] = evaluate(p, rows, daily, now)
        if p["outcome"]["state"] != "measured":
            continue
        fresh.append(p)
        from .agents import still_live
        if p["outcome"]["verdict"] == "hurt" and p.get("undo") and still_live(cfg, p.get("patch") or {}):
            o = p["outcome"]
            extra.append({"id": "und" + p["id"], "at": now, "by": "reporter", "kind": "settings", "patch": p["undo"],
                          "title": ("Undo: " + p["title"])[:140], "status": "pending", "of": p["id"],
                          "why": f"After this change it went from {o['before']:,} to {o['after']:,} "
                                 f"({o['n_before']} and {o['n_after']} posts).",
                          "check": {"ok": True, "confidence": "medium", "note": "measured after 7 days"}})
    have = {p["id"] for p in props}
    _save(PROPS, props + [e for e in extra if e["id"] not in have])
    return fresh


METRIC = {"median_views": "median views per post", "views": "total views in 7 days", "errors": "errors per day"}


def outcome_text(p):
    o = p.get("outcome") or {}
    if o.get("state") != "measured":
        return ""
    word = {"worked": "WORKED", "hurt": "HURT", "no_effect": "made no real difference",
            "unclear": "result unclear"}[o["verdict"]]
    return f"{p['title']}: {word} ({METRIC[o['metric']]} {o['before']:,} → {o['after']:,})"


def memory(cfg):
    now, props = int(time.time()), _load(PROPS, [])
    mine = (cfg.get("studio") or {}).get("agents") or {}
    out = [{"id": str(x.get("id")), "kind": "rule", "text": str(x.get("text", ""))[:300], "at": x.get("at", now)}
           for x in mine.get("lessons") or [] if x.get("text")]
    for p in reversed(props):
        o, at = p.get("outcome") or {}, p.get("done_at") or p.get("at", 0)
        if o.get("state") == "measured" and o.get("verdict") != "unclear" and now - o["at"] < 60 * DAY:
            out.append({"id": "r-" + p["id"], "kind": "result", "text": outcome_text(p), "at": o["at"],
                        "expires": o["at"] + 60 * DAY})
        elif p.get("status") == "rejected" and now - at < 45 * DAY:
            out.append({"id": "n-" + p["id"], "kind": "no", "text": f"The owner said no to: {p['title']}", "at": at,
                        "expires": at + 45 * DAY})
        elif p.get("status") == "blocked" and now - at < 14 * DAY:
            out.append({"id": "b-" + p["id"], "kind": "blocked", "at": at, "expires": at + 14 * DAY,
                        "text": f"The Checker blocked \"{p['title']}\": {p.get('result', '')}"[:300]})
    forget = {str(x) for x in mine.get("forget") or []}
    keep, count = [], {}
    for m in out:                                            # newest first, a few of each kind
        count[m["kind"]] = count.get(m["kind"], 0) + 1
        if m["id"] not in forget and count[m["kind"]] <= {"rule": 20, "result": 20, "no": 12, "blocked": 6}[m["kind"]]:
            keep.append(m)
    _save(MEMORY, {"updated": now, "lessons": keep})
    return keep


def memory_text():
    ls = _load(MEMORY, {}).get("lessons") or []
    names = {"rule": "OWNER'S RULE", "result": "MEASURED", "no": "REJECTED", "blocked": "BLOCKED"}
    return "\n".join(f"- [{names.get(m['kind'], m['kind'])}] {m['text']}" for m in ls)


def update(cfg):
    """Results + memory; never breaks the job that calls it."""
    try:
        fresh = results(cfg)
        memory(cfg)
        return [outcome_text(p) for p in fresh]
    except Exception as e:
        log_error("learning", f"{type(e).__name__}: {e}")
        return []
