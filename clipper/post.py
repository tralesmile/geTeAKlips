"""Post the oldest queued clip to TikTok, Instagram and YouTube via Upload-Post.

Run by .github/workflows/post.yml a few times a day.
"""
import json
import os
import random
import re
import sys
import time
import uuid

import requests

from .common import (log_error, switch, ROOT, WORK, QUEUE_TAG, clip_streamer, load_config,
                     queue_assets, run)

POSTING_STATE = ROOT / "state" / "posting.json"
POSTS_LOG = ROOT / "state" / "posts.json"


def clip_age_hours(name):
    """Clip names start with the UTC time they were made: YYYYmmddHHMMSS."""
    from datetime import datetime, timezone
    try:
        made = datetime.strptime(name[:14], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return 0
    return (datetime.now(timezone.utc) - made).total_seconds() / 3600


def drop_already_posted(assets):
    """Clips already in posts.json whose queue delete failed (e.g. GitHub 500):
    remove them instead of posting them again."""
    try:
        posted = {p.get("name") for p in json.loads(POSTS_LOG.read_text())}
    except (OSError, ValueError):
        return assets
    gone = {a["name"] for a in assets if a["name"].endswith(".mp4") and a["name"] in posted}
    gone |= {n[:-4] + ext for n in gone for ext in (".json", ".jpg", ".ig")}
    for a in assets:
        if a["name"] in gone:
            print(f"removing already-posted leftover {a['name']}")
            run(["gh", "release", "delete-asset", QUEUE_TAG, a["name"], "-y"], check=False)
    return [a for a in assets if a["name"] not in gone]


def drop_stale(assets, cfg):
    """Delete queued clips older than max_clip_age_hours (fresh moments win)."""
    limit = cfg.get("max_clip_age_hours", 36)
    kept = []
    for a in assets:
        st = clip_streamer(a["name"])
        lim = (cfg.get("pink") or {}).get("max_age_hours", 168) if st == "pink" else limit   # your uploads keep a week
        if st == "crtaci":      # 31 Dec: cartoon dubs never go out of date (3 were dropped at 36 h)
            lim = (cfg.get("cartoon_dubs") or {}).get("max_age_hours", 720)
        if a["name"].endswith((".mp4", ".json", ".jpg", ".ig")) and clip_age_hours(a["name"]) > lim:
            run(["gh", "release", "delete-asset", QUEUE_TAG, a["name"], "-y"], check=False)
            print(f"dropped stale clip file {a['name']}")
        else:
            kept.append(a)
    return kept


def log_post(name, meta, resp, platforms, profile=None, user=None, extra_links=None, extra=None):
    """Remember each post (for the daily stats job)."""
    try:
        request_id = resp.json().get("request_id")
    except ValueError:
        request_id = None
    try:
        log = json.loads(POSTS_LOG.read_text())
    except (OSError, ValueError):
        log = []
    log.append({"name": name, "request_id": request_id, "posted_at": int(time.time()),
                "streamer": meta.get("streamer"), "hook": meta.get("hook"),
                "title": meta.get("title"), "layout": meta.get("layout"),
                "source": meta.get("source"), "platforms": platforms,
                "hook_style": meta.get("hook_style"), "recycled_from": meta.get("recycled_from"),
                "made_at": meta.get("made_at"),        # for the clip journey in Clip Studio
                "duration": meta.get("duration"),      # clip length in seconds (for the length report)
                "check": {k: (meta.get("caption_check") or {}).get(k) for k in ("ai", "fixed", "dropped")}
                if meta.get("caption_check") else None,
                "profile": profile, "user": user, "direct": dict(DIRECT_IDS) or None,
                "links": dict(post_links(resp.text), **{
                    {"instagram": "Instagram", "youtube": "YouTube"}.get(k, k): v
                    for k, v in (extra_links or {}).items() if v})})
    log[-1].update(extra or {})
    log[-1]["edit_style"] = bool(meta.get("style"))     # new edits (24 Dec) on/off, to judge them later
    POSTS_LOG.write_text(json.dumps(log[-400:], indent=1))


def text_fix(name):
    """Corrected title/caption for a queued clip (state/text_fixes.json), else {}."""
    try:
        return json.loads((ROOT / "state" / "text_fixes.json").read_text())["clips"].get(name, {})
    except (OSError, ValueError, KeyError):
        return {}


def is_gta_clip(meta):
    """True when the clip itself is GTA: the AI's "game" field (new clips), else its own texts."""
    if meta.get("game") is not None:
        return "gta" in str(meta["game"]).lower()
    return "gta" in " ".join(str(meta.get(k) or "") for k in ("title", "caption", "hook")).lower()


def build_fields(meta, cfg, platforms=None, profile=None):
    streamer = next((x for x in cfg["streamers"] if x["name"] == meta.get("streamer")), {})
    # the general #gta6 tags only go on clips that really show GTA (misleading tags get accounts flagged)
    tags = " ".join(t for t in (streamer.get("hashtags", ""), cfg.get("hashtags", "") if is_gta_clip(meta) else "") if t)
    if meta.get("tags") is not None:   # e.g. Pinkove Zvezde clips: their own hashtags
        tags = meta["tags"]
    credit = meta.get("credit", "")
    paid = bool(streamer.get("paid_partnership"))
    disclosure = "Paid partnership. " if paid else ""
    caption = f"{disclosure}{meta['caption']}{f' 🎥 {credit}' if credit else ''}\n{tags}".strip()
    title = meta["title"] or meta["hook"] or f"{credit} stream moment".strip()
    posting = cfg["posting"]
    fields = [("user", profile or streamer.get("profile") or posting.get("upload_post_user", "default")),
              # generic title = the X (Twitter) post text, max 280 characters
              ("title", f"{meta['caption'] or title} {tags}"[:280]),
              ("tiktok_title", caption[:2200]),
              ("instagram_title", caption[:2200]),
              ("youtube_title", (title[:90] + " #shorts")[:100]),
              ("youtube_description", f"{meta['caption']}\n\n" + (f"Credit: {credit}\n" if credit else "") + tags),
              ("privacyStatus", "public"),
              ("categoryId", str(meta.get("category") or "20"))]  # 20 = Gaming, 24 = Entertainment
    cover = int(meta.get("cover_ms") or 500)          # peak frame as the cover
    fields += [("cover_timestamp", str(cover)), ("thumb_offset", str(cover))]
    comment = meta.get("comment") or f"Best {credit or 'GTA 6'} moment so far? 👀"
    fields.append(("first_comment", comment))
    if paid:  # platform "paid partnership" labels (campaign requires disclosure)
        fields += [("brand_content_toggle", "true"), ("hasPaidProductPlacement", "true")]
    if meta.get("media_type"):
        fields.append(("media_type", meta["media_type"]))
    if meta.get("ai_generated"):      # e.g. cartoon dubs: AI voices -> platform AI label (owner, 26 Dec)
        fields += [("is_ai_generated", "true"), ("facebook_is_ai_generated", "true")]
    fields += [("platform[]", p) for p in (platforms or posting.get("platforms", []))]
    return fields


PLATFORM_NAMES = [("tiktok.com", "TikTok"), ("instagram.com", "Instagram"),
                  ("youtube.com", "YouTube"), ("youtu.be", "YouTube"),
                  ("x.com", "X"), ("twitter.com", "X")]


def post_links(response_text):
    """Real post links (one per platform) from Upload-Post's response."""
    found = {}
    for url in re.findall(r"https://[^\s\"'\\,]+", response_text):
        if "upload-post.com" in url:
            continue
        for domain, label in PLATFORM_NAMES:
            if domain in url and label not in found:
                found[label] = url
    return found


def notify(meta, response_text, cfg=None):
    """Phone alert (ntfy app): one link per line + a button that opens the
    streamer's campaign page, ready to paste."""
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return
    streamer = next((x for x in (cfg or {}).get("streamers", [])
                     if x["name"] == meta.get("streamer")), {})
    who = meta.get("credit") or meta.get("streamer")
    links = post_links(response_text)
    lines = [f"Submit to the {who} campaign within 30 min.",
             "Long-press a link to copy it, then tap Submit on Whop:", ""]
    lines += [f"{label}: {url}" for label, url in links.items()] or [
        "Links not ready yet: copy them from your profiles."]
    actions = []
    camps = streamer.get("campaigns") or (
        [{"label": who, "url": streamer["campaign"]}] if streamer.get("campaign") else [])
    for c in camps[:3]:
        actions.append({"action": "view", "label": f"Submit: {c['label']}", "url": c["url"],
                        "clear": False})
    if any(c.get("note") for c in camps):
        lines += [""] + [f"• {c['label']}: {c['note']}" for c in camps if c.get("note")]
    for label, url in list(links.items())[:max(0, 3 - len(actions))]:
        actions.append({"action": "view", "label": f"Open {label}", "url": url})
    msg = {"topic": topic, "title": f"New {who} clip: {meta.get('title', '')[:50]}",
           "message": "\n".join(lines), "priority": 4, "tags": ["movie_camera"]}
    if actions:
        msg["actions"] = actions[:3]
    if camps:
        msg["click"] = camps[0]["url"]
    try:
        requests.post("https://ntfy.sh/", json=msg, timeout=20).raise_for_status()
    except requests.RequestException as e:
        print(f"notification failed: {e}")


def newest_first(name):
    stamp, index = name.split("_")[:2]
    # newest batch first, best clip of the batch first; re-posted winners ("r") count as best
    return (-int(stamp), int(index) if index.isdigit() else -1)


def load_turns():
    try:
        data = json.loads(POSTING_STATE.read_text())
    except (OSError, ValueError):
        data = {}
    return data.get("profiles", {})


def save_turns(turns):
    POSTING_STATE.parent.mkdir(parents=True, exist_ok=True)
    POSTING_STATE.write_text(json.dumps({"profiles": turns}, indent=1))


def _layouts():
    """layout of each waiting clip (from state/queue.json, written by the last run)."""
    try:
        q = json.loads((ROOT / "state" / "queue.json").read_text())
        return {c["name"]: c.get("layout") for c in q.get("clips", [])}
    except Exception:
        return {}


def pick_clip(clips, names, last=None, priority=(), favor=()):
    """Take turns between this account's streamers; post each one's newest clip.
    Streamers in `priority` (e.g. Pinkove Zvezde) always go first when they have one.
    Streamers in `favor` (the account's winners) get about 3 of every 4 posts (owner, 25 Dec)."""
    fav = [n for n in names if n in favor and any(clip_streamer(c) == n for c in clips)]
    if fav and (last not in fav or random.random() < 0.75):
        names = fav
    elif fav:   # the 1 in 4 for the others: a random one of them, so each still gets a turn
        names = [n for n in names if n not in favor and any(clip_streamer(c) == n for c in clips)] or names
        last = random.choice(names)
    for who in priority:
        mine = [c for c in clips if clip_streamer(c) == who]
        if mine:
            return sorted(mine, key=lambda c: c)[0]     # oldest first: in episode order
    start = names.index(last) + 1 if last in names else 0
    for k in range(len(names)):
        who = names[(start + k) % len(names)]
        mine = [c for c in clips if clip_streamer(c) == who]
        if mine:
            # just-chatting (irl) clips get ~180 views vs ~500 for split/gameplay: post them last
            lay = _layouts()
            return sorted(sorted(mine, key=newest_first), key=lambda c: lay.get(c) == "irl")[0]
    return None


def wait_for_links(resp, platforms=3, max_wait=600):
    """Background uploads: poll Upload-Post until post URLs appear (max 10 min)."""
    text = resp.text
    try:
        request_id = resp.json().get("request_id")
    except ValueError:
        request_id = None
    if not request_id:
        return text
    headers = {"Authorization": f"Apikey {os.environ['UPLOAD_POST_API_KEY']}"}
    deadline = time.time() + max_wait
    while time.time() < deadline:
        time.sleep(30)
        try:
            r = requests.get("https://api.upload-post.com/api/uploadposts/status",
                             params={"request_id": request_id}, headers=headers, timeout=30)
        except requests.RequestException:
            continue
        print("status:", r.text[:800])
        links = re.findall(r"https://[^\s\"']*(?:instagram\.com|youtube\.com|youtu\.be|tiktok\.com|x\.com|twitter\.com)[^\s\"']*", r.text)
        try:
            job = r.json()
        except ValueError:
            job = {}
        # the job's own status, not a platform's: one platform "completed"
        # while Instagram is still processing must not stop the wait
        job_done = job.get("status") in ("completed", "failed", "partial", "error", "done")
        if len(set(links)) >= platforms or job_done:
            return r.text
    return text


def platform_failures(text):
    """Per-platform failures in an Upload-Post job result:
    [(platform, error_code, message, restricted_until_epoch or None)]"""
    try:
        job = json.loads(text)
    except ValueError:
        return []
    results = job.get("results")
    items = results.items() if isinstance(results, dict) else \
        [(r.get("platform"), r) for r in results or [] if isinstance(r, dict)]
    out = []
    for plat, r in items:
        if isinstance(r, dict) and r.get("success") is False:
            until = None
            if r.get("restricted_until"):
                try:
                    from datetime import datetime
                    until = datetime.fromisoformat(r["restricted_until"]).timestamp()
                except ValueError:
                    until = time.time() + 86400
            out.append((plat or r.get("platform"), r.get("error_code") or "", r.get("error") or "", until))
    return out


def alert(title, message):
    log_error("post", f"{title}: {message}")
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if topic:
        try:
            requests.post("https://ntfy.sh/", json={"topic": topic, "title": title,
                          "message": message, "priority": 5, "tags": ["warning"]}, timeout=20)
        except requests.RequestException:
            pass


def profiles(cfg):
    """Posting accounts: {profile: {"platforms": [...], "times": [...], "streamers": [...]}}"""
    posting = cfg["posting"]
    out = {}
    for name, p in (posting.get("profiles") or {}).items():
        if p.get("paused"):            # paused in Clip Studio
            continue
        out[name] = {"platforms": p.get("platforms", posting.get("platforms", [])),
                     "times": p.get("times", posting.get("times", [])),
                     "streamers": list(p.get("streamers", [])),   # e.g. pink
                     "mirror": p.get("mirror"), "kind": p.get("kind", "clips"),
                     "upload_user": p.get("upload_user", name),
                     # extra slots that post only to extra_platforms (no mirror)
                     "extra_times": p.get("extra_times", []),
                     "extra_platforms": p.get("extra_platforms", []),
                     # e.g. {"15:07": [tiktok, youtube]}: this slot also goes to more platforms
                     "time_platforms": p.get("time_platforms", {}),
                     "priority": p.get("priority", []),
                     "language": p.get("language", "sr"), "handle": p.get("handle", ""),
                     "series": p.get("series"),
                     "approval": p.get("approval", "auto"),
                     "favor": p.get("favor", []),            # @marlog2 winners (25 Dec; was never passed on)
                     "commentary": p.get("commentary", False),   # Instagram commentator version (27 Dec)
                     "hashtags": p.get("hashtags")}   # replaces the clip's own hashtags on this account
    if not out:  # old single-account config
        out[posting.get("upload_post_user", "default")] = {
            "platforms": posting.get("platforms", []), "times": posting.get("times", []),
            "streamers": []}
    first = next(k for k, v in out.items() if v["kind"] == "clips" and not v["streamers"])
    for st in (s for s in cfg["streamers"] if not s.get("paused")):
        out.get(st.get("profile", first), out[first])["streamers"].append(st["name"])
    return out


def in_window(times, cfg, now=None):
    """True if now is within window_minutes after one of these times."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    if not times:
        return True
    tz = ZoneInfo(cfg["posting"].get("timezone", "UTC"))
    now = now or datetime.now(tz)
    window = timedelta(minutes=cfg["posting"].get("window_minutes", 45))
    for t in times:
        hh, mm = (int(x) for x in t.split(":"))
        for day in (-1, 0):
            slot = (now + timedelta(days=day)).replace(hour=hh, minute=mm, second=0, microsecond=0)
            if slot <= now <= slot + window:
                return True
    return False


MIN_GAP_MINUTES = 75  # the backup trigger fires right after GitHub's: never post twice


def mirror(name, meta, cfg, spec, source=None):
    """Also post the clip to another profile's accounts (e.g. one shared Instagram
    and X). Not for campaigns, so no alert; a failure here never blocks anything."""
    if not spec or not spec.get("profile") or spec.get("paused"):
        return
    logname = name
    if spec.get("commentary"):     # Instagram copy = the commentator version, never the same file (27 Dec)
        ig = name[:-4] + ".ig"
        run(["gh", "release", "download", QUEUE_TAG, "-p", ig, "-D", WORK, "--clobber"], check=False)
        if not (WORK / ig).exists():
            print(f"mirror {spec.get('name') or spec['profile']}: no commentator version of {name} yet, skipped")
            return
        (WORK / ig).replace(WORK / ("ig_" + name))
        name = "ig_" + name
    plats = list(spec.get("platforms", []))
    for attempt in (plats, [p for p in plats if p != "x"]):
        if not attempt:
            return
        try:
            with open(WORK / name, "rb") as video:
                r = requests.post(
                    "https://api.upload-post.com/api/upload",
                    headers={"Authorization": f"Apikey {os.environ['UPLOAD_POST_API_KEY']}",
                             "Idempotency-Key": str(uuid.uuid5(
                                 uuid.NAMESPACE_URL, "mirror" + name + ",".join(attempt)))},
                    data=build_fields(meta, cfg, attempt, spec["profile"]),
                    files={"video": (name, video, "video/mp4")}, timeout=600)
        except requests.RequestException as e:
            print(f"mirror to {spec['profile']} failed: {e}")
            return
        print(f"mirror to {spec['profile']} {attempt}:", r.status_code, r.text[:300])
        if r.status_code < 300 or "x" not in attempt:
            if r.status_code >= 300 or all_failed(r):
                log_error(f"mirror/{spec['profile']}", f"copy of {name} to {attempt} failed: {r.text[:200]}")
            elif spec.get("name"):       # named copy (e.g. plavimikimaus): track its views as its own account
                log_post(logname, meta, r, attempt, spec["name"], spec["profile"], extra={"mirror_of": source})
            return


def all_failed(resp):
    """A 200 can still mean every platform failed (e.g. an account banned from posting)."""
    try:
        body = resp.json()
    except ValueError:
        return False
    results = body.get("results") or {}
    if body.get("status") == "failed":
        return True
    # results is a dict per platform on a fresh upload, but a list when
    # Upload-Post replays an earlier job (same Idempotency-Key)
    items = list(results.values()) if isinstance(results, dict) else \
        results if isinstance(results, list) else []
    return bool(items) and all(isinstance(r, dict) and r.get("success") is False
                               for r in items)


POSTED_TAG = "posted"


def throwback(profile, acct, cfg):
    """Backup step 3 (owner, 26 Dec): no new clip for this slot -> re-post one of OUR best clips of the same
    streamers that this account posted 21+ days ago (winners are kept in the "posted" release for 120 days),
    with a fresh AI title. Each clip only once per account. Returns the new queue file name or None."""
    try:
        posts = read_state("posts.json", [])
        stats = {p["name"]: p for p in read_state("stats.json", {"posts": []}).get("posts", [])}
        done = read_state("throwbacks.json", {})
        kept = {a["name"] for a in json.loads(run(["gh", "api", f"repos/{os.environ.get('GITHUB_REPOSITORY')}"
                                                   f"/releases/tags/{POSTED_TAG}"], capture=True)).get("assets", [])}
        now, best = time.time(), None
        for p in posts:
            n = p.get("name", "")
            if (p.get("profile") != profile or clip_streamer(n) not in acct["streamers"] or now - p.get("posted_at", now)
                    < 21 * 86400 or n in done.get(profile, []) or n not in kept or n[:-4] + ".json" not in kept):
                continue
            views = sum((v or {}).get("views") or 0 for v in (stats.get(n, {}).get("per_platform") or {}).values())
            if best is None or views > best[0]:
                best = (views, n)
        if not best:
            print(f"[{profile}] backup step 3: no old winner to re-post yet")
            return None
        views, n = best
        folder = WORK / "throwback"
        folder.mkdir(parents=True, exist_ok=True)
        for f in (n, n[:-4] + ".json"):
            run(["gh", "release", "download", POSTED_TAG, "-p", f, "-D", folder, "--clobber"])
        meta = json.loads((folder / (n[:-4] + ".json")).read_text(encoding="utf-8"))
        st = {s["name"]: s for s in cfg["streamers"]}.get(clip_streamer(n))
        lang = "sr" if not st or st.get("language") == "sr" else "en"
        try:
            from . import captions
            from .llm import complete
            ask = (f"Napiši NOV kratak naslov (max 60 znakova) za ponovno objavljen klip. Stari naslov: "
                   f"\"{meta.get('title') or meta.get('hook')}\". Isti događaj, druge reči, iskreno (bez izmišljanja). "
                   f"Odgovori samo naslovom." if lang == "sr" else
                   f"Write a NEW short title (max 60 chars) for a re-posted clip. Old title: "
                   f"\"{meta.get('title') or meta.get('hook')}\". Same moment, different words, honest. Reply with the title only.")
            title = complete(cfg, ask, max_tokens=200).strip().strip('"„“')[:80]
            title = captions.proofread_json({"title": title}, cfg, lang, context="naslov klipa").get("title", title)
            if title:
                meta["title"] = title
        except Exception as e:
            print(f"[{profile}] throwback title: {e}")
        parts = n.split("_")
        new = f"{time.strftime('%Y%m%d%H%M%S', time.gmtime())}_tb_{'_'.join(parts[2:])}"
        meta["throwback_of"] = n
        (folder / new).write_bytes((folder / n).read_bytes())
        (folder / (new[:-4] + ".json")).write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        run(["gh", "release", "upload", QUEUE_TAG, folder / new, folder / (new[:-4] + ".json"), "--clobber"])
        done.setdefault(profile, []).append(n)
        (ROOT / "state" / "throwbacks.json").write_text(json.dumps(done, indent=1))
        log_error(f"backup/{profile}", f"backup step 3: no new clip, re-posted our best old clip ({views} views) "
                                       f"with a new title: {meta.get('title')}")
        return new
    except Exception as e:
        print(f"[{profile}] throwback failed: {e}", file=sys.stderr)
        return None


def keep_for_compilation(name, meta_name, meta, cfg):
    """Keep a copy of posted clips that feed a daily YouTube Top 3 (clipper/compile.py)."""
    wanted = {s for c in cfg.get("youtube_compilations", []) for s in c["streamers"]}
    if meta.get("streamer") not in wanted and not switch("recycle"):
        return
    if run(["gh", "release", "view", POSTED_TAG], check=False):
        run(["gh", "release", "create", POSTED_TAG, "--title", "Posted clips (for YouTube Top 3)",
             "--notes", "Kept ~3 days for the daily YouTube compilation.", "--prerelease"],
            check=False)
    run(["gh", "release", "upload", POSTED_TAG, WORK / name, WORK / meta_name, "--clobber"],
        check=False)


def read_state(fname, default):
    try:
        return json.loads((ROOT / "state" / fname).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


_plan = []


def test_plan(profile, acct, clip, what, meta=None):
    """Test run (Clip Studio → Settings → Test): record what would happen, post nothing."""
    _plan.append({"profile": profile, "clip": clip, "what": what,
                  "hook": (meta or {}).get("hook"), "caption": (meta or {}).get("caption"),
                  "platforms": acct.get("platforms")})
    print(f"[{profile}] TEST: {what} {clip or ''}")


class FakeResp:
    """Looks like an Upload-Post response, for posts made only through direct APIs."""
    status_code = 200

    def __init__(self, data):
        self._d = data
        self.text = json.dumps(data)

    def json(self):
        return self._d


DIRECT_IDS = {}          # {platform: {"acc", "id"}} of the post being made, for stats


def post_direct(profile, acct, cfg, name, meta, platforms):
    """Post to accounts connected in Clip Studio. Returns ({Platform: link}, platforms)."""
    from . import direct
    links = {}
    DIRECT_IDS.clear()
    fields = None
    for plat in platforms:
        acc = direct.target(cfg, profile, plat)
        if not acc or plat not in ("instagram", "youtube"):
            continue
        if fields is None:
            fields = dict(build_fields(meta, cfg, [plat], acct.get("upload_user", profile)))
        try:
            if plat == "instagram":
                r = direct.post_instagram(acc, WORK / name, fields.get("instagram_title", ""),
                                          fields.get("first_comment", ""), meta.get("cover_ms"))
            else:
                r = direct.post_youtube(acc, WORK / name, fields.get("youtube_title", ""),
                                        fields.get("instagram_title", ""))
                if r.get("private"):
                    log_error(f"direct/{profile}", "YouTube kept the upload private: the Google API "
                              "project needs YouTube's audit before uploads can be public")
            links[plat] = r.get("link") or ""
            DIRECT_IDS[plat] = {"acc": acc, "id": r.get("id")}
            print(f"[{profile}] {plat} direct: {r}")
        except Exception as e:
            print(f"[{profile}] {plat} direct failed, using Upload-Post: {e}", file=sys.stderr)
            log_error(f"direct/{profile}", f"{plat}: {e}")
    return links, list(platforms)


def post_one(profile, acct, cfg, assets, turns):
    """Post this account's next clip. Returns True if something was posted."""
    dry = os.environ.get("DRY_RUN") == "1"
    if acct.get("kind") in ("quiz", "wyr", "story", "toon", "chat"):   # original formats: make a fresh video
        if dry:
            test_plan(profile, acct, None, f"would make and post a new {acct['kind']} video")
            return False
        from . import formats
        if formats.make_and_post(profile, acct, cfg):
            turns[profile] = {"last": acct["kind"], "at": int(time.time())}
            save_turns(turns)
        return False
    if acct.get("kind") in ("memes", "betting"):  # image accounts: make a fresh post
        if not switch("memes" if acct["kind"] == "memes" else "tips"):
            print(f"[{profile}] {acct['kind']} switched off in Clip Studio")
            return False
        if dry:
            test_plan(profile, acct, None, f"would make and post a new {acct['kind']} image")
            return False
        if acct["kind"] == "memes":
            from . import memes as maker
        else:
            from . import betting as maker
        ok = maker.make_and_post(profile, acct, cfg)
        if ok:
            turns[profile] = {"last": "meme", "at": int(time.time())}
            save_turns(turns)
        else:   # the slot posted nothing: the owner must see it (23 Dec 2026)
            log_error(f"post/{profile}", f"{acct['kind']} slot posted nothing (see the run log)")
        return False  # nothing taken from the clip queue
    names = {a["name"] for a in assets}
    clips = [a["name"] for a in assets if a["name"].endswith(".mp4")]
    recycled = read_state("recycled.json", {})
    clips = [c for c in clips if profile not in (recycled.get(c) or {}).get("exclude", [])]
    if acct.get("approval") == "manual":     # only clips you approved in Clip Studio
        ok = set((cfg.get("studio") or {}).get("approved") or [])
        clips = [c for c in clips if c in ok]
    if acct.get("commentary"):       # Instagram: only clips with their commentator version (".ig", commentary.py)
        clips = [c for c in clips if c[:-4] + ".ig" in names]
    name = pick_clip(clips, acct["streamers"], turns.get(profile, {}).get("last"),
                     acct.get("priority", []), acct.get("favor", []))
    wanted = os.environ.get("POST_CLIP", "").strip()   # "Post now" from Clip Studio
    if wanted and wanted in clips:
        name = wanted
    if not name and not dry and acct.get("approval") != "manual" and switch("backup_repost"):
        name = throwback(profile, acct, cfg)     # backup step 3: our own best old clip, fresh title
        if name:
            assets = json.loads(run(["gh", "api", f"repos/{os.environ.get('GITHUB_REPOSITORY')}/releases/tags/"
                                                  f"{QUEUE_TAG}"], capture=True)).get("assets", [])
            names = {a["name"] for a in assets}
    if not name:
        print(f"[{profile}] no clips waiting for {', '.join(acct['streamers'])}")
        if dry:
            test_plan(profile, acct, None, "no clip waiting" +
                      (" (needs your approval)" if acct.get("approval") == "manual" else ""))
        elif acct.get("approval") != "manual":
            log_error(f"post/{profile}", "no clip waiting for this account's slot")
            from .common import alert
            alert(f"missed/{profile}", f"Missed post: {profile}", "No clip was waiting for this slot, so nothing went out. "
                  "Clip Studio → Queue shows what's left.", link="https://tralesmile.github.io/geTeAKlips/app.html#queue")
        return False
    meta_name = name[:-4] + ".json"
    WORK.mkdir(exist_ok=True)
    run(["gh", "release", "download", QUEUE_TAG, "-p", name, "-D", WORK, "--clobber"])
    if acct.get("commentary") and name[:-4] + ".ig" in names:      # post the commentator version instead
        run(["gh", "release", "download", QUEUE_TAG, "-p", name[:-4] + ".ig", "-D", WORK, "--clobber"])
        (WORK / (name[:-4] + ".ig")).replace(WORK / name)
    meta = {"caption": "", "title": "", "hook": "", "credit": ""}
    if meta_name in names:
        run(["gh", "release", "download", QUEUE_TAG, "-p", meta_name, "-D", WORK, "--clobber"])
        meta.update(json.loads((WORK / meta_name).read_text()))
    meta.update(text_fix(name))
    if acct.get("hashtags"):
        meta["tags"] = acct["hashtags"]
        # the AI sometimes writes another page's hashtags (#yugoslovenko) into the caption itself
        meta["caption"] = re.sub(r"\s*#\w+", "", meta.get("caption") or "").strip()

    blocked = turns.get(profile, {}).get("blocked", {})
    platforms = [p for p in acct["platforms"] if blocked.get(p, 0) < time.time()]
    if dry:
        test_plan(profile, acct, name, f"would post to {', '.join(platforms) or 'nothing (blocked)'}",
                  meta)
        return False
    if not platforms:
        print(f"[{profile}] all platforms blocked for now; skipping")
        log_error(f"post/{profile}", "slot skipped: all platforms blocked for now")
        return False

    def upload(plats):
        with open(WORK / name, "rb") as video:
            r = requests.post(
                "https://api.upload-post.com/api/upload",
                headers={"Authorization": f"Apikey {os.environ['UPLOAD_POST_API_KEY']}",
                         "Idempotency-Key": str(uuid.uuid5(uuid.NAMESPACE_URL,
                                                           name + ",".join(plats)))},
                data=build_fields(meta, cfg, plats, acct.get("upload_user", profile)),
                files={"video": (name, video, "video/mp4")},
                timeout=600)
        print(f"[{profile}]", r.status_code, r.text[:2000])
        return r

    # accounts connected in Clip Studio → Accounts post directly; the rest via Upload-Post
    direct_links, all_platforms = post_direct(profile, acct, cfg, name, meta, platforms)
    platforms = [p for p in platforms if p not in direct_links]
    if not platforms:
        resp = FakeResp({"success": True, "results": {
            k: {"success": True, "url": v} for k, v in direct_links.items()}})
        log_post(name, meta, resp, all_platforms, profile, acct.get("upload_user", profile))
        mirror(name, meta, cfg, acct.get("mirror"), profile)
        keep_for_compilation(name, meta_name, meta, cfg)
        for n in (name, meta_name, name[:-4] + ".jpg", name[:-4] + ".ig"):
            if n in names:
                run(["gh", "release", "delete-asset", QUEUE_TAG, n, "-y"], check=False)
        print(f"[{profile}] posted {name} directly: {direct_links}")
        return True
    resp = upload(platforms)
    if resp.status_code >= 300 and "x" in platforms:
        platforms = [p for p in platforms if p != "x"]   # never let X block a post
        print("retrying without X")
        resp = upload(platforms)
    turns[profile] = {"last": clip_streamer(name), "at": int(time.time())}
    save_turns(turns)
    if resp.status_code >= 300 or all_failed(resp):
        print(f"[{profile}] upload failed; clip stays in the queue for the next slot")
        why = resp.text[:300]
        if "daily upload limit" in why:      # Upload-Post's shared YouTube quota (resets ~09:00 Skopje)
            why = "YouTube daily upload limit of Upload-Post was reached (their side); try again after 09:00"
        log_error(f"post/{profile}", f"upload failed, clip kept for the next slot: {why}")
        return False
    final = wait_for_links(resp, len(platforms))
    fails = platform_failures(final)
    for plat, code, msg, until in fails:
        print(f"[{profile}] {plat} failed: {code} {msg[:200]}")
        if until:  # account restricted by the platform: stop trying until it ends
            turns.setdefault(profile, {}).setdefault("blocked", {})[plat] = until
            save_turns(turns)
            alert(f"⚠️ {plat} blocked the '{profile}' account",
                  f"{msg[:300]}\nThe bot pauses {plat} for this account until "
                  f"{time.strftime('%d %b %H:%M', time.gmtime(until))} UTC.")
    if fails and len(fails) >= len(platforms):
        print(f"[{profile}] every platform failed; clip stays in the queue")
        return False
    st = next((x for x in cfg["streamers"] if x["name"] == meta.get("streamer")), {})
    if st.get("notify", True) and meta.get("notify", True):
        notify(meta, final, cfg)
    log_post(name, meta, resp, all_platforms, profile, acct.get("upload_user", profile),
             direct_links)
    mirror(name, meta, cfg, acct.get("mirror"), profile)
    keep_for_compilation(name, meta_name, meta, cfg)
    for n in (name, meta_name, name[:-4] + ".jpg", name[:-4] + ".ig"):
        if n in names:
            if run(["gh", "release", "delete-asset", QUEUE_TAG, n, "-y"], check=False):
                print(f"[{profile}] could not delete {n}; next run removes it")
    print(f"[{profile}] posted {name}")
    return True


def main():
    cfg = load_config()
    dry = os.environ.get("DRY_RUN") == "1"
    if not switch("posting") and not dry:
        print("posting is switched off in Clip Studio")
        write_queue_index()
        return
    # Posting times are judged by when the run STARTED: making one video can take 20 min, and
    # the last accounts of a busy slot (23:07 has four) must not miss their window (19 Dec)
    from datetime import datetime
    from zoneinfo import ZoneInfo
    began = datetime.now(ZoneInfo(cfg["posting"].get("timezone", "UTC")))
    force = os.environ.get("FORCE_POST") == "1" or dry
    only = os.environ.get("POST_PROFILE", "").strip()
    turns = load_turns()
    assets = drop_stale(drop_already_posted(queue_assets()), cfg)
    failed = False
    for profile, acct in profiles(cfg).items():
        if only and profile != only:
            continue
        if not force and not in_window(acct["times"], cfg, began):
            if acct.get("extra_times") and in_window(acct["extra_times"], cfg, began):
                acct = dict(acct, platforms=acct["extra_platforms"], mirror=None)
                print(f"[{profile}] extra slot: {', '.join(acct['platforms'])} only")
            else:
                print(f"[{profile}] not this account's posting time; skipping")
                continue
        for t, plats in (acct.get("time_platforms") or {}).items():
            if in_window([t], cfg, began) and not dry:
                acct = dict(acct, platforms=list(plats))
                print(f"[{profile}] {t} slot: {', '.join(plats)}")
        last_at = turns.get(profile, {}).get("at", 0)
        if not force and time.time() - last_at < MIN_GAP_MINUTES * 60:
            print(f"[{profile}] posted less than {MIN_GAP_MINUTES} min ago; skipping")
            continue
        try:
            if post_one(profile, acct, cfg, assets, turns):
                assets = drop_already_posted(queue_assets())
        except Exception as e:  # one account's problem shouldn't block the others
            print(f"[{profile}] error: {e}", file=sys.stderr)
            log_error(f"post/{profile}", e)      # the Investigator tells the owner if it keeps failing (1 Jan)
            failed = True
    write_queue_index()
    if dry:
        (ROOT / "state" / "test.json").write_text(json.dumps(
            {"at": int(time.time()), "plan": _plan, "posting_switch": switch("posting")},
            indent=1, ensure_ascii=False))
        return
    if failed:
        sys.exit(1)


def write_queue_index():
    """state/queue.json: every waiting clip with its texts, for the Clip Studio website."""
    try:
        tmp = WORK / "qidx"
        tmp.mkdir(parents=True, exist_ok=True)
        run(["gh", "release", "download", "queue", "-p", "*.json", "-D", tmp, "--clobber"],
            check=False)
        repo = os.environ.get("GITHUB_REPOSITORY", "tralesmile/geTeAKlips")
        out = []
        assets_now = queue_assets()
        all_names = {(a["name"] if isinstance(a, dict) else a) for a in assets_now}
        for a in assets_now:
            n = a["name"] if isinstance(a, dict) else a
            if not n.endswith(".mp4"):
                continue
            try:
                meta = json.loads((tmp / (n[:-4] + ".json")).read_text())
            except (OSError, ValueError):
                meta = {}
            meta.update(text_fix(n))
            jpg = n[:-4] + ".jpg"
            out.append({"name": n, "streamer": clip_streamer(n),
                        "thumb": f"https://github.com/{repo}/releases/download/queue/{jpg}"
                        if jpg in all_names else None,
                        "hook_style": meta.get("hook_style"),
                        "url": f"https://github.com/{repo}/releases/download/queue/{n}",
                        "made_at": meta.get("made_at"), "hook": meta.get("hook"),
                        "title": meta.get("title"), "caption": meta.get("caption"),
                        "layout": meta.get("layout"), "duration": meta.get("duration"), "said": meta.get("said"),
                        "check": {k: (meta.get("caption_check") or {}).get(k) for k in
                                  ("ai", "fixed", "dropped", "texts_fixed", "examples", "rejected")}
                        if meta.get("caption_check") else None})
        (ROOT / "state" / "queue.json").write_text(json.dumps(
            {"updated": int(time.time()), "clips": out}, indent=1, ensure_ascii=False))
    except Exception as e:
        print(f"queue index failed: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
