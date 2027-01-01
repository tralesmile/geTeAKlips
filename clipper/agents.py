"""The AI agent team: an orchestrator plus specialists, all on free Gemini, shown in Clip Studio → Agents.

Daily order (config.yaml → agents.schedule, Skopje time, before posting starts):
  reporter → orchestrator/plan → ops → analyst → creator → designer → checker → worker → (Claude Director)
  → orchestrator/brief (daily brief to the phone).
Jobs run one after another inside one workflow (agents.yml, one run at a time), so they never overlap.

Every agent first reads the team's memory (clipper/learning.py). New suggestions wait as "checking" until the
Checker has compared them with the facts; only then the owner sees them.

Agents only SUGGEST changes ("proposals"). The owner approves or rejects them in Clip Studio
(studio.json → agents.decisions). The Worker then applies approved settings changes (only a safe
list of keys) and hands approved code work to the Claude Director (a Claude scheduled task).

Files (state/agents/): status.json (who is working on what), log.json (activity), latest.json
(newest output per agent), days/<date>.json (all outputs of a day), plan.json, brief.json,
proposals.json, ideas.json, digest.json (clipper/digest.py).

  python -m clipper.agents due                 run every job that is due now (the workflow does this)
  python -m clipper.agents run <agent> [job]   run one agent now
  python -m clipper.agents report <agent> --state working|done|failed --task ".." --summary ".."
                                               used by the Claude agents to show their work
  python -m clipper.agents propose <agent> --kind settings|build|idea --title ".." --why ".." [--patch '{..}']
  python -m clipper.agents done <proposal id> --summary ".."   Claude finished an approved build
"""
import argparse
import copy
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from . import digest as digest_mod
from . import learning
from .common import ROOT, SWITCH_DEFAULTS, alert, load_config, log_error, switch
from .llm import LLMError, complete

TZ = ZoneInfo("Europe/Skopje")
DIR = ROOT / "state" / "agents"
DAYS_KEPT = 14
APP = "https://tralesmile.github.io/geTeAKlips/app.html#agents"

RULES = """Owner: tralesmile, Skopje (North Macedonia). Not a programmer, reads on his phone: write short, plain,
concrete English (content ideas may be in Serbian latinica for Balkan accounts). Budget: free first.
The system: GitHub Actions bot that clips streamers (Kick/Twitch/YouTube), makes memes, cartoons, quizzes,
reality clips and football tips, and posts to TikTok, Instagram and YouTube; managed in the Clip Studio website.
Hard rules (never suggest breaking them): no TikTok browser automation or tricks around platform rules;
no reality-show footage outside yugoslovenko, the reality YouTube channel and MaliGangster (Pinkove Zvezde);
never delete queued clips; no secrets in text; nothing that costs money without saying so.
Changes to accounts, posting times, platforms, streamers or caption style are only PROPOSALS for the owner.
Base every claim on the numbers given; say when data is thin. Never invent numbers."""


# ---------------------------------------------------------------- files

def jload(name, default):
    try:
        return json.loads((DIR / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def jsave(name, data):
    p = DIR / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


def local_now():
    return datetime.now(TZ)


def today():
    return local_now().strftime("%Y-%m-%d")


def team(cfg):
    return {a["id"]: a for a in (cfg.get("agents") or {}).get("team") or []}


_live_off = False


def live(agent, **fields):
    """Tell the live board (Clip Studio API) what this agent is doing right now. Never blocks a job:
    short timeout, errors ignored, and after one failure it stays quiet for the rest of the run."""
    global _live_off
    secret = os.environ.get("CS_SECRET", "")
    if _live_off or not secret:
        return
    try:
        from .direct import api_url
        r = requests.post(f"{api_url()}/bot/live", headers={"X-Bot-Secret": secret}, timeout=4,
                          json=dict(fields, agent=agent))
        if not getattr(live, "said", False):          # one line in the run log: is the live board reachable?
            live.said = True
            print(f"[agents] live board: {r.status_code} {r.text[:60]}")
    except Exception as e:
        print(f"[agents] live board unreachable, page shows saved status only: {type(e).__name__}")
        _live_off = True


def log(agent, kind, text):
    live(agent, line=str(text)[:300], kind=kind)
    items = jload("log.json", [])
    items.append({"at": int(time.time()), "agent": agent, "kind": kind, "text": str(text)[:400]})
    jsave("log.json", items[-300:])


def set_status(agent, state, task="", summary=None, job=None):
    st = jload("status.json", {"agents": {}})
    a = st["agents"].setdefault(agent, {"runs": 0})
    t = int(time.time())
    a["state"] = state
    if task:
        a["task"] = task[:240]
    if job:
        a["job"] = job
    if state == "working":
        a["started_at"] = t
        st["current"] = agent
    else:
        a["finished_at"] = t
        if state == "done":
            a["runs"] = a.get("runs", 0) + 1
            a["last_ok"] = t
        if st.get("current") == agent:
            st["current"] = None
    if summary is not None:
        a["summary"] = summary[:600]
    st["updated"] = t
    jsave("status.json", st)
    live(agent, state=state, task=a.get("task", ""), job=a.get("job"), summary=a.get("summary", ""),
         **({"step": "Getting ready", "pct": 5} if state == "working" else {}))


def push(message):
    """Commit state/agents (+ studio.json) and push, with the same retry loop as the workflows.
    Only inside GitHub Actions or with AGENTS_PUSH=1, so local tests never push."""
    if not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("AGENTS_PUSH") == "1"):
        return
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, timeout=120)
    git("add", "state/agents", "state/history", "studio.json", "state/errors.json")
    if git("diff", "--cached", "--quiet").returncode == 0:
        return
    git("commit", "-m", message)
    for i in range(5):
        if git("pull", "--rebase", "--autostash", "-X", "theirs").returncode == 0 and git("push").returncode == 0:
            return
        git("rebase", "--abort")
        time.sleep(5 * (i + 1))
    print("[agents] push failed (the workflow's last step saves everything anyway)", file=sys.stderr)


# ---------------------------------------------------------------- AI

def load_studio_keys(cfg):
    """Gemini keys saved in the Clip Studio app (Cloudflare) → env for llm.py. Masked in logs."""
    if os.environ.get("GEMINI_STUDIO_KEYS"):
        return
    try:
        from .direct import api_url
        api, secret = api_url(), os.environ.get("CS_SECRET", "")
        if not (api and secret):
            return
        r = requests.get(f"{api}/bot/keys", headers={"X-Bot-Secret": secret}, timeout=20)
        keys = (r.json() or {}).get("gemini") or [] if r.ok else []
    except (requests.RequestException, ValueError):
        keys = []
    for k in keys:
        print(f"::add-mask::{k}")
    if keys:
        os.environ["GEMINI_STUDIO_KEYS"] = " ".join(keys)
        if (cfg.get("agents") or {}).get("prefer_studio_keys", True):
            os.environ["GEMINI_PREFER_STUDIO"] = "1"
    print(f"[agents] Clip Studio keys: {len(keys)}")


def ai_cfg(cfg):
    c = copy.deepcopy(cfg)
    models = (cfg.get("agents") or {}).get("models")
    if models:
        c.setdefault("llm", {})["gemini_models"] = models
    return c


def parse_json(text):
    t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    for opener, closer in (("{", "}"), ("[", "]")):
        a, b = t.find(opener), t.rfind(closer)
        if a != -1 and b > a:
            try:
                return json.loads(t[a:b + 1])
            except ValueError:
                continue
    raise ValueError("no JSON in reply")


def ask(cfg, agent, task, context, schema, images=None, search=0):
    me = team(cfg).get(agent, {})
    prompt = (f"You are {me.get('name', agent)}, one agent in an AI team. Your role: {me.get('role', '')}\n"
              f"{RULES}\n\nWHAT THE TEAM LEARNED (respect this, don't suggest rejected things again):\n"
              f"{learning.memory_text() or '- nothing yet'}\n\n"
              f"TODAY'S TASK FROM THE ORCHESTRATOR: {task}\n\nCONTEXT:\n{context}\n\n"
              f"Reply with ONLY one JSON object, no markdown, in this shape:\n{schema}")
    last = None
    for attempt in range(2):
        live(agent, step="Thinking with AI" + (" (2nd try)" if attempt else ""), pct=45 if not attempt else 60)
        try:
            return parse_json(complete(ai_cfg(cfg), prompt, max_tokens=6000, search=search, images=images))
        except ValueError as e:
            last = e
            prompt += "\n\nYour last reply was not valid JSON. Reply with the JSON object only."
        except LLMError as e:
            if search:                       # free Gemini often blocks web search: try without it
                search = 0
                last = e
                continue
            raise
    raise LLMError(f"{agent}: {last}")


def J(x, limit=9000):
    s = json.dumps(x, ensure_ascii=False)
    return s if len(s) <= limit else s[:limit] + "…(cut)"


PROPOSAL_SCHEMA = ('"proposals": [{"kind": "settings|build|idea", "title": "short", "why": "evidence in one '
                   'sentence", "patch": {only for kind settings, see below}, "measure": {"metric": '
                   '"median_views|views|errors|none", "on": ["slot, streamer or error source it should move"]}}]')
PATCH_HELP = ("A settings patch may only use: {\"profiles\": {\"<slot>\": {\"times\": [\"HH:MM\", ...], "
              "\"platforms\": [\"tiktok\"|\"instagram\"|\"youtube\"], \"paused\": true|false}}}, "
              "{\"streamers\": {\"<name>\": {\"paused\": true|false, \"queue_target\": 1-10}}} or "
              "{\"switches\": {\"<switch>\": true|false}}. Posting times must be HH:07 between 13:07 and 02:07. "
              "Code or new features = kind build (Claude builds it). Anything else = kind idea. "
              "Max 3 proposals, only with clear evidence; none is fine.")


# ---------------------------------------------------------------- shared context

def base_context(cfg, d, extra_keys=()):
    keep = ("totals", "accounts_7d", "accounts_prev_7d", "slots", "errors_24h", "followers") + tuple(extra_keys)
    plan = jload("plan.json", {})
    others = {k: (v or {}).get("summary") for k, v in jload(f"days/{today()}.json", {}).items()}
    growth = ""
    try:
        g = (ROOT / "GROWTH_PLAN.md").read_text(encoding="utf-8")
        i = g.find("## 3.")
        growth = g[i:i + 3500] if i != -1 else g[:3500]
    except OSError:
        pass
    return (f"Now: {local_now():%A %d %b %Y %H:%M} Skopje.\nToday's focus: {plan.get('focus', '-')}\n"
            f"Already built or changed lately (don't suggest these again): {J(recent_changes(), 3000)}\n"
            f"What the other agents found today: {J(others, 2500)}\n"
            f"Numbers (digest): {J({k: d.get(k) for k in keep}, 9000)}\n"
            f"Account strategy (GROWTH_PLAN.md excerpt):\n{growth}")


# ---------------------------------------------------------------- the agents

def orchestrator_plan(cfg, d, task):
    open_props = [p for p in jload("proposals.json", []) if p.get("status") in ("pending", "approved")]
    yesterday = jload("brief.json", {})
    roster = {k: v.get("role") for k, v in team(cfg).items() if v.get("engine") == "gemini" and k != "orchestrator"}
    ctx = (base_context(cfg, d, ("hours_7d", "streamers_7d")) +
           f"\nYesterday's brief: {J(yesterday, 2500)}\nOpen proposals: {J(open_props, 2000)}\nYour team: {J(roster)}")
    out = ask(cfg, "orchestrator", task, ctx,
              '{"focus": "one sentence: the most important goal today", "why": "one sentence", '
              '"tasks": {"ops": "...", "analyst": "...", "creator": "...", "designer": "..."}, '
              '"summary": "one line for the owner"}')
    out["date"] = today()
    jsave("plan.json", out)
    for a, t in (out.get("tasks") or {}).items():
        log("orchestrator", "handoff", f"→ {a}: {t}")
    return out


def failed_runs():
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY", "tralesmile/geTeAKlips")
    if not tok:
        return []
    since = (datetime.now(ZoneInfo("UTC")) - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        r = requests.get(f"https://api.github.com/repos/{repo}/actions/runs",
                         params={"per_page": 100, "created": f">={since}"},
                         headers={"Authorization": f"Bearer {tok}"}, timeout=30)
        runs = r.json().get("workflow_runs", [])
    except (requests.RequestException, ValueError):
        return []
    out = {}
    for w in runs:
        if w.get("conclusion") in ("failure", "timed_out"):
            o = out.setdefault(w["name"], {"failed": 0, "url": w["html_url"]})
            o["failed"] += 1
    total = {}
    for w in runs:
        total[w["name"]] = total.get(w["name"], 0) + 1
    return [{"job": k, "failed": v["failed"], "of": total.get(k), "url": v["url"]} for k, v in out.items()]


def ops(cfg, d, task):
    fails = failed_runs()
    empty = [n for n, s in d["slots"].items() if s.get("kind") == "clips" and not s.get("paused")
             and s.get("waiting_clips", 1) == 0]
    ctx = (base_context(cfg, d, ("queue_by_streamer",)) +
           f"\nFailed GitHub jobs in 24 h: {J(fails)}\nClip slots with nothing waiting: {empty}")
    out = ask(cfg, "ops", task, ctx,
              '{"health": "good|warning|bad", "summary": "one line", "issues": [{"title": "...", '
              '"cause": "likely cause", "fix": "what to do", "who": "bot|claude|owner"}], ' + PROPOSAL_SCHEMA + "}\n"
              + PATCH_HELP + " Code bugs for Claude = kind build.")
    out["failed_jobs"] = fails
    return out


def analyst(cfg, d, task):
    ctx = base_context(cfg, d, ("hours_7d", "streamers_7d", "hook_ab_7d", "top_posts_7d", "tipsterko", "radar",
                                "audience_notes", "followers", "audience"))
    return ask(cfg, "analyst", task, ctx,
               '{"summary": "one line", "wins": ["..."], "losses": ["..."], '
               '"audience": [{"account": "slot or account", "who": "who watches (country, age, taste) as far as '
               'the data shows", "they_like": "...", "avoid": "..."}], '
               '"best_hours": ["HH:00 ... why"], "findings": [{"finding": "...", "evidence": "numbers", '
               '"action": "..."}], ' + PROPOSAL_SCHEMA + "}\n" + PATCH_HELP)


def grower(cfg, d, task):
    """🌱 Grower (1 Jan 2027): what works right now, and how to do more of it (clipper/growth.py)."""
    from . import growth
    live("grower", step="Finding this week's winners", pct=20)
    g = growth.build(cfg)
    ctx = (base_context(cfg, d, ("streamers_7d", "hours_7d", "top_posts_7d", "audience_notes")) +
           f"\nPer account, last 14 days (median views) and its winners of the last 7 days (3x its median):\n"
           f"{J(g.get('slots'), 5000)}\nWhat beats or trails each account's median (groups of 3+ posts):\n"
           f"{J(g.get('patterns'), 3000)}\nAlready automatic: these winners are re-posted to sister accounts "
           f"and the clip picker is told what works. Suggest only the bigger moves that need the owner: more "
           f"clips of a winning streamer (queue_target), posting at hours that win, pausing what keeps losing.")
    out = ask(cfg, "grower", task, ctx,
              '{"summary": "one line", "working": [{"account": "...", "what": "...", "evidence": "numbers"}], '
              '"not_working": [{"account": "...", "what": "...", "evidence": "numbers"}], '
              '"do_more": ["concrete next step"], ' + PROPOSAL_SCHEMA + "}\n" + PATCH_HELP)
    out["winners_recycled"] = len(g.get("winners") or [])
    return out


def trends():
    out = {}
    for geo in ("RS", "MK", "HR", "US"):
        try:
            r = requests.get(f"https://trends.google.com/trending/rss?geo={geo}", timeout=20,
                             headers={"User-Agent": "Mozilla/5.0"})
            root = ET.fromstring(r.content)
            ns = {"ht": "https://trends.google.com/trending/rss"}
            out[geo] = [f"{i.findtext('title')} ({i.findtext('ht:approx_traffic', '', ns)})"
                        for i in root.iter("item")][:15]
        except (requests.RequestException, ET.ParseError):
            out[geo] = []
    return out


def real_clips(limit=14):
    """Clips that really exist (waiting in the queue), newest first, with what is said in them."""
    clips = sorted(((jload("../queue.json", {}) or {}).get("clips") or []), key=lambda c: -(c.get("made_at") or 0))
    return [{"clip": c["name"], "streamer": c.get("streamer"), "hook": c.get("hook"), "title": c.get("title"),
             "caption": (c.get("caption") or "")[:220], "said": (c.get("said") or "")[:500]} for c in clips[:limit]]


def names_real_person(cfg, text):
    """True when a text mentions one of our streamers (also in Serbian cases: Ljatifov, Miretu)."""
    stems = {re.sub(r"[^a-z]", "", s["name"].lower())[:5] for s in cfg.get("streamers") or []}
    words = re.findall(r"[a-zčćšžđ]+", str(text).lower())
    return any(w.startswith(st) for st in stems if len(st) >= 4 for w in words)


def keep_real_ideas(cfg, out, clips):
    """Code check before the Checker: hooks need a clip that exists, format ideas may not use real people."""
    known = {c["clip"]: c for c in clips}
    good, dropped = [], 0
    for h in out.get("hooks") or []:
        c = known.get(str(h.get("clip"))) if isinstance(h, dict) else None
        if c and h.get("better_hook"):
            good.append({"type": "hook", "clip": c["clip"], "account": c["streamer"], "format": "clip",
                         "title": c.get("title") or c.get("hook") or "", "hook": str(h["better_hook"])[:120],
                         "old_hook": c.get("hook"), "why": str(h.get("why", ""))[:240]})
        else:
            dropped += 1
    for f in out.get("formats") or []:
        if not isinstance(f, dict) or not f.get("title") or \
                names_real_person(cfg, " ".join(str(f.get(k, "")) for k in ("title", "hook", "script"))):
            dropped += 1
            continue
        good.append({"type": "format", **{k: str(f.get(k, ""))[:900] for k in
                                          ("account", "format", "title", "hook", "script", "why")}})
    return good, dropped


def creator(cfg, d, task):
    t, clips, bank = trends(), real_clips(), jload("ideas.json", [])
    ctx = (base_context(cfg, d, ("radar", "top_posts_7d")) + f"\nGoogle Trends today: {J(t, 3000)}"
           f"\nREAL CLIPS waiting to be posted (\"said\" = what is really said in them): {J(clips, 9000)}"
           f"\nIdeas already in the bank (don't repeat): {J([i.get('title') for i in bank[-40:]], 2000)}")
    out = ask(cfg, "creator", task, ctx,
              '{"summary": "one line", "trends": [{"trend": "...", "region": "RS|MK|HR|US", "fits_account": "slot", '
              '"how": "how we could use it today"}], '
              '"hooks": [{"clip": "exact clip name from REAL CLIPS", "better_hook": "same language as the clip", '
              '"why": "..."}], '
              '"formats": [{"account": "slot", "format": "meme|toon|chat|quiz|wyr|story", "title": "...", '
              '"hook": "first 2 seconds on screen", "script": "3-6 short lines", "why": "why this audience watches"}], '
              + PROPOSAL_SCHEMA + "}\nGive 3 hooks and 3 format ideas. HARD RULES: a hook may only say what the clip's "
              "title, caption or \"said\" text really shows; never invent events, sums of money, accusations or quotes. "
              "Format ideas use invented characters only: never a streamer, celebrity or other real person. " + PATCH_HELP)
    good, dropped = keep_real_ideas(cfg, out, clips)
    for k in ("hooks", "formats"):
        out.pop(k, None)
    stamp = int(time.time())
    for n, i in enumerate(good):
        i.update(id=f"i{stamp}{n}", at=stamp, by="creator", status="checking")
    out.update(ideas=good, dropped=dropped, google_trends=t)
    jsave("ideas.json", (bank + good)[-120:])
    return out


def designer(cfg, d, task):
    clips = sorted(((jload("../queue.json", {}) or {}).get("clips") or []), key=lambda c: -c.get("made_at", 0))
    seen, pick = set(), []
    for c in clips:
        if c.get("streamer") not in seen and c.get("thumb"):
            seen.add(c["streamer"])
            pick.append(c)
        if len(pick) == 4:
            break
    images, shown = [], []
    for c in pick:
        try:
            r = requests.get(c["thumb"], timeout=25)
            if r.ok and len(r.content) < 4_000_000:
                images.append(("image/jpeg", r.content))
                shown.append({"n": len(shown) + 1, "clip": c["name"], "streamer": c.get("streamer"),
                              "hook": c.get("hook"), "caption": (c.get("caption") or "")[:200]})
        except requests.RequestException:
            continue
    ctx = (base_context(cfg, d, ("top_posts_7d",)) +
           f"\nThe {len(shown)} pictures attached are the thumbnails of the next clips to post, in this order: "
           f"{J(shown, 3000)}")
    out = ask(cfg, "designer", task, ctx,
              '{"summary": "one line", "reviews": [{"n": 1, "clip": "file name", "score": 1-10, '
              '"thumb": "what to change in the picture", "better_hook": "a stronger hook in the same language"}], '
              '"style_rules": ["rules for hooks, captions and thumbnails that the numbers support"], '
              + PROPOSAL_SCHEMA + "}\n" + PATCH_HELP, images=images or None)
    out["looked_at"] = shown
    return out


def orchestrator_brief(cfg, d, task):
    outs = jload(f"days/{today()}.json", {})
    st = jload("status.json", {}).get("agents", {})
    claude = {k: {x: st.get(k, {}).get(x) for x in ("state", "task", "summary", "finished_at")}
              for k in ("claude_director", "claude_strategist")}
    props = jload("proposals.json", [])
    pending = [p for p in props if p.get("status") == "pending"]
    ctx = (f"Now: {local_now():%A %d %b %Y %H:%M} Skopje.\nPlan: {J(jload('plan.json', {}), 1500)}\n"
           f"Today's agent outputs: {J(outs, 11000)}\nClaude agents: {J(claude, 1500)}\n"
           f"Waiting for the owner's OK: {J([(p['id'], p['title']) for p in pending], 1500)}\n"
           f"Totals: {J(d.get('totals'))}\n"
           "Only repeat facts from the agent outputs; the Checker's blocked items are not facts.")
    out = ask(cfg, "orchestrator", task, ctx,
              '{"headline": "one sentence", "summary": "one line", "did": ["what the team did today and what it found"], '
              '"why": "why this matters for growth", "where": ["which accounts / parts this is about"], '
              '"improve": ["the 3 best ways to improve, most important first"], '
              '"build_next": ["what to build next and why"], "needs_you": ["decisions or actions only the owner can '
              'take, e.g. approve proposal p123"], "team": {"agent id": "one line on what they did"}}')
    out["date"] = today()
    out["pending"] = len(pending)
    jsave("brief.json", out)
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if topic:
        body = "\n".join([out.get("headline", "")] + [f"• {x}" for x in (out.get("improve") or [])[:3]]
                         + ([f"👉 {x}" for x in (out.get("needs_you") or [])[:3]]))
        try:
            requests.post("https://ntfy.sh/", json={"topic": topic, "title": "🧭 Daily brief from your AI team",
                          "message": body[:1500], "tags": ["robot"], "click": APP,
                          "actions": [{"action": "view", "label": "Open Agents", "url": APP}]}, timeout=20)
        except requests.RequestException:
            pass
    return out


# ---------------------------------------------------------------- proposals + worker

TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
PLATFORMS = {"tiktok", "instagram", "youtube"}


def valid_patch(cfg, patch):
    """True when a settings patch only touches the safe keys with sane values."""
    if not isinstance(patch, dict) or not patch:
        return False
    profs = (cfg.get("posting") or {}).get("profiles") or {}
    names = {s["name"] for s in cfg.get("streamers") or []}
    for top, body in patch.items():
        if not isinstance(body, dict) or not body:
            return False
        if top == "profiles":
            for slot, o in body.items():
                if slot not in profs or not isinstance(o, dict) or not set(o) <= {"times", "platforms", "paused"}:
                    return False
                for t in o.get("times", []):
                    if not (isinstance(t, str) and TIME_RE.match(t)) or 3 <= int(t[:2]) <= 12:
                        return False
                if "times" in o and not isinstance(o["times"], list):
                    return False
                if "platforms" in o and not (isinstance(o["platforms"], list) and o["platforms"]
                                             and set(o["platforms"]) <= PLATFORMS):
                    return False
                if "paused" in o and not isinstance(o["paused"], bool):
                    return False
        elif top == "streamers":
            for n, o in body.items():
                if n not in names or not isinstance(o, dict) or not set(o) <= {"paused", "queue_target"}:
                    return False
                if "paused" in o and not isinstance(o["paused"], bool):
                    return False
                if "queue_target" in o and not (isinstance(o["queue_target"], int) and 1 <= o["queue_target"] <= 10):
                    return False
        elif top == "switches":
            if not all(k in SWITCH_DEFAULTS and k != "posting" and isinstance(v, bool) for k, v in body.items()):
                return False
        else:
            return False
    return True


def norm(t):
    return re.sub(r"[^a-z0-9]+", " ", str(t).lower()).strip()


def tell_owner(props):
    waiting = sum(1 for p in props if p["status"] == "pending")
    alert("proposals", f"🧭 {waiting} suggestion(s) waiting for your OK",
          "Your AI team has new, checked suggestions. Approve or reject them in Clip Studio → AI team.", priority=3)


def add_proposals(cfg, agent, items, hold=True):
    """Save new suggestions. hold=True: they wait for the Checker before the owner sees them."""
    hold = hold and "checker" in team(cfg)
    props = jload("proposals.json", [])
    recent = [p for p in props if p.get("status") in ("checking", "pending", "approved") or p.get("at", 0) > time.time() - 14 * 86400]
    known = {norm(p.get("title")) for p in recent}
    added = 0
    for i, p in enumerate((items or [])[:3]):
        if not isinstance(p, dict) or not p.get("title") or norm(p["title"]) in known:
            continue
        if any(similar(p["title"], q.get("title", "")) for q in recent):   # same idea in other words
            continue
        kind = p.get("kind") if p.get("kind") in ("settings", "build", "idea") else "idea"
        patch = p.get("patch") if kind == "settings" else None
        if kind == "settings" and not valid_patch(cfg, patch):
            kind, patch = "idea", None            # not a safe settings change: keep it as an idea
        props.append({"id": f"{agent[:3]}{int(time.time() * 1000) % 10**9}{i}", "at": int(time.time()), "by": agent, "kind": kind,
                      "title": str(p["title"])[:140], "why": str(p.get("why", ""))[:400], "patch": patch,
                      "measure": p.get("measure") if isinstance(p.get("measure"), dict) else None,
                      "status": "checking" if hold else "pending"})
        known.add(norm(p["title"]))
        added += 1
    pending = [p for p in props if p["status"] == "pending"]
    for p in pending[:-20]:                        # keep at most 20 waiting
        p["status"] = "expired"
    jsave("proposals.json", props[-200:])
    if added:
        log(agent, "proposal", f"{added} new suggestion(s)" + (" for the Checker" if hold else " for your OK"))
        if not hold:
            tell_owner(props)
    return added


STOP = set("a an the and or for to of in on with is are be add new our make fix".split())


def similar(a, b):
    """Two titles that share most of their words are the same suggestion."""
    x, y = set(norm(a).split()) - STOP, set(norm(b).split()) - STOP
    return bool(x and y) and len(x & y) / min(len(x), len(y)) >= 0.6


def recent_changes(days=5):
    """What was built or changed lately (commit titles, without the bot's own saves)."""
    try:
        out = subprocess.run(["git", "log", f"--since={days} days ago", "--format=%ad %s", "--date=format:%d %b %H:%M"],
                             cwd=ROOT, capture_output=True, text=True, timeout=30).stdout
    except Exception:
        return []
    skip = ("Update posting turn", "Update processed", "AI agents", "Agents:", "Stats", "Update stats",
            "Clip Studio: schedule/settings change", "Update queue", "Save ", "Radar", "Re-post")
    return [l for l in out.splitlines() if not any(k in l for k in skip)][:60]


def tidy_proposals(cfg):
    """Close waiting suggestions that are duplicates or already done, so the owner only sees real ones."""
    props = jload("proposals.json", [])
    pending = [p for p in props if p["status"] == "pending"]
    closed = []
    for i, p in enumerate(pending):                     # duplicates: keep the oldest
        if any(similar(p["title"], q["title"]) for q in pending[:i] if q["status"] == "pending"):
            p.update(status="outdated", done_at=int(time.time()), result="same as an earlier suggestion")
            closed.append(p["title"])
    pending = [p for p in pending if p["status"] == "pending"]
    if pending:
        studio = {}
        try:
            studio = json.loads((ROOT / "studio.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        prompt = (f"{RULES}\n\nThese suggestions wait for the owner's OK:\n"
                  f"{J([{'id': p['id'], 'title': p['title'], 'why': p['why'], 'patch': p.get('patch')} for p in pending], 6000)}\n\n"
                  f"Recent changes to the system (newest first):\n{J(recent_changes(), 5000)}\n\n"
                  f"Current settings overrides (studio.json): {J({k: studio.get(k) for k in ('profiles', 'streamers', 'switches')}, 4000)}\n\n"
                  "Which suggestions are ALREADY DONE (the change above already did it, or the settings already "
                  "say so)? Only list clear cases. Reply ONLY JSON: {\"done\": [{\"id\": \"..\", \"why\": \"short\"}]}")
        try:
            out = parse_json(complete(ai_cfg(cfg), prompt, max_tokens=3000))
            ids = {p["id"]: p for p in pending}
            for x in (out.get("done") or []):
                p = ids.get(str(x.get("id")))
                if p and p["status"] == "pending":
                    p.update(status="outdated", done_at=int(time.time()),
                             result=("already done: " + str(x.get("why", "")))[:200])
                    closed.append(p["title"])
        except Exception as e:                           # no AI now: only the duplicates are closed
            print(f"[agents] tidy check skipped: {str(e)[:150]}")
    if closed:
        jsave("proposals.json", props)
        log("worker", "done", f"closed {len(closed)} old or duplicate suggestion(s)")
    return closed


def checker(cfg, d, task):
    """Second pair of eyes: new suggestions and ideas reach the owner only after this."""
    props, bank = jload("proposals.json", []), jload("ideas.json", [])
    todo = [p for p in props if p["status"] == "checking"
            or (p["status"] == "pending" and (p.get("check") or {}).get("ok") is None)]
    ideas = [i for i in bank if i.get("status") == "checking"]
    if not todo and not ideas:
        return {"summary": "nothing new to check"}
    clips = {c["clip"]: c for c in real_clips(60)}
    slim = lambda p: {k: p.get(k) for k in ("id", "by", "kind", "title", "why", "patch")}   # noqa: E731
    live_now = [slim(p) for p in props if p["status"] == "approved"
                or (p["status"] in ("applied", "done") and p.get("done_at", 0) > time.time() - 21 * 86400)]
    ctx = (base_context(cfg, d, ("streamers_7d", "hours_7d", "queue_by_streamer")) +
           f"\n\nNEW SUGGESTIONS TO CHECK: {J([slim(p) for p in todo], 7000)}"
           f"\nALREADY APPROVED OR LIVE: {J(live_now, 5000)}"
           f"\nNEW IDEAS TO CHECK (with the real clip they are about): "
           f"{J([dict({k: i.get(k) for k in ('id', 'type', 'title', 'hook', 'script')}, real_clip=clips.get(i.get('clip'))) for i in ideas], 8000)}")
    out = ask(cfg, "checker", task, ctx,
              '{"summary": "one line for the owner", "proposals": [], "checked": [{"id": "suggestion id", '
              '"verdict": "ok|block", "confidence": "high|medium|low", "note": "one short sentence for the owner", '
              '"replaces": "id of an ALREADY APPROVED OR LIVE item it contradicts, else empty"}], '
              '"ideas": [{"id": "idea id", "verdict": "ok|block", "note": "short"}]}\n'
              "Check every item. BLOCK a suggestion when its evidence is not in the numbers or contradicts them, when "
              "it repeats something live, rejected or already built, or when it is too vague to act on. "
              "confidence = how strong the numbers are (under 10 posts is low). If a good suggestion contradicts an "
              "approved one, keep it ok and fill replaces. BLOCK an idea when its hook or script claims anything the "
              "real clip's title, caption or said text does not show, or names a real person in an invented story.")
    verdict = {str(x.get("id")): x for x in (out.get("checked") or []) if isinstance(x, dict)}
    ids = {p["id"] for p in props if p["status"] in ("approved", "applied")}
    ok = blocked = 0
    for p in todo:
        v = verdict.get(p["id"])
        if not v:
            continue                              # not answered: the Worker lets it through as "not checked"
        note = str(v.get("note", ""))[:240]
        if v.get("verdict") == "block":
            p.update(status="blocked", done_at=int(time.time()), result=note)
            blocked += 1
            continue
        conf = v.get("confidence") if v.get("confidence") in ("high", "medium", "low") else "low"
        p.update(status="pending", check={"ok": True, "confidence": conf, "note": note})
        if str(v.get("replaces") or "") in ids and v["replaces"] != p["id"]:
            p["replaces"] = v["replaces"]
        ok += 1
    iv = {str(x.get("id")): x for x in (out.get("ideas") or []) if isinstance(x, dict)}
    bad = {i["id"] for i in ideas if (iv.get(i["id"]) or {}).get("verdict") != "ok"}   # ideas: only a clear ok passes
    for i in ideas:
        i["status"] = "ok"
    jsave("ideas.json", [i for i in bank if i.get("id") not in bad])
    jsave("proposals.json", props)
    learning.memory(cfg)
    if ok:
        tell_owner(props)
    return {"summary": f"checked {len(todo)} suggestion(s) and {len(ideas)} idea(s): {ok} passed, "
                       f"{blocked} blocked, {len(bad)} idea(s) removed",
            "checked": [{"title": p["title"], "result": "blocked" if p["status"] == "blocked" else "passed",
                         "note": p.get("result") if p["status"] == "blocked" else (p.get("check") or {}).get("note")}
                        for p in todo if p["id"] in verdict]}


def undo_patch(cfg, patch):
    """The values a settings patch is about to replace, so the change can be taken back. None if unknown."""
    out = {}
    profs = (cfg.get("posting") or {}).get("profiles") or {}
    streamers = {s["name"]: s for s in cfg.get("streamers") or []}
    for top, src in (("profiles", profs), ("streamers", streamers)):
        for name, o in (patch.get(top) or {}).items():
            for k in o:
                old = (src.get(name) or {}).get(k, False if k == "paused" else None)
                if old is None:
                    return None
                out.setdefault(top, {}).setdefault(name, {})[k] = old
    for k in patch.get("switches") or {}:
        out.setdefault("switches", {})[k] = switch(k)
    return out or None


def still_live(cfg, patch):
    """True while the settings are still what this patch set (nobody changed them since)."""
    return undo_patch(cfg, patch) == patch


def apply_patch(studio, patch):
    for slot, o in (patch.get("profiles") or {}).items():
        studio.setdefault("profiles", {}).setdefault(slot, {}).update(o)
    for n, o in (patch.get("streamers") or {}).items():
        studio.setdefault("streamers", {}).setdefault(n, {}).update(o)
    for k, v in (patch.get("switches") or {}).items():
        studio.setdefault("switches", {})[k] = v


def worker(cfg, d, task):
    props = jload("proposals.json", [])
    late = [p for p in props if p["status"] == "checking"]
    for p in late:                                # the Checker could not run: show them, marked as not checked
        p.update(status="pending", check={"ok": None, "note": "The Checker could not look at this one"})
    bank = jload("ideas.json", [])
    if any(i.get("status") == "checking" for i in bank):      # unchecked ideas never stay in the bank
        jsave("ideas.json", [i for i in bank if i.get("status") != "checking"])
    if late:
        jsave("proposals.json", props)
        tell_owner(props)
    tidied = tidy_proposals(cfg)
    path = ROOT / "studio.json"
    studio = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    decisions = (studio.get("agents") or {}).get("decisions") or {}
    props = jload("proposals.json", [])
    applied, handed, rejected, expired, undone = [], [], [], 0, []
    byid = {p["id"]: p for p in props}
    for p in props:
        dec = decisions.get(p["id"])
        if p["status"] == "approved" and dec == "rejected":       # cancelled before it was built
            p.update(status="rejected", done_at=int(time.time()), result="cancelled before it was built")
            rejected.append(p["title"])
            continue
        if p["status"] == "applied" and dec == "undo" and not still_live(cfg, p.get("patch") or {}):
            p.update(status="done", result="not taken back: these settings were changed again since")
            continue
        if p["status"] == "applied" and dec == "undo" and valid_patch(cfg, p.get("undo")):
            apply_patch(studio, p["undo"])
            p.update(status="undone", undone_at=int(time.time()), result="taken back by you")
            undone.append(p["title"])
            continue
        old = byid.get(p.get("replaces"))
        if p["status"] == "pending" and dec == "approved" and old and old["status"] == "approved":
            old.update(status="replaced", done_at=int(time.time()), result=f"replaced by: {p['title']}"[:200])
        if p["status"] == "pending" and dec == "rejected":
            p["status"], p["done_at"] = "rejected", int(time.time())
            rejected.append(p["title"])
        elif p["status"] == "pending" and dec == "approved":
            if p["kind"] == "settings" and valid_patch(cfg, p.get("patch")):
                p["undo"] = undo_patch(cfg, p["patch"])
                apply_patch(studio, p["patch"])
                p["status"], p["done_at"] = "applied", int(time.time())
                applied.append(p["title"])
            elif p["kind"] == "build":
                p["status"] = "approved"              # the Claude Director builds it
                handed.append(p["title"])
            else:
                p["status"], p["done_at"] = "noted", int(time.time())
        elif p["status"] == "pending" and p.get("at", 0) < time.time() - 10 * 86400:
            p["status"] = "expired"
            expired += 1
    if applied or undone:
        path.write_text(json.dumps(studio, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    jsave("proposals.json", props)
    learning.update(cfg)                          # starts measuring what was just applied, refreshes the memory
    parts = []
    if undone:
        parts.append(f"took back {len(undone)}: " + "; ".join(undone))
    if applied:
        parts.append(f"applied {len(applied)}: " + "; ".join(applied))
    if handed:
        parts.append(f"handed to Claude {len(handed)}: " + "; ".join(handed))
    if rejected:
        parts.append(f"rejected {len(rejected)}")
    if expired:
        parts.append(f"expired {expired}")
    if tidied:
        parts.append(f"closed {len(tidied)} old or duplicate")
    waiting = sum(1 for p in props if p["status"] == "pending")
    return {"summary": ("; ".join(parts) or "nothing new approved") + f" · {waiting} waiting for your OK",
            "applied": applied, "handed_to_claude": handed, "rejected": rejected}


def answer_requests(cfg, d, task, agent):
    """Questions the owner typed for this agent in Clip Studio (studio.json agents.requests)."""
    try:
        studio = json.loads((ROOT / "studio.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        studio = {}
    answers = jload("answers.json", [])
    done = {a["id"] for a in answers}
    todo = [q for q in (studio.get("agents") or {}).get("requests") or []
            if q.get("agent") == agent and q.get("id") not in done][:3]
    if not todo:
        return {"summary": "no open questions for me"}
    for q in todo:
        set_status(agent, "working", "Your question: " + str(q.get("text", ""))[:200], job="ask")
        out = ask(cfg, agent, "The owner asked you directly: " + str(q.get("text", ""))[:1000],
                  base_context(cfg, d, ("streamers", "queue", "formats")),
                  '{"answer": "plain answer for the owner, max 8 short sentences", "next_steps": ["..."], '
                  '"proposals": [{"kind": "settings|build|idea", "title": "..", "why": ".."}]}')
        answers.append({"id": q["id"], "agent": agent, "q": str(q.get("text", ""))[:500], "at": int(time.time()),
                        "answer": str(out.get("answer", ""))[:2000], "next_steps": out.get("next_steps") or []})
        if out.get("proposals"):
            add_proposals(cfg, agent, out["proposals"], hold=False)   # you asked, so you see them right away
    jsave("answers.json", answers[-60:])
    return {"summary": f"answered {len(todo)} question(s) from you", "answers": [a["answer"] for a in answers[-len(todo):]]}


def reporter_snapshot(cfg, d, task):
    from . import history
    row = history.snapshot(cfg)
    sent = history.alerts(cfg, row)
    news = learning.update(cfg)
    for n in news:
        log("reporter", "result", n)
    t = row.get("totals") or {}
    return {"results": news, "summary": f"saved today's numbers: {len(row.get('accounts') or {})} accounts, "
                       f"{t.get('followers', 0):,} followers in total, queue {t.get('queue', 0)}; "
                       f"{len(sent)} alert(s) sent", "alerts": [x[1] for x in sent]}


def reporter_report(kind):
    def run(cfg, d, task):
        from . import periodic
        rep = periodic.build(kind, local_now().date())
        t = rep["totals"]
        return {"summary": f"{rep['title']} report: {t['posts']} posts, {t['views']:,} views "
                           f"(before: {t['prev_views']:,})", "report": rep["id"]}
    return run


JOBS = {("orchestrator", "plan"): orchestrator_plan, ("ops", "check"): ops, ("analyst", "analyze"): analyst,
        ("checker", "check"): checker, ("creator", "create"): creator, ("designer", "design"): designer,
        ("worker", "apply"): worker, ("orchestrator", "brief"): orchestrator_brief,
        ("reporter", "snapshot"): reporter_snapshot, ("reporter", "weekly"): reporter_report("week"),
        ("reporter", "monthly"): reporter_report("month"), ("grower", "grow"): grower}
CHECK_TASK = "Compare every new suggestion and idea with the facts; stop invented, repeated or contradicting ones."
DEFAULT_TASKS = {
    "plan": "Read the numbers and set today's focus; give each agent one concrete task.",
    "check": "Check the last 24 hours: failed jobs, errors, missed posts, empty queues. Say what broke and who fixes it.",
    "analyze": "Find what works and what doesn't per account, hour, streamer and hook; describe each audience.",
    "grow": "Find what works best this week on each account and how to do more of it.",
    "create": "Find today's trends, write stronger hooks for clips we really have, and new format ideas.",
    "design": "Review the next thumbnails, hooks and captions; make them stronger.",
    "apply": "Apply what the owner approved.",
    "snapshot": "Save today's numbers and send alerts.",
    "weekly": "Write last week's report.",
    "monthly": "Write last month's report.",
    "brief": "Write the owner's daily brief: what we did, why, where, how to improve, what to build, what you need from him.",
}


# ---------------------------------------------------------------- running

def schedule(cfg):
    out = []
    for row in (cfg.get("agents") or {}).get("schedule") or []:
        agent, job, at = row[0], row[1], row[2]
        days = [str(x).lower()[:3] for x in (row[3] if len(row) > 3 else [])]
        out.append({"agent": agent, "job": job, "at": at, "days": days, "key": f"{agent}/{job}"})
    return out


def run_job(cfg, agent, job, d=None):
    fn = JOBS.get((agent, job))
    if job == "ask" and agent_engine(cfg, agent) == "gemini":
        fn = lambda c, dd, t: answer_requests(c, dd, t, agent)
    if not fn:
        raise SystemExit(f"unknown job {agent}/{job} (Claude agents run as Claude scheduled tasks)")
    task = (jload("plan.json", {}).get("tasks") or {}).get(agent) if jload("plan.json", {}).get("date") == today() \
        and job not in ("plan", "brief", "apply", "snapshot", "weekly", "monthly") else None
    if agent == "checker":
        task = CHECK_TASK
    task = task or DEFAULT_TASKS.get(job, "Answer the owner's question")
    set_status(agent, "working", task, job=job)
    log(agent, "start", f"{job}: {task}")
    push(f"Agents: {agent} started {job}")
    if not d:
        live(agent, step="Reading today's numbers", pct=15)
    d = d or digest_mod.build()
    try:
        live(agent, step="Working on the task", pct=30)
        out = fn(cfg, d, task)
        live(agent, step="Saving the results", pct=90)
        out = out if isinstance(out, dict) else {"summary": str(out)}
        out.update({"agent": agent, "job": job, "at": int(time.time()), "task": task})
        n = add_proposals(cfg, agent, out.pop("proposals", None)) if agent not in ("worker", "reporter", "checker") else 0
        out["new_proposals"] = n
        day = jload(f"days/{today()}.json", {})
        slot = agent if job not in ("plan", "brief", "weekly", "monthly") else f"{agent}_{job}"
        day[slot] = out
        jsave(f"days/{today()}.json", day)
        latest = jload("latest.json", {})
        latest[slot] = out
        jsave("latest.json", latest)
        set_status(agent, "done", summary=out.get("summary") or out.get("headline") or "done")
        log(agent, "done", out.get("summary") or out.get("headline") or "done")
        ok = True
    except Exception as e:                     # one agent failing must not stop the others
        msg = f"{type(e).__name__}: {str(e)[:300]}"
        if "quota" in msg or "429" in msg:
            msg = "Gemini free quota used up for now; I'll try again in the next run. " + msg[:160]
        set_status(agent, "failed", summary=msg)
        log(agent, "fail", msg)
        log_error(f"agents/{agent}", msg)
        ok = False
    st = jload("status.json", {"agents": {}})
    key = f"{agent}/{job}"
    fails = (st.get("fails_today") or {}).get(today()) or {}
    if not ok:
        fails[key] = fails.get(key, 0) + 1
    st["fails_today"] = {today(): fails}
    # (1 Jan: no phone alert here any more; the Investigator decides what reaches the owner)
    if ok or fails[key] >= 3:                  # a failed job is retried by the next runs (max 3 tries a day)
        st["done_today"] = {today(): sorted(set(((st.get("done_today") or {}).get(today()) or []) + [key]))}
    jsave("status.json", st)
    push(f"Agents: {agent} {'finished' if ok else 'failed'} {job}")
    return ok


def due_jobs(cfg, now=None):
    now = now or local_now()
    catch = float((cfg.get("agents") or {}).get("catch_up_hours", 6))
    done = (jload("status.json", {}).get("done_today") or {}).get(now.strftime("%Y-%m-%d")) or []
    dow = now.strftime("%a").lower()[:3]
    out = []
    for j in schedule(cfg):
        if (agent_engine(cfg, j["agent"]) not in ("gemini", "code")) or j["key"] in done:
            continue
        if j["days"] and dow not in j["days"] and f"d{now.day}" not in j["days"]:
            continue
        h, m = map(int, j["at"].split(":"))
        at = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if at <= now <= at + timedelta(hours=catch):
            out.append(j)
    return out


def agent_engine(cfg, agent):
    return team(cfg).get(agent, {}).get("engine", "gemini")


def cleanup():
    cutoff = (local_now() - timedelta(days=DAYS_KEPT)).strftime("%Y-%m-%d")
    for p in (DIR / "days").glob("*.json"):
        if p.stem < cutoff:
            p.unlink()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["due", "run", "report", "done", "propose", "list"])
    ap.add_argument("agent", nargs="?")
    ap.add_argument("job", nargs="?")
    ap.add_argument("--state", default="done")
    ap.add_argument("--task", default="")
    ap.add_argument("--summary", default=None)
    ap.add_argument("--kind", default="idea")
    ap.add_argument("--title", default="")
    ap.add_argument("--why", default="")
    ap.add_argument("--metric", default="", help="median_views|views|errors: what should move if it works")
    ap.add_argument("--on", default="", help="slot, streamer or error source for --metric, comma separated")
    ap.add_argument("--patch", default="", help="JSON settings patch (kind settings)")
    a = ap.parse_args()
    cfg = load_config()

    if a.cmd == "list":
        for j in schedule(cfg):
            print(j["at"], j["key"], ",".join(j["days"]) or "daily", agent_engine(cfg, j["agent"]))
        print("due now:", [j["key"] for j in due_jobs(cfg)])
        return
    if a.cmd == "report":                     # Claude agents show what they're doing
        set_status(a.agent, a.state, a.task, summary=a.summary)
        log(a.agent, {"working": "start", "failed": "fail"}.get(a.state, "done"),
            a.summary or a.task or a.state)
        return
    if a.cmd == "propose":                    # Claude agents suggest something for the owner's OK
        patch = json.loads(a.patch) if a.patch else None
        n = add_proposals(cfg, a.agent, [{"kind": a.kind, "title": a.title, "why": a.why, "patch": patch,
                                       "measure": {"metric": a.metric, "on": [x.strip() for x in a.on.split(",") if x.strip()]}
                                       if a.metric else None}])
        print("added" if n else "not added (duplicate or invalid)")
        return
    if a.cmd == "done":                       # Claude finished an approved build
        props = jload("proposals.json", [])
        for p in props:
            if p["id"] == a.agent:
                p["status"], p["done_at"], p["result"] = "done", int(time.time()), (a.summary or "")[:400]
        jsave("proposals.json", props)
        log("claude_director", "done", f"built {a.agent}: {a.summary or ''}")
        return
    if not switch("agents"):
        print("agents switched off in Clip Studio")
        return
    load_studio_keys(cfg)
    os.environ.setdefault("GEMINI_NO_WAIT", "1")   # never sit in 35 s quota waits; a failed job retries next run
    if a.cmd == "run":
        job = a.job or next((j["job"] for j in schedule(cfg) if j["agent"] == a.agent), None)
        if a.agent == "all":
            for j in schedule(cfg):
                if agent_engine(cfg, j["agent"]) in ("gemini", "code") and not j["days"]:
                    run_job(cfg, j["agent"], j["job"])
        else:
            run_job(cfg, a.agent, job)
    else:
        jobs = due_jobs(cfg)
        print("due:", [j["key"] for j in jobs])
        d = digest_mod.build() if jobs else None
        for j in jobs:
            run_job(cfg, j["agent"], j["job"], d)
    cleanup()


if __name__ == "__main__":
    main()
