"""Create page: which real accounts exist, what may go where, and an honest platform check per clip.

Nobody can promise that a platform won't limit a video. The check only says what the platforms' own rules say
(Instagram original-content guidelines, YouTube Shorts reach update of Oct 2026, TikTok For You eligibility) and
the owner's rules (CLAUDE.md). It never suggests tricks that hide where a video comes from.
"""
import json
import time

from .common import ROOT

LEVELS = ["good", "ok", "risky", "blocked"]
FOOTAGE = {"streamer", "reality", "pinkove_zvezde", "film_series", "owned_cartoon", "old_cartoon", "sports", "music",
           "creator", "news", "meme", "other"}


def _json(name, default):
    try:
        return json.loads((ROOT / "state" / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def targets(cfg):
    """Every connected account once: {id, name, user, platform, slot, slots, paused, lang, about, hours, times, today}."""
    c = (cfg.get("create") or {}).get("accounts") or {}
    profs = cfg["posting"].get("profiles") or {}
    out = {}

    def add(user, platform, slot, paused, times):
        key = f"{user}/{platform}"
        t = out.setdefault(key, {"id": key, "user": user, "platform": platform, "slot": slot, "slots": [], "paused": True,
                                 "times": [], "hours": {}})
        if not paused and t["paused"]:              # an active slot represents the account
            t["slot"], t["paused"] = slot, False
        t["slots"].append(slot)
        if not paused:
            t["times"] += times

    for name, p in profs.items():
        user = p.get("upload_user", name)
        for plat in p.get("platforms") or cfg["posting"].get("platforms") or []:
            add(user, plat, name, bool(p.get("paused")), list(p.get("times") or []))
        m = p.get("mirror") or {}
        for plat in m.get("platforms") or []:
            if m.get("profile"):
                add(m["profile"], plat, m.get("name") or m["profile"], bool(m.get("paused") or p.get("paused")), [])
    best = _json("suggested_times.json", {}).get("accounts") or {}
    posts = _json("posts.json", [])
    day = time.time() - 86400
    for key, t in out.items():
        info = c.get(key) or {}
        t.update(name=info.get("name") or key, lang=info.get("lang", "sr"), about=info.get("about", ""), topics=info.get("topics") or [],
                 times=sorted(set(t["times"])))
        for s in t["slots"]:
            t["hours"].update((best.get(s) or {}).get("avg_by_hour") or {})
        t["today"] = sum(1 for p in posts if p.get("posted_at", 0) > day and t["platform"] in (p.get("platforms") or [])
                         and (p.get("profile") in t["slots"] or p.get("user") == t["user"]))
    return out


def check(clip, target, cfg):
    """{"level", "reasons": [{"level", "text", "fix"}]} for one finished clip on one account."""
    c = cfg.get("create") or {}
    plat, cat = target["platform"], clip.get("category") or "other"
    footage = clip.get("path") == "footage"
    own_layer = bool(clip.get("voice")) or not footage or bool(clip.get("own"))
    r = []

    def say(level, text, fix=None):
        r.append({"level": level, "text": text, **({"fix": fix} if fix else {})})

    only = (c.get("only") or {}).get(cat)
    if only is not None and footage and not clip.get("own") and target["id"] not in only:
        why = {"film_series": "Film and series footage waits for your new film-recap account",
               "owned_cartoon": "Someone still owns this cartoon, so it doesn't go on any account",
               "reality": "Your rule: reality footage only on yugoslovenko and Reality YouTube",
               "pinkove_zvezde": "Your rule: Pinkove Zvezde only on its own accounts",
               "old_cartoon": "Old cartoons only go on Biciklom YouTube and yugoslovenko"}[cat]
        say("blocked", why)
    if clip.get("gambling"):
        say("blocked", "Mostly casino or betting. You said no casino clips, and platforms don't recommend them")
    if clip.get("same_as_link"):
        say("blocked", "This is the video you pasted. Reposting it is what gets accounts limited")
    if footage and not own_layer:
        if plat == "instagram":
            say("risky", "Someone else's footage with only text and cuts. Instagram may stop showing it to new people", "voice")
        elif plat == "youtube":
            say("risky", "YouTube lowers reach for channels that mostly repost clips. Add commentary or a story", "voice")
        else:
            say("ok", "A fresh cut with subtitles is fine, but our own commentary makes it safer", "voice")
    elif footage and not clip.get("own"):
        say("good", "Our own commentary is on it, which counts as adding something new")
    elif clip.get("own"):
        say("good", "Your own footage")
    else:
        say("good", "Made from scratch by us")
    if clip.get("ai"):
        say("good", "AI label is switched on when posting (TikTok and YouTube ask for it)")
    if clip.get("lang") and target["lang"] != clip["lang"]:
        say("risky", f"The video is in {'Serbian' if clip['lang'] == 'sr' else 'English'}, but this account's viewers "
                     f"watch {'Serbian' if target['lang'] == 'sr' else 'English'}")
    if target.get("topics") and cat not in target["topics"]:
        say("risky", f"This account is about something else: {target['about']}")
    secs = float(clip.get("seconds") or 0)
    if secs > 180:
        say("blocked", "Longer than 3 minutes: it would not be a Short or a Reel for new people")
    elif secs > 60:
        say("ok", "Longer than a minute: fewer people watch to the end")
    if clip.get("small"):
        say("ok", "The source picture is small, so the video looks a bit soft")
    if target["today"] >= (4 if plat == "tiktok" else 6):
        say("ok", f"This account already posted {target['today']} times in the last 24 hours. Schedule it for tomorrow")
    if target["paused"]:
        say("ok", "This account is paused right now. A single video still works if you choose it")
    level = max((x["level"] for x in r), key=LEVELS.index)
    return {"level": level, "reasons": sorted(r, key=lambda x: -LEVELS.index(x["level"]))[:4]}


def results(limit=40):
    """Our own posts made on the Create page with views, newest first (for prompts and the page)."""
    out = []
    for p in _json("stats.json", {}).get("posts", []):
        if not p.get("create"):
            continue
        v = sum((x or {}).get("views") or 0 for x in (p.get("per_platform") or {}).values())
        out.append(dict(p["create"], hook=p.get("hook"), account=p.get("profile"), views=v, posted_at=p.get("posted_at", 0)))
    return sorted(out, key=lambda x: -x["posted_at"])[:limit]
