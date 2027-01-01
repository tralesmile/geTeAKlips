"""🕵️ Investigator (owner, 1 Jan 2027): catch problems and fix them before they reach the owner's phone.

Runs every hour (investigator.yml, started by the Cloudflare timer). No AI needed, so it costs nothing and never
runs out of quota. For every problem it finds it does one of four things:

  fixed   - it fixed it itself: re-runs a failed job once, or starts the job that makes clips for an account
            that is running low (cartoon dubs, Pinkove Zvezde, stream clips, commentator versions)
  watch   - harmless or already handled elsewhere (download timeouts, Upload-Post's daily limit, Gemini quota)
  claude  - a code problem it can't fix: written to state/agents/investigations.json; the Claude Director
            fixes those first in its daily run (agents/CLAUDE_DIRECTOR.md)
  owner   - something only the owner can do or decide: a phone alert, at most once a day per problem:
            no clips left and nothing can make more, an account blocked or flagged, a key/payment problem,
            the same job still failing after a retry, a Pinkove Zvezde episode to upload

Its findings show in Clip Studio → AI team (agent "investigator") and in the twice-daily health report.
Switch: "investigator" (off = it only looks, never starts or re-runs anything).
"""
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

from .common import ROOT, alert, clip_streamer, load_config, queue_assets, switch

REPO = os.environ.get("GITHUB_REPOSITORY", "tralesmile/geTeAKlips")
STATE = ROOT / "state" / "agents" / "investigator.json"
CASES = ROOT / "state" / "agents" / "investigations.json"
APP = "https://tralesmile.github.io/geTeAKlips/app.html"

# jobs that are safe to run again once when they fail (they only make clips or reports, never post twice)
RERUN = {"make-clips.yml", "komentar.yml", "dubs.yml", "pink-now.yml", "stories.yml", "compile.yml", "stats.yml",
         "agents.yml", "analysis.yml", "radar.yml", "kaggle-video.yml", "memes.yml", "health-check.yml"}

# error text → what it means (checked in this order)
OWNER = [
    (r"restricted this account|has blocked|blocked the|not original|banned|suspended|disabled your",
     "An account was blocked or flagged by the platform"),
    (r"credit balance|invalid[^.]{0,30}(api[ _-]?key|credential)|bad credentials|unauthori[sz]ed|\b401\b|token[^.]{0,20}expired",
     "A key or login stopped working (check it in Clip Studio → Control)"),
    (r"payment|subscription|plan limit|upgrade your plan", "A paid service wants payment or an upgrade"),
]
HARMLESS = r"daily upload limit|timed out|read timed out|yt-dlp|quota|\b429\b|rate.?limit|expecting property name|" \
           r"json|temporarily|try again|connection (reset|aborted)|no clip waiting"


def gh(method, path, **kw):
    tok = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not tok:
        return None
    try:
        r = requests.request(method, f"https://api.github.com/repos/{REPO}/{path}", timeout=30,
                             headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"}, **kw)
        return r.json() if r.content else {}
    except (requests.RequestException, ValueError):
        return None


def jload(p, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def skopje():
    return datetime.now(timezone.utc) + timedelta(hours=1)


def recent_runs(hours=24):
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    runs = []
    for page in (1, 2, 3):             # GitHub Pages builds fill the list fast
        out = gh("GET", "actions/runs", params={"per_page": 100, "page": page, "created": f">={since}"}) or {}
        got = out.get("workflow_runs", []) if isinstance(out, dict) else []
        runs += [r for r in got if r.get("name") != "pages build and deployment"]
        if len(got) < 100:
            break
    return runs


def busy(runs, wf):
    """Is this workflow already queued or running?"""
    return any(r.get("path", "").endswith("/" + wf) and r.get("status") in ("queued", "in_progress", "waiting")
               for r in runs)


def start(wf, inputs=None):
    if not switch("investigator"):
        return False
    body = {"ref": "main", **({"inputs": inputs} if inputs else {})}
    r = gh("POST", f"actions/workflows/{wf}/dispatches", json=body)
    return r is not None and not (isinstance(r, dict) and r.get("message"))


def case_for_claude(key, what, evidence):
    cases = jload(CASES, [])
    if any(c["key"] == key and c.get("status") == "open" for c in cases):
        return
    cases.append({"id": f"inv{int(time.time())}{len(cases)}", "key": key, "at": int(time.time()),
                  "what": what, "evidence": evidence, "status": "open"})
    CASES.write_text(json.dumps(cases[-100:], indent=1, ensure_ascii=False), encoding="utf-8")


def check_runs(runs, st, found):
    """Failed jobs: re-run once; still failing → Claude; a failing job that matters → owner."""
    latest = {}
    for r in sorted(runs, key=lambda r: r["created_at"]):
        latest[r.get("path", "")] = r
    fails_24h = {}
    for r in runs:
        if r.get("conclusion") in ("failure", "timed_out"):
            fails_24h[r.get("path", "")] = fails_24h.get(r.get("path", ""), 0) + 1
    rerun = st.setdefault("rerun", {})
    for path, r in latest.items():
        wf, name = path.rsplit("/", 1)[-1], r.get("name", path)
        if r.get("conclusion") not in ("failure", "timed_out"):
            continue
        rid = str(r["id"])
        if wf in RERUN and r.get("run_attempt", 1) == 1 and rid not in rerun and switch("investigator"):
            ok = gh("POST", f"actions/runs/{rid}/rerun-failed-jobs") is not None
            rerun[rid] = int(time.time())
            found.append(("fixed" if ok else "claude", f"{name} failed; {'ran it again' if ok else 'could not re-run it'}",
                          r["html_url"]))
            continue
        n = fails_24h.get(path, 0)
        found.append(("claude", f"{name} failed {n}× in 24 h (a re-run did not help)", r["html_url"]))
        case_for_claude(f"run:{wf}", f"{name} keeps failing ({n}× in 24 h)", r["html_url"])
        if wf == "post.yml" and n >= 3 or n >= 4:
            found.append(("owner", f"{name} keeps failing ({n}× today). Claude will look at it in the next "
                                   f"Director run.", r["html_url"]))


def check_errors(st, found):
    """New lines in state/errors.json (Clip Studio → Problems) since the last look."""
    items = jload(ROOT / "state" / "errors.json", [])
    last = st.get("errors_at", int(time.time()) - 3600)
    new = [e for e in items if e.get("at", 0) > last]
    st["errors_at"] = max([last] + [e.get("at", 0) for e in items])
    by_src = {}
    for e in items:
        if e.get("at", 0) > time.time() - 86400:
            by_src[e["source"]] = by_src.get(e["source"], 0) + e.get("count", 1)
    for e in new:
        msg = e.get("message", "")
        hit = next((why for pat, why in OWNER if re.search(pat, msg, re.I)), None)
        if hit:
            found.append(("owner", f"{hit}: {e['source']}: {msg[:160]}", ""))
        elif re.search(HARMLESS, msg, re.I):
            found.append(("watch", f"{e['source']}: {msg[:100]}", ""))
        elif by_src.get(e["source"], 0) >= 3:
            found.append(("claude", f"{e['source']} gave the same kind of error {by_src[e['source']]}× in 24 h: "
                                    f"{msg[:120]}", ""))
            case_for_claude(f"err:{e['source']}", f"{e['source']}: {msg[:200]}", e.get("run") or "")
        else:
            found.append(("watch", f"{e['source']}: {msg[:100]}", ""))


def check_queues(cfg, runs, st, found):
    """Accounts with less than a day of clips: start what makes more; nothing can → tell the owner."""
    from .health import low_accounts
    try:
        low = low_accounts(cfg)
    except Exception as e:
        found.append(("watch", f"queue check failed: {e}", ""))
        return
    names = [a["name"] for a in queue_assets()]
    ig_have = {n[:-3] for n in names if n.endswith(".ig")}
    inbox = gh("GET", "releases/tags/pink-inbox") or {}
    episodes = [a["name"] for a in (inbox.get("assets") or [])] if isinstance(inbox, dict) else []
    hour = skopje().hour
    started = st.setdefault("started", {})
    for slot, a in low.items():
        srcs = set(a["streamers"])
        if "crtaci" in srcs:
            wf, inputs, what = "dubs.yml", {"mode": "queue"}, "cartoon dub maker"
            if hour < 9 or hour >= 22:       # Gemini's free quota resets about 09:00; dubs take ~1.5 h
                wf = None
        elif srcs == {"pink"}:
            if not episodes:
                if a["have"] == 0 or a["have"] < a["need"]:
                    found.append(("owner", f"{slot}: only {a['have']} Pinkove Zvezde clip(s) left. Upload a new "
                                           f"episode to pink-inbox and the bot cuts up to 30 clips.", ""))
                continue
            wf, inputs, what = "pink-now.yml", None, "Pinkove Zvezde cutter (an episode is waiting)"
        else:
            wf, inputs, what = "make-clips.yml", None, "clip maker"
        if not wf:
            found.append(("watch", f"{slot}: {a['have']} of {a['need']} clips; the maker runs after 09:00", ""))
            continue
        key = f"{slot}:{wf}"
        if busy(runs, wf):
            found.append(("watch", f"{slot}: {a['have']} of {a['need']} clips; the {what} is already running", ""))
        elif time.time() - started.get(key, 0) > 3 * 3600:
            ok = start(wf, inputs)
            if ok:
                started[key] = int(time.time())
            found.append(("fixed" if ok else "watch", f"{slot}: only {a['have']} of {a['need']} clips waiting; "
                          f"{'started the ' + what if ok else 'could not start the ' + what}", ""))
        elif a["have"] == 0:
            found.append(("owner", f"{slot}: no clips left, and the {what} made none in the last 3 h. Its next "
                                   f"post will be skipped. Claude will look at why.", ""))
            case_for_claude(f"empty:{slot}", f"{slot} has 0 clips even after starting {wf}", "")
    # Instagram commentator versions for accounts that need them
    try:
        from .commentary import needed
        want = needed(cfg)
        todo = [n for n in names if n.endswith(".mp4") and clip_streamer(n) in want and n[:-4] not in ig_have]
        ready = sum(1 for n in names if n.endswith(".ig"))
        if todo and ready < 4 and 11 <= hour <= 21 and not busy(runs, "komentar.yml") and \
                time.time() - started.get("komentar", 0) > 3 * 3600:
            if start("komentar.yml"):
                started["komentar"] = int(time.time())
                found.append(("fixed", f"only {ready} Instagram commentator versions ready; started the commentator", ""))
    except Exception as e:
        found.append(("watch", f"commentator check failed: {str(e)[:80]}", ""))
    # an episode sitting in the inbox for over an hour without being cut
    if episodes and not busy(runs, "pink-now.yml") and not busy(runs, "make-clips.yml") and \
            time.time() - started.get("pink-inbox", 0) > 2 * 3600:
        if start("pink-now.yml"):
            started["pink-inbox"] = int(time.time())
            found.append(("fixed", f"a Pinkove Zvezde episode was waiting in pink-inbox; started cutting it", ""))


def report(found, st):
    """Save, show in the AI team, and phone the owner only for owner items (once a day each)."""
    from . import agents
    fixed = [f for f in found if f[0] == "fixed"]
    owner = [f for f in found if f[0] == "owner"]
    claude = [f for f in found if f[0] == "claude"]
    day = skopje().strftime("%Y-%m-%d")
    log = st.setdefault("days", {}).setdefault(day, {"fixed": [], "owner": [], "claude": []})
    for kind, items in (("fixed", fixed), ("owner", owner), ("claude", claude)):
        for _, text, url in items:
            if text not in [x["text"] for x in log[kind]]:
                log[kind].append({"at": int(time.time()), "text": text, "url": url})
    st["days"] = {k: v for k, v in st["days"].items() if k >= (skopje() - timedelta(days=7)).strftime("%Y-%m-%d")}
    st["last"] = {"at": int(time.time()), "found": [{"kind": k, "text": t, "url": u} for k, t, u in found]}
    STATE.write_text(json.dumps(st, indent=1, ensure_ascii=False), encoding="utf-8")
    summary = (f"{len(fixed)} fixed, {len(claude)} for Claude, {len(owner)} for you" if found
               else "All clear: nothing needed fixing")
    try:
        agents.set_status("investigator", "done", summary=summary)
        for k, t, _ in found:
            if k != "watch":
                agents.log("investigator", k, t)
    except Exception as e:
        print("could not update the AI team:", e)
    for _, text, url in owner:
        key = "inv/" + re.sub(r"\W+", "_", text[:60])
        alert(key, "🕵️ Needs you", text, priority=4, link=url or APP + "#control")
    print(summary)
    for k, t, u in found:
        print(f"  [{k}] {t} {u}")


def today_summary():
    """For the health report: what the investigator did today and what still needs the owner."""
    st = jload(STATE, {})
    d = (st.get("days") or {}).get(skopje().strftime("%Y-%m-%d")) or {}
    return d.get("fixed", []), d.get("owner", []), d.get("claude", [])


def close(case_id, note):
    cases = jload(CASES, [])
    for c in cases:
        if c["id"] == case_id:
            c.update({"status": "done", "note": note, "closed_at": int(time.time())})
    CASES.write_text(json.dumps(cases, indent=1, ensure_ascii=False), encoding="utf-8")


def main():
    if sys.argv[1:2] == ["close"]:
        close(sys.argv[2], " ".join(sys.argv[3:]) or "fixed")
        return
    from . import agents
    cfg = load_config()
    st = jload(STATE, {})
    try:
        agents.set_status("investigator", "working", "Looking for problems and fixing them")
    except Exception:
        pass
    runs = recent_runs()
    found = []
    for step in (lambda: check_runs(runs, st, found), lambda: check_errors(st, found),
                 lambda: check_queues(cfg, runs, st, found)):
        try:
            step()
        except Exception as e:             # one check failing must not stop the others
            found.append(("watch", f"check failed: {type(e).__name__}: {str(e)[:120]}", ""))
    st["rerun"] = {k: v for k, v in (st.get("rerun") or {}).items() if time.time() - v < 3 * 86400}
    report(found, st)


if __name__ == "__main__":
    main()
