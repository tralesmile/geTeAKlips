"""Re-post winners: a clip that did well on one account goes to the other accounts
that post the same streamer (never back to the account where it already ran).

Copies come from the "posted" release (post.py keeps every posted clip ~8 days).
Records in state/recycled.json which accounts must skip each re-posted copy.
"""
import json
import time

from .common import ROOT, WORK, load_config, log_error, run, switch


def load(path, default):
    try:
        return json.loads((ROOT / path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def main():
    cfg = load_config()
    rc = cfg.get("recycle") or {}
    if not switch("recycle"):
        print("recycling is switched off in Clip Studio")
        return
    min_views = rc.get("min_views", 5000)
    after = rc.get("after_hours", 36) * 3600
    per_day = rc.get("max_per_day", 3)
    stats = {p["name"]: p for p in load("state/stats.json", {"posts": []})["posts"]}
    posts = load("state/posts.json", [])
    state = load("state/recycled.json", {})
    done_from = {v.get("from") for v in state.values() if isinstance(v, dict)}
    today = time.strftime("%Y-%m-%d")
    made_today = sum(1 for v in state.values() if isinstance(v, dict) and v.get("day") == today)
    try:
        posted = {a["name"] for a in json.loads(run(
            ["gh", "api", f"repos/{_repo()}/releases/tags/posted"], capture=True))["assets"]}
    except Exception:
        print("no posted copies yet")
        return
    try:                              # 1 Jan: the Grower's winners (3x their account's median) count too
        from .growth import load as growth
        relative = set(growth().get("winners") or [])
    except Exception:
        relative = set()
    rel_min = rc.get("relative_min_views", 800)
    cands = []
    for p in posts:
        name = p.get("name", "")
        if name in done_from or name not in posted or name.split("_")[1] == "r":
            continue
        age = time.time() - p.get("posted_at", 0)
        views = max([(x or {}).get("views") or 0 for x in
                     ((stats.get(name) or {}).get("per_platform") or {}).values()] or [0])
        if (views >= min_views or (name in relative and views >= rel_min)) and after <= age <= 7 * 86400:
            cands.append((views, p))
    cands.sort(key=lambda x: -x[0])
    # 2 Jan: two runs at once re-posted the same clip twice (yugomemi got it at 14:11 and 17:10 on 26 Dec);
    # also skip a clip whose re-post copy is already waiting in the queue or was posted before
    try:
        queued = {a["name"] for a in json.loads(run(
            ["gh", "api", f"repos/{_repo()}/releases/tags/queue"], capture=True))["assets"]}
    except Exception:
        queued = set()
    have = {n.split("_", 2)[2] for n in queued | posted | {p.get("name", "") for p in posts}
            if n.count("_") >= 2 and n.split("_")[1] == "r"}
    cands = [(v, p) for v, p in cands if p["name"].split("_", 2)[2] not in have]
    for views, p in cands[: max(0, per_day - made_today)]:
        name = p["name"]
        parts = name.split("_", 2)                          # stamp, idx, rest
        new = f"{time.strftime('%Y%m%d%H%M%S', time.gmtime())}_r_{parts[2]}"
        folder = WORK / "recycle"
        folder.mkdir(parents=True, exist_ok=True)
        try:
            for ext in (".mp4", ".json"):
                run(["gh", "release", "download", "posted", "-p", name[:-4] + ext, "-D", folder,
                     "--clobber"])
                (folder / (name[:-4] + ext)).rename(folder / (new[:-4] + ext))
            meta = json.loads((folder / (new[:-4] + ".json")).read_text())
            meta.update(made_at=int(time.time()), recycled_from=name, recycled_views=views)
            (folder / (new[:-4] + ".json")).write_text(json.dumps(meta, indent=2))
            run(["gh", "release", "upload", "queue", folder / new, folder / (new[:-4] + ".json"),
                 "--clobber"])
        except Exception as e:
            log_error("recycle", f"{name}: {e}")
            continue
        state[new] = {"from": name, "views": views, "day": today,
                      "exclude": [p.get("profile")] if p.get("profile") else
                      _profiles_that_posted(cfg, p)}
        print(f"[recycle] {name} ({views} views) -> {new}, skip {state[new]['exclude']}")
    # forget entries older than 10 days
    cutoff = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 10 * 86400))
    state = {k: v for k, v in state.items() if not isinstance(v, dict) or v.get("day", "") >= cutoff}
    (ROOT / "state" / "recycled.json").write_text(json.dumps(state, indent=1))


def _repo():
    import os
    return os.environ.get("GITHUB_REPOSITORY", "tralesmile/geTeAKlips")


def _profiles_that_posted(cfg, post):
    """Old posts without a 'profile' field: skip every account whose slot matches."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from .post import profiles
    tz = ZoneInfo(cfg["posting"].get("timezone", "UTC"))
    at = datetime.fromtimestamp(post.get("posted_at", 0), tz)
    mins = at.hour * 60 + at.minute
    best, dist = [], 9999
    for name, acct in profiles(cfg).items():
        if post.get("streamer") in acct.get("streamers", []) and \
                set(post.get("platforms") or []) & set(acct.get("platforms") or []):
            for t in acct.get("times") or []:
                d = abs(int(t[:2]) * 60 + int(t[3:5]) - mins)
                d = min(d, 1440 - d)
                if d < dist:
                    best, dist = [name], d
    return best


if __name__ == "__main__":
    main()
