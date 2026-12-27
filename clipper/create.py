"""Create page (Clip Studio → Create): the owner makes one video together with the AI.

  python -m clipper.create <project> <step>

Steps (started by the website through create.yml; the answers are kept in the Clip Studio API, not in this public repo):
  start   watch the pasted link (or read the description, looking at what works now) -> recipe, where the footage
          may be, ideas with one favourite, a few extra questions
  script  text for a video made from scratch (cartoon, picture story, story, quiz, would you rather)
  make    clips from footage: find the moments, cut, subtitles, edit, commentator -> previews
  render  the approved script -> preview
  change  "shorter", "funnier hook", ... in plain words -> a new version next to the old one
  post    posts what the owner planned and whose time has come (nothing else ever posts)

The pasted link is only used for its style. Rules for accounts and the platform check: create_rules.py.
"""
import json
import os
import re
import subprocess
import sys
import time
import traceback
from pathlib import Path

import requests

from . import captions, create_rules as rules
from .common import ROOT, WORK, load_config, log_error, make_thumb, run, switch
from .watch import CantOpen

REPO = os.environ.get("GITHUB_REPOSITORY", "tralesmile/geTeAKlips")
TAG = "create"
MARGIN = 8.0                       # seconds kept before and after a moment, so "start earlier" works later
MAKES = {"clips": "clips from footage", "cartoon": "cartoon with a narrator", "pictures": "realistic pictures with a narrator",
         "story": "told story over gameplay", "quiz": "quiz with 3 clues", "wyr": "would you rather",
         "dub": "funny Serbian dub of an old cartoon"}
LENGTHS = {"short": (12, 20), "medium": (20, 35), "long": (35, 60)}


# ── the project (kept in the Clip Studio API) ──────────────────────────

class Store:
    """Talks to /bot/create on the Clip Studio API. With CREATE_LOCAL=<folder> it uses files (tests)."""

    def __init__(self, pid):
        self.pid, self.job_at = pid, None
        self.local = os.environ.get("CREATE_LOCAL")

    def _call(self, method, path="", body=None):
        from .direct import api_url
        last = ""
        for attempt in range(4):
            try:
                r = requests.request(method, f"{api_url()}/bot/create{path}", json=body, timeout=40,
                                     headers={"X-Bot-Secret": os.environ.get("CS_SECRET", "")})
                if r.status_code < 500:
                    return r.status_code, r.json()
                last = f"{r.status_code} {r.text[:150]}"
            except (requests.RequestException, ValueError) as e:
                last = str(e)[:150]
            time.sleep(3 * (attempt + 1))
        raise RuntimeError(f"Clip Studio API did not answer: {last}")

    def _file(self):
        return Path(self.local) / f"{self.pid}.json"

    def get(self):
        if self.local:
            return json.loads(self._file().read_text())
        code, d = self._call("GET", f"/{self.pid}")
        if code != 200:
            raise SystemExit("project is gone")
        return d

    def shared(self):
        if self.local:
            return {"styles": [], "prefs": {}, "projects": []}
        return self._call("GET")[1]

    def save(self, **body):
        """set={...}, clip={"n":..}, post={"key":..} are merged into the project."""
        if self.local:
            p = self.get()
            for k, v in (body.get("set") or {}).items():
                p.pop(k, None) if v is None else p.__setitem__(k, v)
            if body.get("clip"):
                c = next((x for x in p.setdefault("clips", []) if x["n"] == body["clip"]["n"]), None)
                c.update(body["clip"]) if c else p["clips"].append(body["clip"])
            if body.get("post"):
                for x in p.get("posts", []):
                    if x["key"] == body["post"]["key"]:
                        x.update(body["post"])
            self._file().write_text(json.dumps(p, ensure_ascii=False, indent=1))
            return p
        if self.job_at and not body.get("post"):
            body["job_at"] = self.job_at
        code, d = self._call("POST", f"/{self.pid}", body)
        if code in (404, 409):
            raise SystemExit(f"stopping: {d.get('error')}")       # deleted, or a newer job took over
        return d

    def claim(self, key):
        if self.local:
            return True
        return bool(self._call("POST", f"/{self.pid}", {"claim": key})[1].get("ok"))

    def prefs(self, p):
        if not self.local:
            self._call("POST", "", {"prefs": p})

    def say(self, text, pct):
        fresh_keys()
        print(f"[create] {pct}% {text}", flush=True)
        step = os.environ.get("CREATE_STEP", "")
        self.save(set={"busy": {"step": step, "since": self.job_at or int(time.time()), "text": text, "pct": pct,
                                "run": os.environ.get("GITHUB_RUN_ID")}})


def upload(*paths):
    """Files -> public links on the `create` release."""
    if os.environ.get("CREATE_LOCAL"):
        out = Path(os.environ["CREATE_LOCAL"]) / "files"
        out.mkdir(exist_ok=True)
        for p in paths:
            (out / Path(p).name).write_bytes(Path(p).read_bytes())
        return [f"files/{Path(p).name}" for p in paths]
    if subprocess.run(["gh", "release", "view", TAG, "-R", REPO], capture_output=True).returncode:
        run(["gh", "release", "create", TAG, "-R", REPO, "--title", "Create page files", "--prerelease",
             "--notes", "Previews and uploads of the Create page in Clip Studio. Deleted after about 3 weeks."], check=False)
    run(["gh", "release", "upload", TAG, "-R", REPO, *paths, "--clobber"], timeout=900)
    return [f"https://github.com/{REPO}/releases/download/{TAG}/{Path(p).name}" for p in paths]


def download(name, folder):
    if os.environ.get("CREATE_LOCAL"):
        src = Path(os.environ["CREATE_LOCAL"]) / "files" / name
        if not src.exists():
            raise CantOpen("The file isn't there any more. Upload it again.")
        (folder / name).write_bytes(src.read_bytes())
        return folder / name
    p = subprocess.run(["gh", "release", "download", TAG, "-R", REPO, "-p", name, "-D", str(folder), "--clobber"],
                       capture_output=True, text=True, timeout=900)
    if p.returncode or not (folder / name).exists():
        raise CantOpen("The file isn't there any more (files are kept about 3 weeks). Upload it again.")
    return folder / name


def uploaded_file(names, folder):
    """One uploaded video, joined from its parts."""
    out = folder / re.sub(r"\.part\d\d", "", names[0])
    with open(out, "wb") as f:
        for n in names:
            part = download(n, folder)
            if part == out:
                return out
            f.write(part.read_bytes())
            part.unlink()
    return out


def cleanup(cfg):
    """Delete preview files older than create.keep_days (files of a planned post stay)."""
    if os.environ.get("CREATE_LOCAL"):
        return
    try:
        days = int((cfg.get("create") or {}).get("keep_days", 21))
        rel = json.loads(run(["gh", "api", f"repos/{REPO}/releases/tags/{TAG}"], capture=True))
        planned = {p["id"] for p in Store("x").shared().get("projects", [])
                   if any(x["status"] == "planned" for x in p.get("posts", []))}
        old = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))
        for page in range(1, 6):
            assets = json.loads(run(["gh", "api", f"repos/{REPO}/releases/{rel['id']}/assets?per_page=100&page={page}"],
                                    capture=True))
            for a in assets:
                if a["updated_at"] < old and a["name"].split("_")[1] not in planned:
                    run(["gh", "api", "-X", "DELETE", f"repos/{REPO}/releases/assets/{a['id']}"], check=False, capture=True)
            if len(assets) < 100:
                break
    except Exception as e:
        print(f"[create] cleanup: {str(e)[:200]}")


# ── AI helpers ─────────────────────────────────────────────────────────

_tried = [0.0]


def fresh_keys():
    """A key that was busy a minute and a half ago is tried again (free limits are per minute and per day)."""
    from . import llm
    if time.time() - _tried[0] > 90:
        llm._dead_keys.clear()
        _tried[0] = time.time()


def ask(cfg, prompt, tokens=8000):
    from .dub import ask as ask_json
    fresh_keys()
    return ask_json(cfg, prompt, tokens)


def latin(x, lang):
    """Serbian is always latinica, everywhere; stray letters of other scripts (small models slip) are dropped."""
    if isinstance(x, str):
        return re.sub(r"[\u0590-\u1FFF\u2E80-\uD7FF\uF900-\uFDFF]+ ?", "", captions.to_latin(x) if lang == "sr" else x)
    if isinstance(x, list):
        return [latin(v, lang) for v in x]
    if isinstance(x, dict):
        return {k: latin(v, lang) for k, v in x.items()}
    return x


def background(cfg, store):
    """What the AI should know about the owner: accounts, choices, results, rules."""
    acc = "\n".join(f"- {t['id']} = {t['name']}: {t['about']} ({'Serbian' if t['lang'] == 'sr' else 'English'}"
                    f"{', paused' if t['paused'] else ''})" for t in rules.targets(cfg).values())
    lines = [f"HIS ACCOUNTS:\n{acc}"]
    shared = store.shared()
    prefs = shared.get("prefs") or {}
    usual = {k: max(v, key=v.get) for k, v in (prefs.get("choices") or {}).items() if v}
    if usual:
        lines.append(f"WHAT HE USUALLY PICKS: {json.dumps(usual, ensure_ascii=False)}")
    done = [r for r in (prefs.get("results") or {}).values() if r.get("views")]
    if len(done) >= 3:
        done.sort(key=lambda r: -r["views"])
        lines.append("HIS EARLIER VIDEOS MADE HERE (views): " + "; ".join(
            f"{r.get('make')}/{r.get('lang')}{'/commentator' if r.get('voice') else ''} \"{r.get('hook')}\" {r['views']}"
            for r in done[:4] + done[-3:]))
    try:
        best = json.loads((ROOT / "state" / "winners.json").read_text())[:5]
        lines.append("HOOKS THAT WORKED ON HIS ACCOUNTS: " + "; ".join(f"\"{w['hook']}\" ({w['views']})" for w in best))
    except (OSError, ValueError, KeyError):
        pass
    return "\n".join(lines)


HOUSE = """HOUSE RULES (always):
- Platforms limit reposts. Borders, speed changes, watermarks or a credit don't make a clip original; our own
  commentary, story, humour or a new point of view does. Never suggest tricks that hide where a video comes from.
- Film, series and owned-cartoon footage can't be posted (no account for it). If the video he likes is that, the clip ideas use
  OTHER footage (streams, his own recordings) in the same style.
- Clean humour: nothing sexual, no private body parts, no toilet jokes, no swearing, no insults of nations or religions.
- No casino or betting videos. No sexual content, real violence, politics or war.
- Hooks and titles are honest: they say what really happens in the video. NEVER invent an event, call, fight or story about a
  real person or streamer. An idea for clips says what KIND of moment to look for ("moments when chat catches him"), not
  a thing that supposedly happened. Videos made from scratch (story, cartoon, pictures) use invented people only, never a real
  streamer or celebrity.
- Serbian is always written in latinica with č ć š ž đ, natural spoken language."""

IDEA_SHAPE = """{"path": "footage" or "original",
  "make": footage -> "clips"; original -> "cartoon" (drawn pictures + narrator), "pictures" (realistic pictures + narrator),
          "story" (told story over gameplay), "quiz" (3 clues, reveal), "wyr" (would you rather, 3 rounds)
          or "dub" (funny Serbian dub of a public-domain cartoon like Popeye),
  "title": "3-6 words, in ENGLISH", "what": "what the viewer sees, 1-2 short plain ENGLISH sentences", "why": "why it can work, 1 short
  ENGLISH sentence", "hook": "words on the screen at the start, max 7 words, in the language of the video (lang); for clips a general
  example that fits any such moment", "lang": "sr" or "en",
  "account": "best account id from the list",
  "look": {"length": "short" (12-20 s), "medium" (20-35 s) or "long" (35-60 s), "captions": "karaoke" (word by word, yellow),
           "classic" or "off", "layout": "auto", "full" (fills the screen) or "wide" (whole picture, blurred edges),
           "voice": true/false (our own commentator talks over it; strongly preferred for someone else's footage),
           "extras": list from ["zoom", "progress", "loop", "backstory", "question"]}}"""

START = """You help the owner of short-video accounts make a new video. {how}

{background}

{house}
{wish}
Write everything he reads in plain, short English (he is not a programmer). Only hooks, titles and lines that go ON the
video are in the video's language.

Return ONLY JSON:
{{"name": "project name, 2-5 words",
 "recipe": {{"what": "{what}", "hook": "how the first 2 seconds grab people", "cuts": "pace and camera/edit",
   "captions": "text on screen", "sound": "voice, music, effects", "length": "for example: about 20 seconds", "why": "why people watch it"}},
 "seconds": length of the video in seconds or 0,
 "category": "streamer" | "reality" (reality TV) | "pinkove_zvezde" | "film_series" | "owned_cartoon" (Disney, Tom & Jerry ...) |
   "old_cartoon" (public domain) | "sports" | "music" | "creator" (someone's own video) | "news" | "meme" | "original" | "other",
 "gambling": true/false,
 "source": {{"guess": "where the footage most likely comes from (show, channel, streamer, film), or '' if you can't tell",
   "sure": "high" | "medium" | "low", "search": "words to find the full video", "streamer": "short name from HIS STREAMERS or ''"}},
 "ideas": [6 ideas: 3 with path "footage" and 3 with path "original"; {path_note} each: {idea}],
 "favourite": index of the idea you would pick,
 "questions": [0-2 extra questions ONLY if the answer really changes this video: {{"ask": "short question",
   "options": ["2-4 short answers"], "best": index, "path": "footage" | "original" | "any"}}]}}
HIS STREAMERS: {streamers}"""


def streamers(cfg):
    return [s for s in cfg.get("streamers", []) if s.get("url") and s["name"] not in ("pink", "reality")]


def tidy_idea(i, n):
    if not isinstance(i, dict) or not i.get("title"):
        return None
    look = i.get("look") if isinstance(i.get("look"), dict) else {}
    path = "footage" if i.get("path") == "footage" else "original"
    make = "clips" if path == "footage" else i.get("make") if i.get("make") in MAKES and i.get("make") != "clips" else "cartoon"
    lang = "sr" if make == "dub" or i.get("lang") != "en" else "en"
    ex = [x for x in look.get("extras") or [] if x in ("zoom", "progress", "loop", "backstory", "question")]
    return latin({"id": f"i{n}", "path": path, "make": make, "title": str(i["title"])[:60], "what": str(i.get("what", ""))[:300],
                  "why": str(i.get("why", ""))[:220], "hook": str(i.get("hook", ""))[:70], "lang": lang,
                  "account": str(i.get("account", "")),
                  "look": {"length": look.get("length") if look.get("length") in LENGTHS else "medium",
                           "captions": look.get("captions") if look.get("captions") in ("karaoke", "classic", "off") else "karaoke",
                           "layout": look.get("layout") if look.get("layout") in ("auto", "full", "wide") else "auto",
                           "voice": bool(look.get("voice", path == "footage")), "extras": ex}}, lang)


def tidy_brief(d):
    ideas = [x for x in (tidy_idea(i, n) for n, i in enumerate(d.get("ideas") or [])) if x]
    if not ideas:
        raise RuntimeError("the AI gave no usable ideas")
    try:
        fav = min(max(int(d.get("favourite") or 0), 0), len(ideas) - 1)
    except (TypeError, ValueError):
        fav = 0
    qs = []
    for k, q in enumerate(d.get("questions") or []):
        if isinstance(q, dict) and q.get("ask") and len(q.get("options") or []) >= 2:
            qs.append({"id": f"q{k}", "ask": str(q["ask"])[:140], "options": [str(o)[:60] for o in q["options"]][:4],
                       "best": q.get("best") if isinstance(q.get("best"), int) else 0,
                       "path": q.get("path") if q.get("path") in ("footage", "original") else "any"})
    src = d.get("source") if isinstance(d.get("source"), dict) else {}
    rec = d.get("recipe") if isinstance(d.get("recipe"), dict) else {}
    return {"recipe": {k: latin(str(rec.get(k, "")), "en")[:320] for k in ("what", "hook", "cuts", "captions", "sound", "length", "why")},
            "seconds": d.get("seconds") if isinstance(d.get("seconds"), (int, float)) else 0,
            "category": d.get("category") if d.get("category") in rules.FOOTAGE | {"original"} else "other",
            "gambling": bool(d.get("gambling")),
            "source": {k: str(src.get(k) or "")[:160] for k in ("guess", "sure", "search", "streamer")},
            "ideas": ideas, "favourite": ideas[fav]["id"], "questions": qs[:2]}


# ── step: start ─────────────────────────────────────────────────

def popular_now(cfg, text):
    """What already gets views for this wish: YouTube search (real view counts) and, when available, Google."""
    from . import watch
    try:
        q = ask(cfg, "The owner of short-video accounts (Balkan and US viewers) wants this video:\n" + text +
                "\nGive 2 short YouTube searches (3-5 words) that find popular short videos like it, one in the language "
                'of the video. Return ONLY JSON: {"searches": ["...", "..."]}', 600).get("searches") or []
    except Exception as e:
        print(f"[create] search words: {e}")
        q = [text[:60]]
    seen, found = set(), []
    for s in q[:2]:
        try:
            d = json.loads(watch.ytdlp(["--flat-playlist", "-J"], f"ytsearch15:{s} shorts", 120) or "{}")
        except Exception as e:
            print(f"[create] youtube search: {str(e)[:150]}")
            continue
        for e in d.get("entries") or []:
            if e.get("id") and e["id"] not in seen and (e.get("view_count") or 0) > 1000 and (e.get("duration") or 0) < 400:
                seen.add(e["id"])
                found.append({"title": str(e.get("title"))[:110], "views": int(e["view_count"]),
                              "url": f"https://www.youtube.com/watch?v={e['id']}"})
    found.sort(key=lambda x: -x["views"])
    from .llm import search_web
    web = search_web(cfg, f"What short videos about this are popular right now on TikTok, Reels and Shorts? Topic: {text}\n"
                          "Answer in at most 8 short lines with concrete examples and why they work.")
    return found[:8], web[:2500]


def step_start(store, p, cfg, data):
    from . import watch
    start = p.get("start") or {}
    url, text, files = (start.get("url") or "").strip(), (start.get("text") or "").strip(), start.get("files") or []
    names = ", ".join(f"{s['name']} ({s.get('credit')})" for s in streamers(cfg))
    fill = dict(background=background(cfg, store), house=HOUSE, idea=IDEA_SHAPE, streamers=names,
                wish=f"\nWHAT HE WROTE ABOUT IT (follow this first): {text}\n" if text else "")
    found, meta = [], {}
    if url or files:
        store.say("Opening the video", 10)
        folder = WORK / p["id"]
        folder.mkdir(parents=True, exist_ok=True)
        if files:
            src = uploaded_file(files, folder)
        elif watch.YOUTUBE.search(url):
            src = url
            try:
                meta = watch.info(url)
            except CantOpen:
                pass                              # Gemini can still open it
        else:
            meta = watch.info(url)
            if meta["seconds"] > 1200:
                raise CantOpen("This is a long video. Paste a short one here for its style, and use the long one as footage in the next step.")
            src = watch.fetch(url, folder / "ref.mp4", 720)
        secs = meta.get("seconds") or 0
        if not isinstance(src, str):
            from .edit import probe
            secs = probe(src)[2]
        store.say("AI is watching the video", 40)
        about = f" Its title: \"{meta['title']}\", posted by {meta['by']}." if meta.get("title") else ""
        d = watch.ask(src, START.format(
            how="Watch and listen to this video. He likes it and wants to make his own video in this style (never a copy "
                f"or a re-upload of it).{about}",
            what="what happens, 1-2 short sentences",
            path_note="the footage ideas use OTHER footage of the same kind, cut in this style;", **fill), secs)
        d["seconds"] = secs or d.get("seconds")
        if secs and isinstance(d.get("recipe"), dict):
            d["recipe"]["length"] = f"{secs:.0f} seconds" if secs < 100 else f"{int(secs // 60)} min {int(secs % 60)} s"
    else:
        if not text:
            raise CantOpen("Paste a link or write what you want.")
        store.say("Looking at what works right now", 15)
        found, web = popular_now(cfg, text)
        store.say("AI is thinking of ideas", 55)
        seen = "\n".join(f"- {f['title']} ({f['views']} views)" for f in found) or "(search gave nothing usable)"
        d = ask(cfg, START.format(
            how=f"He describes what he wants.\nPOPULAR VIDEOS LIKE IT ON YOUTUBE (real numbers):\n{seen}\n"
                f"{'FROM THE WEB:' + chr(10) + web if web else ''}\nLearn from what works, never copy a video.",
            what="what he wants, in 1-2 short sentences",
            path_note="if his wish clearly needs only one path, give up to 5 ideas for that path and 1 for the other;", **fill), 9000)
    brief = tidy_brief(d)
    real = [n.lower() for s in cfg.get("streamers", []) for n in (s["name"], str(s.get("credit") or "")) if len(n) > 3]
    keep = [i for i in brief["ideas"] if i["make"] not in ("story", "cartoon", "pictures")
            or not any(n in f"{i['title']} {i['what']} {i['hook']}".lower() for n in real)]      # no made-up stories about real people
    if keep and len(keep) < len(brief["ideas"]):
        brief["ideas"] = keep
        if brief["favourite"] not in [i["id"] for i in keep]:
            brief["favourite"] = keep[0]["id"]
    brief["looked_at"] = found
    if meta.get("title"):
        brief["link_title"], brief["link_by"] = meta["title"][:120], meta["by"][:60]
    store.save(set={"brief": brief, "name": str(d.get("name") or "New video")[:60]})
    results = {r["file"]: {k: r.get(k) for k in ("make", "lang", "voice", "hook", "views")}
               for r in rules.results() if r.get("file")}
    if results:                                    # remember how earlier videos did (stats.json forgets after a week)
        old = (store.shared().get("prefs") or {}).get("results") or {}
        store.prefs({"results": dict(list({**old, **results}.items())[-60:])})
    cleanup(cfg)


def remember_choices(store, data):
    """Count what he picks, so the page can suggest it first next time."""
    a = data.get("answers") or {}
    try:
        c = (store.shared().get("prefs") or {}).get("choices") or {}
        for k, v in {"make": data.get("make") or "clips", **{k: a.get(k) for k in
                     ("lang", "length", "captions", "layout", "voice", "count")}}.items():
            if v is not None:
                v = {True: "yes", False: "no"}.get(v, str(v)) if isinstance(v, bool) else str(v)
                c.setdefault(k, {})
                c[k] = {x: round(n * 0.9, 2) for x, n in c[k].items()}      # newer choices count more
                c[k][v] = round(c[k].get(v, 0) + 1, 2)
        store.prefs({"choices": c})
    except Exception as e:
        print(f"[create] choices: {e}")


def wishes(data):
    """Everything he said in his own words, for the prompts."""
    a = data.get("answers") or {}
    lines = [f"- {n['q']}: {n['a']}" for n in a.get("notes") or [] if n.get("a")]
    if a.get("wish"):
        lines.append(f"- {a['wish']}")
    return "\n".join(lines) or "-"


# ── step: script (videos from scratch) ─────────────────────────────────

def script_prompt(make, idea, lang, seconds, wish, recipe):
    from .toons import CAST
    language = "Serbian (srpski, latinica, natural spoken language like telling a friend in a kafana)" if lang == "sr" \
        else "natural spoken English"
    head = f"""Write the text for a short vertical video. Language of everything on the video: {language}.
IDEA: {idea['title']}: {idea['what']}
HOOK IDEA: {idea.get('hook') or '-'}
STYLE TO LEARN FROM (never copy its words or story): {json.dumps(recipe, ensure_ascii=False)}
WHAT THE OWNER SAID (follow it first):
{wish}

{HOUSE}
"""
    words = int(seconds * 2.4)
    tail = ('"caption": "post text: 1 sentence + a question for the comments", "hashtags": "#5 #hashtags", '
            '"factual": true if it states real facts')
    if make in ("cartoon", "pictures"):
        look = "a 3D cartoon film still" if make == "cartoon" else "a realistic cinematic photo (fictional people, no celebrities)"
        cast = f"\nRecurring characters he already has (use them when they fit, copy the description word for word):\n{CAST}" \
            if lang == "sr" and make == "cartoon" else ""
        return head + f"""{4 if seconds < 30 else 6}-7 scenes, together about {words} words, short spoken sentences. The first sentence stops the
scroll. A clear build-up and one strong punchline or twist in the last scene.{cast}
Return ONLY JSON: {{"title": "hook on screen, max 6 words", "scenes": [{{"text": "what the narrator says",
"picture": "ENGLISH description for {look}: who, where, what happens, emotion; describe recurring people the same way every time"}}],
{tail}}}"""
    if make == "story":
        return head + f"""An original first-person story, about {words} words, short spoken sentences, strong first sentence, rising tension,
a twist at the end. No real names.
Return ONLY JSON: {{"title": "hook on screen, max 7 words", "story": "the text", {tail}}}"""
    if make == "quiz":
        return head + f"""A quiz with ONE answer (person, thing, place, film, food ...) and 3 clues from hard to easy. Only well-known facts you are
sure about; each clue max 70 characters; no clue contains the answer.
Return ONLY JSON: {{"title": "max 60 characters", "head": "big words on top, max 18 characters, e.g. {'POGODI GRAD' if lang == 'sr' else 'GUESS THE CITY'}",
"say": "first spoken sentence, max 14 words, says there are 3 clues", "clues": ["", "", ""], "answer": "", "fact": "fun fact, max 90 characters", {tail}}}"""
    return head + f""""{'Šta bi radije' if lang == 'sr' else 'Would you rather'}": 3 rounds, two options each that are really hard to choose between
and fun to argue about; each option max 45 characters and reads well after "{'Šta bi radije:' if lang == 'sr' else 'Would you rather'}".
Return ONLY JSON: {{"title": "max 60 characters", "rounds": [["A", "B"], ["A", "B"], ["A", "B"]], {tail}}}"""


def tidy_script(s, make):
    s = {k: v for k, v in s.items() if v not in (None, "")}
    s["title"] = str(s.get("title") or "")[:80]
    if make in ("cartoon", "pictures"):
        s["scenes"] = [{"text": str(x["text"]).strip(), "picture": str(x.get("picture") or x["text"])[:600]}
                       for x in s.get("scenes") or [] if isinstance(x, dict) and str(x.get("text") or "").strip()][:8]
        ok = len(s["scenes"]) >= 3
    elif make == "story":
        ok = len(str(s.get("story") or "").split()) >= 30
    elif make == "quiz":
        s["clues"] = [str(c)[:110] for c in s.get("clues") or []][:3]
        ok = len(s["clues"]) == 3 and bool(s.get("answer"))
    else:
        s["rounds"] = [[str(a)[:70], str(b)[:70]] for a, b in (r for r in s.get("rounds") or []
                                                               if isinstance(r, list) and len(r) == 2)][:3]
        ok = len(s["rounds"]) == 3
    if not ok:
        raise ValueError("script is incomplete")
    return s


REVIEW = """You are a strict {who} editor. A short video text, language: {language}:
{script}
Check: 1) is the first line strong, 2) is it really {goal}, with a clear ending, 3) go sentence by sentence: does it sound like a
person talking (not translated)? Every idiom must be one people really say (Serbian: "noge su mu se odsekle", never "otkinule"),
every case ending, tense and gender correct, no mixed Croatian/Serbian forms, 3b) is the humour clean (nothing sexual, no private
body parts, no toilet jokes), 4) are the facts right, 5) does it follow the owner's wish: {wish}
Rewrite everything that is weak; keep what is good, the same JSON shape, and the picture descriptions matching the text.
Return ONLY JSON: {{"score": 1-10 before your changes, "wrong_facts": "what was false or ''", "script": {{...}}}}"""


def write_script(cfg, make, idea, answers, wish, recipe, say=None):
    lang = answers.get("lang") or idea.get("lang") or "sr"
    lo, hi = LENGTHS.get(answers.get("length"), LENGTHS["medium"])
    seconds = {"short": 22, "medium": 38, "long": 58}.get(answers.get("length"), 38)
    prompt, s = script_prompt(make, idea, lang, seconds, wish, recipe), None
    for attempt in range(3):
        try:
            s = tidy_script(ask(cfg, prompt, 6000), make)
            break
        except (ValueError, TypeError) as e:
            print(f"[create] script try {attempt + 1}: {e}")
    if not s:
        raise RuntimeError("the AI could not write a usable text")
    if say:
        say("Second AI is checking the text", 60)
    try:
        r = ask(cfg, REVIEW.format(who="Balkan comedy and language" if lang == "sr" else "short-video",
                                   language="Serbian latinica" if lang == "sr" else "English", wish=wish,
                                   goal="right and fun" if make in ("quiz", "wyr") else "funny or gripping",
                                   script=json.dumps(s, ensure_ascii=False)), 6000)
        better = tidy_script(dict(s, **(r.get("script") or {})), make)
        s, s["score"] = better, r.get("score")
    except Exception as e:                       # the first text still stands
        print(f"[create] review skipped: {e}")
    if make == "quiz" or s.get("factual") is True:
        from .toons import CHECK
        for attempt in range(2):                 # a wrong fact is corrected once; what stays doubtful is shown to him
            chk = ask(cfg, CHECK.format(script=json.dumps(s, ensure_ascii=False)), 1500)
            s.pop("doubt", None)
            if chk.get("ok") is True:
                break
            s["doubt"] = str(chk.get("wrong") or "the AI wasn't sure about a fact")[:250]
            if attempt == 0:
                try:
                    fixed = ask(cfg, f"""This short video text has a wrong fact: {s['doubt']}
TEXT: {json.dumps(s, ensure_ascii=False)}
Correct only that (replace the claim by a true one that fits just as well) and keep the language, everything else and the JSON shape.
Return ONLY JSON: {{"script": {{...}}}}""", 6000)
                    s = tidy_script(dict(s, **(fixed.get("script") or {})), make)
                except Exception as e:
                    print(f"[create] fact fix: {e}")
                    break
    keep = {k: s.pop(k) for k in ("score", "doubt", "factual") if k in s}
    pics = [x.pop("picture") for x in s["scenes"]] if s.get("scenes") else []
    s = latin(captions.proofread_json(s, cfg, lang, context=f"{MAKES[make]}: {idea['title']}"), lang)
    for x, pic in zip(s.get("scenes") or [], pics):
        x["picture"] = pic
    return dict(s, make=make, lang=lang, **keep)


def step_script(store, p, cfg, data):
    store.say("AI is writing the text", 25)
    remember_choices(store, data)
    s = write_script(cfg, data["make"], data["idea"], data.get("answers") or {}, wishes(data),
                     (p.get("brief") or {}).get("recipe") or {}, store.say)
    store.save(set={"script": s, "settings": {k: data.get(k) for k in ("idea", "answers", "make", "path")}})


# ── step: render (videos from scratch) ─────────────────────────────────

def tags_of(s):
    return " ".join(re.findall(r"#[\w]+", str(s.get("hashtags") or "")))[:200]


def no_quotes(t):
    return re.sub(r"(?<![\w])['\"„“”‘’«»]+|(?<!\bl)['\"„“”‘’«»]+(?![\w])", "", t)


def draw(cfg, s, folder, reuse=None):
    """Finished script -> (video, pictures)."""
    from . import formats, toons
    make, lang = s["make"], s["lang"]
    if make in ("cartoon", "pictures"):       # quotation marks look like mistakes in word-by-word subtitles
        s = dict(s, scenes=[dict(x, text=no_quotes(x["text"])) for x in s["scenes"]])
        return toons.render(cfg, s, lang, "toon" if make == "cartoon" else "photo", "", folder, reuse,
                            int((cfg.get("create") or {}).get("pictures_per_video", 8)))
    if make == "story":
        return formats.render_story(no_quotes(s["story"]), s.get("title", ""), lang, "", folder), {}
    if make == "quiz":
        txt = {"plain": True} | {k: v for k, v in (("head", s.get("head")), ("say", s.get("say"))) if v}
        return formats.render_quiz(dict(s, txt=txt), lang, "", folder), {}
    if make == "wyr":
        return formats.render_wyr(s["rounds"], lang, "", folder), {}
    raise RuntimeError(f"unknown kind {make}")


def save_original(store, p, cfg, n, s, folder, note, reuse=None, old_pics=None):
    """Render script `s` as the next version of clip `n` and save it to the project."""
    from .voice import duration
    pid = p["id"]
    clip = next((c for c in p.get("clips") or [] if c["n"] == n), None)
    v = max([x["v"] for x in (clip or {}).get("versions") or []] or [0]) + 1
    video, pics = draw(cfg, s, folder, reuse)
    out = folder / f"cr_{pid}_c{n}_v{v}.mp4"
    Path(video).replace(out)
    thumb = make_thumb(out, 900)
    files, names = [out] + ([thumb] if thumb else []), dict(old_pics or {})
    for i, pic in pics.items():
        if str(i) in names and reuse and i in reuse:
            continue
        name = folder / f"cr_{pid}_c{n}_v{v}pic{i}.jpg"
        name.write_bytes(Path(pic).read_bytes())
        files.append(name)
        names[str(i)] = name.name
    links = upload(*files)
    ver = {"v": v, "url": links[0], "file": out.name, "thumb": links[1] if thumb else None,
           "seconds": round(duration(str(out)), 1), "note": note, "hook": s.get("title", ""), "script": s, "pics": names,
           "at": int(time.time())}
    texts = {"title": s.get("title", ""), "caption": str(s.get("caption") or ""), "tags": tags_of(s),
             "comment": "Šta vi mislite? 👇" if s["lang"] == "sr" else "What do you think? 👇"}
    body = {"n": n, "path": "original", "make": s["make"], "lang": s["lang"], "category": "original", "ai": True,
            "voice": True, "versions": ((clip or {}).get("versions") or []) + [ver], **texts}
    body["accounts"] = fit(cfg, dict(body, seconds=ver["seconds"]), (clip or {}).get("accounts"))
    store.save(clip=body)
    return body


def step_render(store, p, cfg, data):
    folder = WORK / p["id"]
    folder.mkdir(parents=True, exist_ok=True)
    if data.get("make") == "dub":
        return render_dub(store, p, cfg, data, folder)
    s = tidy_script(data["script"], data["script"]["make"])
    fixed = captions.proofread_json({k: v for k, v in s.items() if k not in ("scenes", "make", "lang", "doubt", "score")},
                                    cfg, s["lang"])
    for x in s.get("scenes") or []:              # his own words stay; only spelling is checked
        x["text"] = latin(captions.proofread_text(x["text"], s["lang"], cfg, s.get("title", "")), s["lang"])
    s = latin(dict(s, **fixed), s["lang"])
    store.save(set={"script": s})
    store.say({"cartoon": "Drawing the pictures and recording the voice", "pictures": "Making the pictures and recording the voice"}
              .get(s["make"], "Recording the voice and building the video"), 25)
    n = max([c["n"] for c in p.get("clips") or []] or [0]) + 1
    clip = save_original(store, p, cfg, n, s, folder, "First version")
    suggest(store, cfg, [clip])


def render_dub(store, p, cfg, data, folder):
    from . import dub
    import copy
    import random
    c = copy.deepcopy(cfg)
    d = c.setdefault("cartoon_dubs", {})
    d["personas"] = f"{d.get('personas', '')}\nŽELJA VLASNIKA ZA OVAJ VIDEO (obavezno poštuj): {data['idea']['title']}: " \
                    f"{data['idea']['what']} {wishes(data)}"
    items = [i for i in d.get("cartoons") or []]
    random.shuffle(items)
    wish = json.dumps(data, ensure_ascii=False).lower()
    items.sort(key=lambda i: (not any(w in wish for w in re.findall(r"[a-zščćžđ']{5,}", i["title"].lower())), not i.get("sample")))
    used, last = dub.load_used(), ""
    for k, item in enumerate(items[:4]):
        store.say(f"Writing and acting a new dub for “{item['title']}” (this one takes 15–40 minutes)", 15 + k * 20)
        try:
            out, meta = dub.make_one(c, item, folder / f"dub{k}", used) if (folder / f"dub{k}").mkdir(exist_ok=True) is None else None
        except Exception as e:
            last = str(e)[:200]
            print(f"[create] dub {item['title']}: {last}")
            continue
        dub.save_used(used)
        sc, n = meta["script"], max([x["n"] for x in p.get("clips") or []] or [0]) + 1
        name = folder / f"cr_{p['id']}_c{n}_v1.mp4"
        Path(out).replace(name)
        thumb = make_thumb(name, 1500)
        links = upload(name, *([thumb] if thumb else []))
        ver = {"v": 1, "url": links[0], "file": name.name, "thumb": links[1] if thumb else None, "seconds": meta["seconds"],
               "note": "First version" if meta["ok"] else "Didn't pass my own quality check (sync, voices or jokes). Look carefully",
               "hook": sc.get("hook", ""), "at": int(time.time())}
        body = {"n": n, "path": "original", "make": "dub", "lang": "sr", "category": "old_cartoon", "ai": True, "voice": True,
                "credit": f"{meta['cartoon']} ({meta['year']}), javno vlasništvo", "versions": [ver],
                "title": sc.get("title") or sc.get("hook", ""), "caption": f"{sc.get('description', '')} Glasovi su AI.".strip(),
                "tags": d.get("hashtags", ""), "comment": "Koji lik je najsmešniji? 😂"}
        body["accounts"] = fit(cfg, dict(body, seconds=ver["seconds"]))
        store.save(clip=body)
        return suggest(store, cfg, [body])
    raise RuntimeError(f"no cartoon scene worked this time: {last}")


# ── step: make (clips from footage) ────────────────────────────────────

def has_audio(path):
    out = run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", path],
              capture=True)
    return bool(out.strip())


def cut(src, a, b, dst):
    """Exact cut, turned upright (phones), max 1920 wide, always with a sound track."""
    ss = ["-ss", f"{max(a, 0):.2f}", "-i", src, "-t", f"{b - max(a, 0):.2f}"]
    audio = has_audio(src)
    vf = "scale='if(gt(iw,ih),min(1920,iw),min(1080,iw))':-2,scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1,fps=30"
    run(["ffmpeg", "-y", "-v", "error", *ss, *([] if audio else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]),
         "-map", "0:v:0", "-map", "0:a:0" if audio else "1:a", "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ac", "2", "-shortest", "-movflags", "+faststart", dst])
    return dst


def hear(path, cfg, hint=""):
    """(words [(start, end, text)], language) with the accurate model; the language is recognised from the sound."""
    from . import analyze
    model = analyze.whisper_model(cfg.get("caption_model", "large-v3-turbo"))
    kw = dict(word_timestamps=True, beam_size=5, vad_filter=True, condition_on_previous_text=False)
    sound = analyze.load_audio_16k(path)
    segs, meta = model.transcribe(sound, initial_prompt=hint or None, **kw)
    lang = meta.language                    # known before the text is read, so nothing is done twice
    if lang in ("sr", "hr", "bs", "sh", "sl", "mk"):
        lang = "sr"
        segs, _ = model.transcribe(sound, language="sr", initial_prompt="Srpski, latinica. Brate, šta, kako, ajde, jao. " + hint, **kw)
    words = [(w.start, w.end, w.word) for s in segs for w in (s.words or []) if getattr(w, "probability", 1) >= 0.3]
    return words, lang


def translate(cfg, words, to):
    """Subtitles in the video's language when people speak another one: same timing, translated line by line."""
    lines, cur = [], []
    for w in words:
        if cur and (w[0] - cur[-1][1] > 0.7 or cur[-1][2].strip()[-1:] in ".?!" or len(cur) >= 12):
            lines.append(cur)
            cur = []
        cur.append(w)
    if cur:
        lines.append(cur)
    if not lines:
        return words
    d = ask(cfg, f"""Translate these subtitle lines of one short video into {'Serbian (latinica, natural spoken)' if to == 'sr' else 'English'}.
Keep it as short as the original, natural, the same joke and tone. Same number of lines.
{json.dumps([''.join(x[2] for x in ln).strip() for ln in lines], ensure_ascii=False)}
Return ONLY JSON: {{"lines": ["..."]}}""", 4000)
    new = d.get("lines") or []
    if len(new) == len(lines):                   # second look: a line must be a sentence people really say
        try:
            better = ask(cfg, f"""You are a strict {'Serbian language editor (latinica, č ć š ž đ)' if to == 'sr' else 'English editor'}. These subtitle lines were
translated from speech. Original: {json.dumps([''.join(x[2] for x in ln).strip() for ln in lines], ensure_ascii=False)}
Translation: {json.dumps(new, ensure_ascii=False)}
Read them as one conversation. Fix every line that is wrong, half a sentence, word-for-word or not natural spoken language. The speech
recognizer may have misheard a word: then translate what was clearly meant. Same number of lines, about the same length.
Return ONLY JSON: {{"lines": ["..."]}}""", 4000).get("lines") or []
            if len(better) == len(new):
                new = better
        except Exception as e:
            print(f"[create] translation check: {e}")
    if len(new) != len(lines):
        raise RuntimeError("translation has a different number of lines")
    out = []
    for ln, text in zip(lines, new):
        ws, a, b = str(latin(text, to)).split(), ln[0][0], ln[-1][1]
        total = sum(len(w) + 1 for w in ws) or 1
        t = a
        for w in ws:
            d_ = (b - a) * (len(w) + 1) / total
            out.append((t, t + d_, " " + w))
            t += d_
    return out


PICK = """You are an expert short-form video editor. {look} "{title}"{by}. It is {dur:.0f} seconds long{part}.
{versions}

THE OWNER'S IDEA: {idea}
STYLE TO COPY (style only): {recipe}
WHAT HE SAID (follow it first):
{wish}

{house}
{learn}
Each clip: {lo}-{hi} seconds, starts the instant something happens (no greetings, no dead air), makes sense on its own, ends right
after the payoff. {lang_note}
{transcript}
Return ONLY a JSON array, best first, each item:
{{"start": "H:MM:SS.s", "end": "H:MM:SS.s", "peak": "H:MM:SS.s of the best single second",
 "why": "why this moment, 1 short plain ENGLISH sentence for the owner",
 "hook": "on-screen words, max 7 words, no emoji", "title": "post title, max 70 characters",
 "caption": "post text, 80-150 characters, ends with a short question", "comment": "first comment: a fun question, max 12 words",
 "hashtags": "#5 #fitting #hashtags", "backstory": "one line of context that the clip itself shows, max 60 characters, or ''",
 "question": "short question for the end card, max 22 characters", "options": ["max 16 characters", "max 16 characters"],
 "gambling": true if the moment is mainly casino or betting}}"""


def parse_moments(raw, lo, hi, dur, n, overlap):
    from .analyze import to_seconds
    out = []
    for c in raw if isinstance(raw, list) else []:
        try:
            a, b = to_seconds(c["start"]), to_seconds(c["end"])
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
        a, b = max(a, 0), min(b, dur)
        if b - a < min(lo, dur) * 0.8:
            b = min(a + lo, dur)
            a = max(0, min(a, b - lo))
        b = min(b, a + hi * 1.15)
        if b - a < 4 or (not overlap and any(a < o["end"] and b > o["start"] for o in out)):
            continue
        try:
            peak = to_seconds(c.get("peak"))
        except (ValueError, TypeError, AttributeError):
            peak = None
        out.append(dict(c, start=round(a, 2), end=round(b, 2), peak=peak if peak and a < peak < b else None))
        if len(out) >= n:
            break
    return out


def json_list(text):
    from .analyze import _first_json_array
    t = re.sub(r",\s*([}\]])", r"\1", (text or "").replace("“", '"').replace("”", '"'))
    m = re.search(r"\[.*\]", t, re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except ValueError:
        return _first_json_array(t)


def newest_stream(st):
    from .make import list_vods, video_info
    for v in list_vods(st["url"], 4):
        try:
            i = video_info(v["url"])
        except Exception as e:
            print(f"[create] {v['url']}: {str(e)[:120]}")
            continue
        dur = i["duration"] or v.get("duration") or 0
        if dur > 600:
            return v["url"], i["title"] or v["title"], dur
    raise CantOpen(f"{st.get('credit') or st['name']} has no finished stream right now. Pick another streamer or paste a link.")


def open_source(store, p, cfg, data, folder):
    """{"file" (whole video here) or "url" (cut pieces from a long one), "seconds", "title", "by", "credit", "from", "to", ...}"""
    from . import watch
    from .edit import probe
    from .analyze import to_seconds
    src = data.get("source") or {}

    def secs(v):
        try:
            return to_seconds(v) if str(v or "").strip() else None
        except ValueError:
            return None
    lo, hi = secs(src.get("from")), secs(src.get("to"))
    span = 60 * int((cfg.get("create") or {}).get("part_minutes", 90))
    out = {"own": bool(src.get("own")), "from": 0, "credit": "", "title": "", "by": "", "streamer": None}
    if src.get("type") == "upload":
        store.say("Opening your file", 6)
        out["file"] = uploaded_file(src["files"], folder)
        out["seconds"] = probe(out["file"])[2]
        out["title"] = src.get("name") or "uploaded video"
    else:
        url = str(src.get("url") or "").strip()
        if src.get("type") == "streamer":
            st = next((s for s in streamers(cfg) if s["name"] == src.get("streamer")), None)
            if not st:
                raise CantOpen("I don't know this streamer. Pick another one.")
            store.say(f"Looking for {st.get('credit') or st['name']}'s newest stream", 5)
            url, title, dur = newest_stream(st)
            out.update(streamer=st, credit=st.get("credit") or st["name"], title=title, by=st.get("credit") or st["name"])
        else:
            store.say("Opening the footage", 5)
            i = watch.info(url)
            if i["live"]:
                raise CantOpen("This stream is still live. Try again when it is over.")
            title, dur = i["title"], i["seconds"]
            who = next((s for s in streamers(cfg) if i["by"] and i["by"].lower() in (s["name"], str(s.get("credit")).lower())), None)
            out.update(streamer=who, credit=(who or {}).get("credit") or i["by"], title=title, by=i["by"])
        out["url"], out["seconds"] = url, dur
        if not dur or dur <= 1500:                       # up to 25 minutes: the whole video
            store.say("Downloading the footage", 10)
            out["file"] = watch.fetch(url, folder / "source.mp4")
            out["seconds"] = probe(out["file"])[2]
    out["to"] = out["seconds"]
    if lo is not None and lo < out["seconds"] - 5:
        out["from"] = lo
        out["to"] = min(out["seconds"], lo + span)
    if hi is not None and hi > out["from"] + 5:
        out["to"] = min(out["to"], hi) if lo is not None else min(out["seconds"], hi)
    if out["to"] - out["from"] > span:
        out["from"] = out["to"] - span
        out["note"] = f"It is long, so I searched the {'newest' if hi is None else 'last'} {span // 60} minutes of it. " \
                      "Give a time (from – to) to search another part."
    return out


def find_moments(store, p, cfg, data, src, n, lo, hi, lang, folder):
    """The AI picks the moments: it watches videos up to 20 minutes, and reads + hears long ones."""
    from . import analyze, watch
    from .llm import complete
    a, b = src["from"], src["to"]
    dur, idea = b - a, data.get("idea") or {}
    short = dur < hi * 1.6                               # not enough for several moments: several versions of it
    part_file = None
    if src.get("file"):
        part_file = src["file"]
        if a > 0 or b < src["seconds"] - 1:
            part_file = cut(src["file"], a, b, folder / "part.mp4")
        audio = part_file
    else:
        from .make import download_audio
        store.say("Downloading the sound to find the best moments", 12)
        audio = download_audio(src["url"], a, b, folder)
    store.say(f"Listening to {dur / 60:.0f} minutes of talking (takes about {max(1, round(dur / 60 / 9))} min)" if dur > 600
              else "Listening to what is said", 18)
    heard = ""
    try:
        heard = analyze.build_transcript(audio, dict(cfg, language=(src.get("streamer") or {}).get("language")), 0.0)
    except Exception as e:
        print(f"[create] transcript: {str(e)[:200]}")
    if not part_file:
        Path(audio).unlink(missing_ok=True)
    see = bool(part_file) and dur <= 1200
    if not see and not heard:
        raise CantOpen("I hear nobody talking in this part, so I can't find the moments. Give another part (from – to).")
    prompt = PICK.format(
        look="Watch and listen to this video" if see else "This is what is said in the video",
        title=src["title"], by=f" by {src['by']}" if src.get("by") else "", dur=dur,
        part="" if see else " ([LOUD] marks screaming, laughing or big reactions)",
        versions=f"It is short, so make {n} clearly DIFFERENT versions of it: another start, length and hook. They may overlap."
        if short else f"Pick the {n + 2} best moments for this idea. They must not overlap.",
        idea=f"{idea.get('title', '')}: {idea.get('what', '')} (hook idea: {idea.get('hook') or '-'})",
        recipe=json.dumps((p.get("brief") or {}).get("recipe") or data.get("recipe") or {}, ensure_ascii=False),
        wish=wishes(data) + (f"\n- Hook he wrote (use it word for word on the clip where it fits best): {data['answers']['hook']}"
                             if (data.get("answers") or {}).get("hook") else ""),
        house=HOUSE, learn=analyze.winners_note(), lo=min(lo, int(dur)), hi=hi,
        lang_note=f"hook, title, caption, comment, hashtags, backstory, question and options are in "
                  f"{'Serbian latinica, natural Balkan slang' if lang == 'sr' else 'natural English'}.",
        transcript=f"\nTRANSCRIPT:\n{heard[:120000]}\n" if heard else "\n(Nobody talks in it.)\n")
    store.say("AI is choosing the best moments", 30)
    raw = None
    if see:
        try:
            got = watch.ask(part_file, prompt.replace("Return ONLY a JSON array, best first, each item:",
                                                      'Return ONLY JSON {"clips": [...]}, best first, each item:'), dur)
            raw = got.get("clips") if isinstance(got, dict) else got
        except Exception as e:
            print(f"[create] watching failed, using the transcript: {str(e)[:300]}")
            if not heard:
                raise
    if not raw:
        raw = json_list(complete(cfg, prompt, 9000))
    found = parse_moments(raw, lo, hi, dur, n if short else n + 2, short)
    if not found:
        raise CantOpen("I found no good moment for this idea in that part. Try another part or another idea.")
    return latin(found, lang), a


def edit_clip(cfg, spec, raw, out, folder, prefix="e"):
    """One finished video from the kept raw piece and its settings. Returns (seconds, warnings)."""
    from . import commentary, edit
    from .voice import duration
    s, warn = spec["settings"], []
    seg = cut(raw, spec["in"], spec["out"], folder / f"{prefix}_seg.mp4")
    words = [(w[0] - spec["in"], w[1] - spec["in"], w[2]) for w in spec["words"] if spec["in"] - 0.05 <= w[0] < spec["out"]]
    ex, voice = set(s.get("extras") or []), bool(s.get("voice"))
    style = {"karaoke": s.get("captions") == "karaoke", "captions": s.get("captions") != "off", "layout": s.get("layout", "auto"),
             "shake": "zoom" in ex, "progress": "progress" in ex, "loop": "loop" in ex and not voice,
             "backstory": spec.get("backstory") if "backstory" in ex and not voice else "",
             "verdict": {"question": spec.get("question"), "options": spec.get("options") or []}
             if "question" in ex and spec.get("question") and not voice else {}}
    peak = spec["peak"] - spec["in"] if s.get("teaser") and spec.get("peak") and spec["in"] < spec["peak"] < spec["out"] else None
    plain = folder / f"{prefix}_plain.mp4" if voice else out
    _, layout = edit.render(seg, plain, words, "" if voice else spec["hook"], spec.get("credit", ""), peak=peak,
                            facecam=spec.get("facecam"), streamer=spec.get("cam_key"), tag="", safety=spec.get("safety"), style=style)
    if voice:
        try:
            c = commentary.make(plain, {"credit": spec.get("credit"), "title": spec.get("title"), "hook": spec["hook"]}, out, cfg,
                                spec["lang"], spec.get("voice_wish", ""), spec["hook"])
            spec["said"] = [x["text"] for x in c.get("lines") or []]
        except Exception as e:
            print(f"[create] commentator failed: {str(e)[:300]}")
            warn.append("The commentator didn't work this time, so this version has no voice. Press “Add commentator” to try again.")
            spec["settings"] = dict(s, voice=False)
            return edit_clip(cfg, spec, raw, out, folder, prefix)[0], warn
    spec["shown_layout"] = layout
    spec["cover_ms"] = getattr(edit.render, "cover_ms", 500)
    return round(duration(str(out)), 1), warn


def version_of(spec, v, url, thumb, name, seconds, note, warn):
    return {"v": v, "url": url, "thumb": thumb, "file": name, "seconds": seconds, "note": note, "hook": spec["hook"], "warn": warn,
            "spec": {k: x for k, x in spec.items() if k != "words"}, "at": int(time.time())}


def step_make(store, p, cfg, data):
    from .edit import probe
    from .make import download_section
    from . import safety
    folder, pid, a = WORK / p["id"], p["id"], data.get("answers") or {}
    folder.mkdir(parents=True, exist_ok=True)
    remember_choices(store, data)
    ref, given = video_key((p.get("start") or {}).get("url")), video_key((data.get("source") or {}).get("url"))
    if ref and ref == given and not (data.get("source") or {}).get("own"):
        raise CantOpen("That is the same video you pasted for its style. Reposting it gets accounts limited. Give me the full "
                       "original video, or say that it is your own.")
    src = open_source(store, p, cfg, data, folder)
    n = min(max(int(a.get("count") or 3), 1), 5)
    lo, hi = LENGTHS.get(a.get("length"), LENGTHS["medium"])
    lang = a.get("lang") or (data.get("idea") or {}).get("lang") or "sr"
    # two spare moments: some are left out later (casino on screen, not safe to post)
    moments, offset = find_moments(store, p, cfg, data, src, n, lo, hi, lang, folder)
    kind = classify(cfg, src, p) if not src["own"] else {"category": "creator", "gambling": False}
    base = max([c["n"] for c in p.get("clips") or []] or [0])
    made, skipped = [], []
    total = min(n, len(moments))
    for m in moments:
        k = len(made)
        if k >= n:
            break
        num, pct = base + k + 1, 36 + int(58 * k / total)
        store.say(f"Making clip {k + 1} of {total}: cutting and writing subtitles", pct)
        try:
            t0 = max(offset + m["start"] - MARGIN, 0)
            t1 = min(offset + m["end"] + MARGIN, src["seconds"])
            raw = folder / f"cr_{pid}_c{num}_raw.mp4"
            if src.get("file"):
                cut(src["file"], t0, t1, raw)
            else:
                piece = download_section(src["url"], t0, t1, folder / f"piece{num}.mp4")
                cut(piece, 0, probe(piece)[2], raw)
            w, h, raw_len = probe(raw)
            words, spoken = hear(raw, cfg, src.get("credit") or "")
            note = ""
            if spoken != lang and words and a.get("captions") != "off" and a.get("translate", True):
                try:
                    words, spoken = translate(cfg, words, lang), lang
                    note = "subtitles translated"
                except Exception as e:
                    print(f"[create] translation: {e}")
            i0 = min(max(offset + m["start"] - t0, 0), max(raw_len - 4, 0))
            i1 = min(i0 + m["end"] - m["start"], raw_len)
            i0, i1 = snap(words, i0, i1, raw_len)
            texts = {x: str(m.get(x) or "") for x in ("hook", "title", "caption", "comment", "backstory", "question")}
            chk, fixed = {}, {}
            if spoken in ("sr", "en"):
                words, fixed, chk = captions.proofread(words, spoken, cfg, f"{src['title']} {src.get('credit') or ''}",
                                                       texts if spoken == lang else {})
            if spoken != lang:
                fixed = captions.proofread([], lang, cfg, src["title"], texts)[1]
            texts.update(fixed)
            if a.get("hook") and k == 0 and not any(str(x.get("hook", "")).strip().lower() == a["hook"].strip().lower() for x in moments):
                texts["hook"] = a["hook"]
            safe = safety.check(raw, raw_len, cfg) if switch("clip_safety") else None
            if m.get("gambling") is True or (safe and safe["skip"]):
                skipped.append(f"“{texts['hook']}” left out: {(safe or {}).get('why') if safe and safe['skip'] else 'mostly casino or betting'}")
                continue
            st = src.get("streamer") or {}
            settings = {x: a.get(x) for x in ("captions", "layout", "voice", "extras")}
            settings["teaser"] = bool(a.get("teaser", False))
            spec = dict(texts, **{"in": round(i0, 2), "out": round(i1, 2), "words": [[round(x[0], 2), round(x[1], 2), x[2]] for x in words],
                                  "peak": round(offset + m["peak"] - t0, 2) if m.get("peak") else None, "lang": lang,
                                  "options": [str(x)[:18] for x in m.get("options") or []][:2], "settings": settings,
                                  "credit": "" if src["own"] else src.get("credit") or "", "safety": safe,
                                  "facecam": st.get("facecam"), "cam_key": st.get("name"), "raw_len": round(raw_len, 2),
                                  "voice_wish": wishes(data)[:600]})
            store.say(f"Making clip {k + 1} of {total}: editing{' and recording the commentator' if settings['voice'] else ''}", pct + 8)
            out = folder / f"cr_{pid}_c{num}_v1.mp4"
            secs, warn = edit_clip(cfg, spec, raw, out, folder, f"c{num}")
            if note:
                warn = [*warn, "People speak another language here, so the subtitles are translated. Check them once."]
            thumb = make_thumb(out, spec.get("cover_ms", 800))
            links = upload(out, raw, *([thumb] if thumb else []))
            clip = {"n": num, "path": "footage", "make": "clips", "lang": lang, "own": src["own"], "why": str(m.get("why") or "")[:200],
                    "words": spec["words"], "title": spec["title"], "caption": spec["caption"], "comment": spec["comment"],
                    "tags": tags_of(m) or st.get("tags") or "", "credit": spec["credit"], "small": min(w, h) < 480,
                    "category": kind["category"], "gambling": kind["gambling"], "voice": bool(spec["settings"].get("voice")),
                    "ai": bool(spec["settings"].get("voice")), "check": {x: chk.get(x) for x in ("ai", "fixed", "dropped")},
                    "versions": [version_of(spec, 1, links[0], links[2] if thumb else None, out.name, secs, "First version", warn)]}
            clip["accounts"] = fit(cfg, dict(clip, seconds=secs))
            store.save(clip=clip)
            made.append(clip)
        except (CantOpen, SystemExit):
            raise
        except Exception as e:                    # one bad clip must not lose the others
            traceback.print_exc()
            skipped.append(f"Clip {k + 1} didn't work: {plain(e)}")
            log_error("create", f"{pid} clip {num}: {str(e)[:300]}")
    notes = [x for x in [src.get("note"), *skipped] if x]
    store.save(set={"notes": notes, "settings": {x: data.get(x) for x in ("idea", "answers", "make", "path", "source")}})
    if not made:
        raise CantOpen("No clip came out. " + " ".join(skipped)[:300])
    suggest(store, cfg, made)


def video_key(url):
    """The same video behind different links (watch?v=, shorts/, youtu.be) gives the same key."""
    url = str(url or "").strip()
    m = re.search(r"(?:v=|shorts/|youtu\.be/|live/|embed/)([\w-]{11})", url)
    return m.group(1) if m else re.sub(r"^https?://(www\.|m\.|vm\.)?", "", url.split("?")[0].rstrip("/")).lower()


def snap(words, a, b, total):
    """Move the cut to the edge of a word, so nobody is cut off in the middle of one."""
    for s, e, _ in words:
        if s < a < e:
            a = max(s - 0.08, 0)
        if s < b < e:
            b = min(e + 0.15, total)
    return a, b


def classify(cfg, src, p):
    """What kind of footage this is (for the owner's account rules)."""
    if src.get("streamer"):
        return {"category": "streamer", "gambling": False}
    b = p.get("brief") or {}
    try:
        d = ask(cfg, f"""What kind of footage is this? Title: "{src['title']}", channel: "{src.get('by')}", link: {src.get('url') or 'uploaded file'}.
The owner searched footage like: {b.get('source', {}).get('guess') or '-'} (kind: {b.get('category')}).
Kinds: streamer, reality (reality TV like Zadruga, Elita), pinkove_zvezde, film_series (film or TV series), owned_cartoon (cartoon someone
still owns), old_cartoon (public domain), sports, music, creator (someone's own video), news, meme, other.
Return ONLY JSON: {{"category": "...", "gambling": true if it is mainly casino or betting}}""", 500)
        if d.get("category") in rules.FOOTAGE:
            return {"category": d["category"], "gambling": bool(d.get("gambling"))}
    except Exception as e:
        print(f"[create] classify: {e}")
    return {"category": b.get("category") if b.get("category") in rules.FOOTAGE else "other", "gambling": bool(b.get("gambling"))}


# ── step: change ───────────────────────────────────────────────────────

CHANGE = """The owner looks at a finished short clip and wants a change. Work out the new settings.
HE SAYS: {text}

THE CLIP NOW: {now}
The kept footage is {raw:.1f} seconds long (0 = its start); the clip uses {a:.1f} to {b:.1f}. Words with their times:
{words}
Language of hook, title and caption: {lang}.

Change only what he asks for. Rules: 6 to 90 seconds long; cut at the edge of a sentence; hook max 7 words; honest texts;
Serbian in latinica. If something can't be done with this footage or these settings, do the closest thing and say so.
Meaning of "layout": "wide" = the WHOLE picture is visible, blurred edges above and below; "full" = the picture fills the screen and its
sides are cut off; "auto" = face on top and game below, or it follows the person.
Return ONLY JSON with the fields that change (leave out the rest):
{{"in": seconds, "out": seconds, "hook": "", "title": "", "caption": "", "captions": "karaoke|classic|off", "layout": "auto|full|wide",
 "voice": true/false (our commentator), "voice_wish": "what the commentator should do differently",
 "extras": [the full new list, from "zoom","progress","loop","backstory","question"], "teaser": true/false (best second first),
 "reply": "one short plain ENGLISH sentence: what you changed"}}"""


def fix_lines(words, lines):
    """His corrected subtitles: [{"a": first word, "b": last word, "text"}] replace those words at the same time."""
    out, last = [], 0
    for ln in sorted((x for x in lines if isinstance(x, dict)), key=lambda x: int(x.get("a", 0))):
        a, b = int(ln.get("a", 0)), int(ln.get("b", -1))
        if a < last or b < a or b >= len(words):
            continue
        out += words[last:a]
        ws, t0, t1 = str(ln.get("text") or "").split(), words[a][0], words[b][1]
        if len(ws) == b - a + 1:                       # same number of words: every word keeps its own time
            out += [[w[0], w[1], " " + n] for w, n in zip(words[a:b + 1], ws)]
        elif ws:
            total, t = sum(len(w) + 1 for w in ws), t0
            for w in ws:
                d = (t1 - t0) * (len(w) + 1) / total
                out.append([round(t, 2), round(t + d, 2), " " + w])
                t += d
        last = b + 1
    return out + words[last:]


def step_change(store, p, cfg, data):
    n = int(data["clip"])
    clip = next((c for c in p.get("clips") or [] if c["n"] == n), None)
    if not clip:
        raise CantOpen("This clip isn't there any more.")
    old = next((v for v in clip["versions"] if v["v"] == int(data.get("v") or 0)), clip["versions"][-1])
    text, exact = str(data.get("text") or "").strip(), data.get("set") or {}
    folder = WORK / p["id"]
    folder.mkdir(parents=True, exist_ok=True)
    if clip["path"] == "original":
        return change_original(store, p, cfg, clip, old, text, folder)
    spec = json.loads(json.dumps(dict(old["spec"], words=clip["words"])))
    reply = "Changed as you asked"
    if text:
        store.say("AI is working out your change", 15)
        now = {k: spec.get(k) for k in ("hook", "title", "caption", "backstory")}
        d = ask(cfg, CHANGE.format(text=text, now=json.dumps(dict(now, **spec["settings"]), ensure_ascii=False), raw=spec["raw_len"],
                                   a=spec["in"], b=spec["out"], lang="Serbian latinica" if spec["lang"] == "sr" else "English",
                                   words=" ".join(f"{w[0]:.1f}:{w[2].strip()}" for w in spec["words"])[:9000] or "(nobody talks)"), 2500)
        reply = str(d.pop("reply", "") or reply)[:240]
        exact = {**d, **exact}
    if isinstance(exact.get("lines"), list):
        spec["words"] = latin(fix_lines(spec["words"], exact["lines"]), spec["lang"])
        reply = "Subtitles corrected"
    for k in ("in", "out"):
        if isinstance(exact.get(k), (int, float)):
            spec[k] = round(min(max(float(exact[k]), 0), spec["raw_len"]), 2)
    if spec["out"] - spec["in"] < 5:
        spec["in"], spec["out"] = old["spec"]["in"], old["spec"]["out"]
        reply += " (the length stayed: it would have been too short)"
    spec["in"], spec["out"] = snap([tuple(w) for w in spec["words"]], spec["in"], spec["out"], spec["raw_len"])
    s = spec["settings"]
    if exact.get("captions") in ("karaoke", "classic", "off"):
        s["captions"] = exact["captions"]
    if exact.get("layout") in ("auto", "full", "wide"):
        s["layout"] = exact["layout"]
        if exact["layout"] == "full" and spec.get("safety"):
            spec["safety"]["frame"] = "vertical"
    for k in ("voice", "teaser"):
        if isinstance(exact.get(k), bool):
            s[k] = exact[k]
    if isinstance(exact.get("extras"), list):
        s["extras"] = [x for x in exact["extras"] if x in ("zoom", "progress", "loop", "backstory", "question")]
    if exact.get("voice_wish"):
        spec["voice_wish"] = f"{exact['voice_wish']}\n{spec.get('voice_wish', '')}"[:800]
    new = {k: latin(str(exact[k]), spec["lang"]) for k in ("hook", "title", "caption") if str(exact.get(k) or "").strip()}
    if new:
        new = captions.proofread([], spec["lang"], cfg, spec.get("title", ""), new)[1] if text else new
        spec.update(new)
    store.say(f"Making the new version{' with the commentator' if s.get('voice') else ''}", 40)
    raw = download(f"cr_{p['id']}_c{n}_raw.mp4", folder)
    v = max(x["v"] for x in clip["versions"]) + 1
    out = folder / f"cr_{p['id']}_c{n}_v{v}.mp4"
    secs, warn = edit_clip(cfg, spec, raw, out, folder)
    thumb = make_thumb(out, spec.get("cover_ms", 800))
    links = upload(out, *([thumb] if thumb else []))
    voice = bool(spec["settings"].get("voice"))
    body = {"n": n, "voice": voice, "ai": voice, "words": spec["words"], "title": spec["title"], "caption": spec["caption"],
            "versions": clip["versions"] + [version_of(spec, v, links[0], links[1] if thumb else None, out.name, secs, reply, warn)]}
    body["accounts"] = fit(cfg, dict(clip, **body, seconds=secs), clip.get("accounts"))
    store.save(clip=body)


def change_original(store, p, cfg, clip, old, text, folder):
    if clip["make"] == "dub":
        raise CantOpen("A cartoon dub can't be changed afterwards. Start a new one and tell me what should be different.")
    s = old["script"]
    store.say("AI is changing the text", 15)
    d = ask(cfg, f"""The owner watched his short video and wants a change. HE SAYS: {text}
THE VIDEO TEXT (JSON): {json.dumps({k: v for k, v in s.items() if k not in ('make', 'lang')}, ensure_ascii=False)}
Language on the video: {'Serbian latinica, natural spoken' if s['lang'] == 'sr' else 'English'}.
{HOUSE}
Change only what he asks for and keep every other word and every picture description EXACTLY the same. Same JSON shape.
Return ONLY JSON: {{"script": {{...}}, "reply": "one short plain ENGLISH sentence: what you changed"}}""", 7000)
    new = tidy_script(dict(s, **(d.get("script") or {})), s["make"])
    new.update(make=s["make"], lang=s["lang"])
    pics = [x["picture"] for x in new.get("scenes") or []]
    new = latin(captions.proofread_json({k: v for k, v in new.items() if k != "scenes"}, cfg, s["lang"]) | (
        {"scenes": [{"text": captions.proofread_text(x["text"], s["lang"], cfg), "picture": x["picture"]} for x in new["scenes"]]}
        if pics else {}), s["lang"])
    reuse, keep = {}, {}
    before = {x["picture"]: str(i) for i, x in enumerate(s.get("scenes") or [])}
    for i, pic in enumerate(pics):                # pictures whose description didn't change stay the same
        name = (old.get("pics") or {}).get(before.get(pic, ""))
        if name:
            try:
                reuse[i], keep[str(i)] = download(name, folder), name
            except CantOpen:
                pass
    store.say("Making the new version", 40)
    save_original(store, p, cfg, clip["n"], new, folder, str(d.get("reply") or "Changed as you asked")[:240], reuse, keep)


# ── which account ──────────────────────────────────────────────────────

def fit(cfg, clip, old=None):
    """The platform check of one clip for every account."""
    best = {x["id"]: x for x in old or [] if x.get("pick")}
    out = []
    for t in rules.targets(cfg).values():
        r = rules.check(clip, t, cfg)
        out.append({"id": t["id"], "name": t["name"], "platform": t["platform"], "paused": t["paused"], "times": t["times"],
                    "hours": t["hours"], **r, **({"pick": best[t["id"]]["pick"]} if t["id"] in best and r["level"] != "blocked" else {})})
    return out


def suggest(store, cfg, clips):
    """The AI says which clip belongs where; the owner decides."""
    store.say("Choosing the best account for each clip", 96)
    ts = rules.targets(cfg)
    try:
        d = ask(cfg, f"""Which account fits each finished short video best? Different clips may go to different accounts; the same clip should
normally go to one account only. Prefer an account whose viewers and topic match. Skip accounts marked no.
ACCOUNTS: {json.dumps([{'id': t['id'], 'name': t['name'], 'about': t['about'], 'language': t['lang'], 'paused': t['paused']} for t in ts.values()], ensure_ascii=False)}
CLIPS: {json.dumps([{'clip': c['n'], 'kind': c['make'], 'language': c['lang'], 'hook': c['versions'][-1]['hook'], 'title': c['title'],
                     'about': c.get('why', ''), 'no': [a['id'] for a in c['accounts'] if a['level'] == 'blocked']} for c in clips], ensure_ascii=False)}
Return ONLY JSON: {{"clips": [{{"clip": 1, "accounts": [{{"id": "best account id", "why": "max 10 plain English words"}}]}}]}}
(1 account per clip, a second one only if it is really a good fit too)""", 2500)
        picks = {int(x["clip"]): x.get("accounts") or [] for x in d.get("clips") or []}
    except Exception as e:
        print(f"[create] suggestion: {e}")
        picks = {}
    for c in clips:
        ok = {a["id"]: a for a in c["accounts"] if a["level"] != "blocked"}
        got = [x for x in picks.get(c["n"], []) if x.get("id") in ok][:2]
        if not got and ok:                       # AI down: same language, active, best check
            a = min(ok.values(), key=lambda a: (ts[a["id"]]["lang"] != c["lang"], a["paused"], rules.LEVELS.index(a["level"])))
            got = [{"id": a["id"], "why": "Same language and an active account"}]
        for x in got:
            ok[x["id"]]["pick"] = str(x.get("why") or "Best fit")[:90]
        store.save(clip={"n": c["n"], "accounts": c["accounts"]})


# ── step: post ─────────────────────────────────────────────────────────

def step_post(store, p, cfg, data):
    dry = os.environ.get("DRY_RUN") == "1"         # test: go through every planned post, post nothing, change nothing
    due = [x for x in p.get("posts") or [] if x["status"] == "planned" and (dry or x["at"] <= time.time() + 90)]
    print(f"[create] {len(due)} posts due")
    for x in due:
        if not dry and not store.claim(x["key"]):
            continue                             # another run has it, or he took it back
        try:
            if time.time() - x["at"] > 6 * 3600:
                raise CantOpen("The planned time passed without posting (more than 6 hours late). Post it again if you still want it.")
            link = post_one(p, cfg, x, dry)
            if not dry:
                store.save(post={"key": x["key"], "status": "posted", "link": link, "done": int(time.time())})
        except Exception as e:
            traceback.print_exc()
            why = plain(e)
            if dry:
                continue
            store.save(post={"key": x["key"], "status": "failed", "error": why, "done": int(time.time())})
            log_error("create/post", f"{p.get('name')} → {x['target']}: {why}")
            from .common import alert
            alert(f"create/{x['key']}", "A video from Create didn't post", f"{p.get('name')}: {why}",
                  link=f"https://tralesmile.github.io/geTeAKlips/app.html#create&{p['id']}")


def post_one(p, cfg, x, dry=False):
    """Post one clip version to one account. Returns the link (or "")."""
    import uuid
    from . import direct, post
    t = rules.targets(cfg).get(x["target"])
    clip = next((c for c in p.get("clips") or [] if c["n"] == x["clip"]), None)
    ver = next((v for v in (clip or {}).get("versions") or [] if v["v"] == x["v"]), None)
    if not t or not ver:
        raise CantOpen("The clip or the account isn't there any more.")
    if not switch("posting") and not dry:
        raise CantOpen("Posting is switched off in Control. Switch it on and post again.")
    voice = bool(((ver.get("spec") or {}).get("settings") or {}).get("voice")) if clip["path"] == "footage" else True
    chk = rules.check(dict(clip, voice=voice, seconds=ver["seconds"]), t, cfg)      # the rules again, on the bot's side
    if chk["level"] == "blocked":
        raise CantOpen(chk["reasons"][0]["text"])
    plat, slot = t["platform"], t["slot"]
    until = ((post.load_turns().get(slot) or {}).get("blocked") or {}).get(plat, 0)
    if until > time.time():
        raise CantOpen(f"{t['name']} is blocked by {plat} until {time.strftime('%d %b', time.gmtime(until))}. Choose another account.")
    WORK.mkdir(exist_ok=True)
    file = download(ver["file"], WORK)
    title = x.get("title") or clip["title"] or ver["hook"]
    meta = {"streamer": "create", "title": title, "hook": ver["hook"] or title, "caption": x.get("caption") or clip["caption"],
            "credit": clip.get("credit") or "", "tags": clip.get("tags") or "", "comment": clip.get("comment") or "👇",
            "category": "24", "ai_generated": bool(voice or clip.get("ai")), "media_type": "REELS", "layout": clip["make"],
            "cover_ms": (ver.get("spec") or {}).get("cover_ms", 900)}
    if dry:
        print(f"[create] TEST: would post {file.name} to {t['name']}: {post.build_fields(meta, cfg, [plat], t['user'])}")
        return ""
    done = {}
    acct = {"upload_user": t["user"], "platforms": [plat]}
    for s in [slot, *t["slots"]]:                 # an account connected in Clip Studio posts directly
        if direct.target(cfg, s, plat):
            done, _ = post.post_direct(s, acct, cfg, file.name, meta, [plat])
            break
    if done:
        resp, final = post.FakeResp({"success": True, "results": {plat: {"success": True, "url": done[plat]}}}), ""
        link = done[plat]
    else:
        post.DIRECT_IDS.clear()
        with open(file, "rb") as f:
            resp = requests.post("https://api.upload-post.com/api/upload", headers={
                "Authorization": f"Apikey {os.environ['UPLOAD_POST_API_KEY']}",
                "Idempotency-Key": str(uuid.uuid5(uuid.NAMESPACE_URL, f"create {p['id']} {x['key']}"))},
                data=post.build_fields(meta, cfg, [plat], t["user"]), files={"video": (file.name, f, "video/mp4")}, timeout=900)
        print(f"[create] {t['id']}:", resp.status_code, resp.text[:800])
        if resp.status_code >= 300 or post.all_failed(resp):
            raise CantOpen("YouTube's daily upload limit of Upload-Post is used up. Try again after 09:00."
                           if "daily upload limit" in resp.text else f"{t['name']} did not take the video: {short(resp.text)}")
        final = post.wait_for_links(resp, 1, 420)
        bad = post.platform_failures(final)
        if bad:
            if bad[0][3]:
                turns = post.load_turns()
                turns.setdefault(slot, {}).setdefault("blocked", {})[plat] = bad[0][3]
                post.save_turns(turns)
            raise CantOpen(f"{t['name']} did not take the video: {str(bad[0][2] or bad[0][1])[:180]}")
        link = next(iter(post.post_links(final).values()), "")
    s = (ver.get("spec") or {}).get("settings") or {}
    post.log_post(file.name, meta, resp, [plat], slot, t["user"], {plat: link} if link else None,
                  extra={"create": {"file": file.name, "project": p["id"], "make": clip["make"], "lang": clip["lang"], "voice": voice,
                                    "captions": s.get("captions"), "layout": s.get("layout"), "seconds": ver["seconds"]}})
    return link


# ── run ────────────────────────────────────────────────────────────────

def short(text):
    m = re.search(r'"(?:error|message)"\s*:\s*"([^"]{4,200})', text or "")
    return m.group(1) if m else " ".join((text or "").split())[:150]


def plain(e):
    """An error in words the owner can use."""
    s = str(e)
    if isinstance(e, CantOpen):
        return s
    if "quota" in s.lower() or "429" in s or "out of" in s.lower() and "key" in s.lower():
        return "The free AI limit is used up for now. It refills every morning around 09:00; press Try again later."
    if "all AI providers failed" in s or "could not watch" in s:
        return "The AI didn't answer. Press Try again in a few minutes."
    if "no picture for" in s:
        return "The free picture maker is busy or used up for today. Press Try again later."
    if "timed out" in s:
        return "A step took too long and was stopped. Press Try again, or give a shorter part."
    return f"Something went wrong: {s[:160]}"


def tell(p, title, text):
    """Phone message when a longer job is done (switch `alerts`)."""
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic or not switch("alerts"):
        return
    try:
        requests.post("https://ntfy.sh/", timeout=15, json={"topic": topic, "title": title, "message": text[:300], "tags": ["clapper"],
                      "priority": 3, "click": f"https://tralesmile.github.io/geTeAKlips/app.html#create&{p['id']}"})
    except requests.RequestException:
        pass


STEPS = {"start": step_start, "script": step_script, "make": step_make, "render": step_render,
         "change": step_change, "post": step_post}


def crashed(pid):
    """Last step of the workflow when it failed or was stopped: free the project with a clear message."""
    store, step = Store(pid), os.environ.get("STEP", "")
    p = store.get()
    if step == "post":                           # better to say "look yourself" than to post twice
        for x in p.get("posts") or []:
            if x["status"] == "posting":
                store.save(post={"key": x["key"], "status": "failed", "done": int(time.time()),
                                 "error": "The job stopped in the middle. Check the account before you post it again."})
    elif (p.get("busy") or {}).get("step") == step:
        store.save(set={"busy": None, "error": {"text": "The job was stopped before it finished. Press Try again.",
                                                "step": step, "at": int(time.time())}})


def main():
    pid, step = sys.argv[1], sys.argv[2]
    if step == "crashed":
        return crashed(pid)
    if not re.fullmatch(r"[a-z0-9]{6,20}", pid) or step not in STEPS:
        raise SystemExit("usage: python -m clipper.create <project> <step>")
    os.environ["CREATE_STEP"] = step
    os.environ["GEMINI_TIMEOUT"] = "70"
    os.environ["GEMINI_NO_WAIT"] = "1"           # he is waiting: skip busy keys at once, there are many
    cfg, store = load_config(), Store(pid)
    p = store.get()
    if step == "post":
        return step_post(store, p, cfg, {})
    job = p.get("job") or {}
    if job.get("step") != step:
        raise SystemExit(f"the project waits for '{job.get('step')}', not '{step}'")
    store.job_at = job.get("at")
    WORK.mkdir(exist_ok=True)
    if not switch("create"):
        store.save(set={"busy": None, "error": {"text": "The Create page is switched off in Control.", "at": int(time.time())}})
        return
    from . import llm, watch
    llm.GEMINI_MODELS[:] = watch.MODELS                       # the quick model first in every helper (commentator, dub ...)
    cfg["llm"] = dict(cfg.get("llm") or {}, gemini_models=list(watch.MODELS))
    from .watch import studio_keys
    studio_keys(cfg)
    try:
        STEPS[step](store, p, cfg, job.get("data") or {})
        done = store.save(set={"busy": None, "error": None})
        if step in ("make", "render"):
            n = len(done.get("clips") or [])
            tell(p, "🎬 Your video is ready", f"{done.get('name')}: {n} preview{'s' if n != 1 else ''} to watch in Create.")
    except SystemExit:
        raise
    except Exception as e:
        traceback.print_exc()
        why = plain(e)
        store.save(set={"busy": None, "error": {"text": why, "step": step, "at": int(time.time())}})
        if not isinstance(e, CantOpen):
            log_error("create", f"{step}: {str(e)[:350]}")
        if step in ("make", "render"):
            tell(p, "Create needs you", f"{p.get('name')}: {why}")


if __name__ == "__main__":
    main()
