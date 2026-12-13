"""Trend radar: which streamers are worth clipping right now.

For every streamer we clip (and a watch-list of candidates from config `radar`),
it checks how active they are (recent streams) and how our clips of them perform,
then suggests: boost (more clips), pause (weak), add (strong candidate).
With the "radar_auto" switch on (Clip Studio → Settings) it applies boost/pause
itself through studio.json. Results: state/radar.json → radar.html.
"""
import json
import statistics
import time

from .common import ROOT, load_config, log_error, run, switch, ytdlp_base

DAY = 86400


def load(path, default):
    try:
        return json.loads((ROOT / path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def channel_url(platform, slug):
    return {"kick": f"https://kick.com/{slug}/videos",
            "twitch": f"https://www.twitch.tv/{slug}/videos?filter=archive",
            "youtube": f"https://www.youtube.com/@{slug}/streams"}[platform]


def activity(platform, slug):
    """Recent streams: count, hours, average views (whatever the site exposes)."""
    try:
        data = json.loads(run(ytdlp_base() + ["--flat-playlist", "-J", "--playlist-end", "12",
                                              channel_url(platform, slug)], capture=True))
    except Exception as e:
        return {"error": str(e)[-200:]}
    ents = data.get("entries") or []
    views = [e.get("view_count") for e in ents if e.get("view_count")]
    durs = [e.get("duration") or 0 for e in ents]
    ts = [e.get("timestamp") for e in ents if e.get("timestamp")]
    recent = [e for e in ents if e.get("timestamp") and time.time() - e["timestamp"] < 7 * DAY]
    return {"vods": len(ents), "vods_7d": len(recent) if ts else None,
            "hours": round(sum(durs) / 3600, 1), "avg_vod_views": round(statistics.mean(views)) if views else None,
            "last": max(ts) if ts else None,
            "latest_title": (ents[0].get("title") or "")[:80] if ents else ""}


def our_performance(stats):
    by = {}
    for p in stats:
        if time.time() - p.get("posted_at", 0) > 7 * DAY:
            continue
        v = max([(x or {}).get("views") or 0 for x in (p.get("per_platform") or {}).values()] or [0])
        by.setdefault(p["streamer"], []).append(v)
    return {k: {"posts": len(v), "avg": round(statistics.mean(v)), "best": max(v)} for k, v in by.items()}


def platform_of(st):
    url = st.get("url") or ""
    return "kick" if "kick.com" in url else "youtube" if "youtube.com" in url else "twitch"


def slug_of(st):
    url = st.get("url") or ""
    if "kick.com/" in url:
        return url.split("kick.com/")[1].split("/")[0]
    return st.get("twitch") or st["name"]


def main():
    cfg = load_config()
    if not switch("radar"):
        print("radar is switched off in Clip Studio")
        return
    rcfg = cfg.get("radar") or {}
    perf = our_performance(load("state/stats.json", {"posts": []})["posts"])
    rows = []
    for st in cfg["streamers"]:
        if st.get("pool"):
            continue
        a = activity(platform_of(st), slug_of(st))
        rows.append(dict(a, name=st["name"], credit=st.get("credit", st["name"]),
                         platform=platform_of(st), ours=True, paused=bool(st.get("paused")),
                         perf=perf.get(st["name"]), queue_target=st.get("queue_target")))
    for c in rcfg.get("candidates", []):
        a = activity(c["platform"], c["slug"])
        rows.append(dict(a, name=c["slug"], credit=c.get("name", c["slug"]), platform=c["platform"],
                         ours=False, group=c.get("group", ""), note=c.get("note", "")))
    # suggestions
    ours = [r for r in rows if r["ours"] and r.get("perf") and r["perf"]["posts"] >= 4]
    med = statistics.median([r["perf"]["avg"] for r in ours]) if ours else 0
    protect = set(rcfg.get("protect", []))
    for r in rows:
        p, tip, act = r.get("perf"), "", None
        if r["ours"] and p and p["posts"] >= rcfg.get("min_posts", 6) and med:
            if p["avg"] >= 2 * med:
                tip, act = f"Strong: {p['avg']} avg views vs {round(med)} typical → clip more", "boost"
            elif p["avg"] <= 0.25 * med and r["name"] not in protect:
                tip, act = f"Weak: {p['avg']} avg views vs {round(med)} typical → pause", "pause"
        if r["ours"] and r.get("vods_7d") == 0:
            tip = (tip + " · " if tip else "") + "no streams in the last 7 days"
        if not r["ours"] and (r.get("avg_vod_views") or 0) and not r.get("error"):
            tip, act = "Candidate: active and watched → worth a test", "add"
        r["suggestion"], r["action"] = tip, act
        score = (p["avg"] if p else 0) * 2 + (r.get("avg_vod_views") or 0) / 50 + (r.get("vods_7d") or 0) * 20
        r["score"] = round(score)
    rows.sort(key=lambda r: -r["score"])
    applied = []
    if switch("radar_auto"):
        studio_path = ROOT / "studio.json"
        studio = load("studio.json", {})
        sts = studio.setdefault("streamers", {})
        for r in rows:
            if not r["ours"] or r["action"] not in ("boost", "pause"):
                continue
            o = sts.setdefault(r["name"], {})
            if r["action"] == "pause" and not o.get("paused"):
                o["paused"] = True
                applied.append(f"paused {r['name']}")
            if r["action"] == "boost":
                cur = o.get("queue_target") or r.get("queue_target") or cfg.get("clips_per_streamer", 3)
                if cur < 5:
                    o["queue_target"] = cur + 1
                    applied.append(f"{r['name']}: {cur + 1} clips waiting")
        if applied:
            studio_path.write_text(json.dumps(studio, indent=2, ensure_ascii=False) + "\n")
    (ROOT / "state" / "radar.json").write_text(json.dumps(
        {"updated": int(time.time()), "typical_avg": round(med), "rows": rows, "applied": applied},
        indent=1, ensure_ascii=False))
    for r in rows:
        print(f"{r['score']:6} {r['name']:15} {r['platform']:7} {r.get('suggestion', '')}")
    if applied:
        print("applied:", applied)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log_error("radar", e)
        raise
