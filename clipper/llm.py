"""One place for every AI call: Gemini (free tier) first, then Groq (free), then Claude.

Order comes from config `llm.order` (default: gemini, groq, claude). A provider is
skipped when its key is missing; if one fails (no credit, rate limit, outage),
the next one is tried, so the bot keeps posting when one of them runs out.
"""
import os
import sys
import time
from contextlib import contextmanager

import requests

GROQ_MODEL = "openai/gpt-oss-120b"
GEMINI_MODELS = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"]


class LLMError(RuntimeError):
    pass


def gemini_keys():
    """All Gemini keys: GEMINI_API_KEYS (comma/space/newline separated) plus
    GEMINI_API_KEY, GEMINI_API_KEY_2 ... GEMINI_API_KEY_9. When one hits its free
    quota (429), the next one is used."""
    keys = []
    for part in (os.environ.get("GEMINI_API_KEYS") or "").replace(",", " ").split():
        keys.append(part.strip())
    for n in [""] + [f"_{i}" for i in range(2, 10)]:
        if os.environ.get(f"GEMINI_API_KEY{n}"):
            keys.append(os.environ[f"GEMINI_API_KEY{n}"].strip())
    # keys saved in the Clip Studio app (loaded by the agents, see clipper/agents.py);
    # with GEMINI_PREFER_STUDIO=1 they are tried first, so the agents spare the bot's keys
    studio = (os.environ.get("GEMINI_STUDIO_KEYS") or "").replace(",", " ").split()
    keys = studio + keys if os.environ.get("GEMINI_PREFER_STUDIO") == "1" else keys + studio
    return list(dict.fromkeys(k for k in keys if k))


@contextmanager
def no_wait(forget=True):
    """Inside: a busy key is skipped at once instead of waiting 35 s for it (with 30 keys that added up to many
    minutes). forget: keys that were busy here may be tried again afterwards."""
    old, before = os.environ.get("GEMINI_NO_WAIT"), set(_dead_keys)
    os.environ["GEMINI_NO_WAIT"] = "1"
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("GEMINI_NO_WAIT", None)
        else:
            os.environ["GEMINI_NO_WAIT"] = old
        if forget:
            _dead_keys.intersection_update(before)


_dead_keys = set()     # (key, model) pairs that hit their daily quota this run
                       # (free quotas are per model, so another model may still work)


def gemini_request(body, model, timeout=300):
    """POST generateContent, rotating keys on quota errors. Returns the Response."""
    keys = [k for k in gemini_keys() if (k, model) not in _dead_keys]
    if not keys:
        raise LLMError(f"no Gemini key (or all keys out of quota for {model})")
    r = None
    for key in keys:
        for attempt in range(2):
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": key, "content-type": "application/json"},
                json=body, timeout=timeout)
            if r.status_code != 429:
                return r
            if "PerDay" in r.text or "per day" in r.text.lower() or attempt:
                _dead_keys.add((key, model))  # daily quota gone: next key
                break
            if os.environ.get("GEMINI_NO_WAIT") == "1":   # AI team: fail fast, retry next run
                _dead_keys.add((key, model))
                break
            time.sleep(35)                   # per-minute limit: wait once
    return r


def _gemini(prompt, max_tokens, search, cfg, images=None):
    import base64
    models = (cfg.get("llm") or {}).get("gemini_models") or GEMINI_MODELS
    parts = [{"inline_data": {"mime_type": m, "data": base64.b64encode(b).decode()}} for m, b in images or []]
    body = {"contents": [{"role": "user", "parts": parts + [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": max(max_tokens, 8192), "temperature": 0.9}}
    if search:
        body["tools"] = [{"google_search": {}}]
    last = ""
    timeout = int(os.environ.get("GEMINI_TIMEOUT") or 300)      # the Create page waits less: somebody is watching
    for model in models:
        try:
            r = gemini_request(body, model, timeout=timeout)
        except LLMError as e:
            last = str(e)
            continue                                        # this model's quota is used up
        except requests.RequestException as e:
            last = f"{model}: {str(e)[:150]}"
            timeout = min(timeout, 120)                     # no answer: next model, with a shorter
            continue                                        # wait so the job stays in its time limit
        if r.status_code >= 400:
            last = f"{model} {r.status_code}: {r.text[:200]}"
            continue                                        # try the next model
        text = reply_text(r.json())
        if text.strip():
            return text
        last = f"{model}: empty reply"
    raise LLMError(f"Gemini failed: {last}")


def reply_text(data):
    cands = data.get("candidates") or []
    return "".join(p.get("text", "") for c in cands[:1]
                   for p in (c.get("content") or {}).get("parts", []) if not p.get("thought"))


def _api_error(r):
    """Short reason from an API error reply ({"error": {"message": ...}}), so the whole reason fits
    in the Problems list instead of being cut off in the middle of the JSON."""
    try:
        e = r.json().get("error")
        msg = e.get("message") if isinstance(e, dict) else e
        if msg:
            return " ".join(str(msg).split())[:200]
    except Exception:
        pass
    return " ".join(r.text.split())[:200]


# Claude daily budget (owner, 29 Dec): Claude is the paid last backup; after `llm.claude_daily_usd` (default
# $0.50) in a day (Skopje time) the bot stops using it and waits for Gemini / Groq. Spend per day in
# state/claude_usage.json (shown in the daily report). Prices: USD per million tokens (input, output).
CLAUDE_PRICES = {"haiku": (1.0, 5.0), "sonnet": (2.0, 10.0), "opus": (4.0, 20.0)}
USAGE_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "state", "claude_usage.json")


def _today():
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() + 3600))


def claude_spent(day=None):
    import json
    try:
        with open(USAGE_FILE) as f:
            return float((json.load(f).get(day or _today()) or {}).get("usd", 0))
    except (OSError, ValueError):
        return 0.0


def _note_claude(model, usage):
    import json
    p = next((v for k, v in CLAUDE_PRICES.items() if k in model), CLAUDE_PRICES["sonnet"])
    usd = (usage.get("input_tokens", 0) + usage.get("cache_creation_input_tokens", 0)) * p[0] / 1e6 \
        + usage.get("output_tokens", 0) * p[1] / 1e6 + usage.get("cache_read_input_tokens", 0) * p[0] * 0.1 / 1e6
    try:
        with open(USAGE_FILE) as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    day = d.setdefault(_today(), {"usd": 0.0, "calls": 0})
    day["usd"] = round(day["usd"] + usd, 4)
    day["calls"] += 1
    for k in sorted(d)[:-40]:                    # keep 40 days
        del d[k]
    os.makedirs(os.path.dirname(USAGE_FILE), exist_ok=True)
    with open(USAGE_FILE, "w") as f:
        json.dump(d, f, indent=1)


def _claude(prompt, max_tokens, search, cfg, images=None):
    import base64
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise LLMError("no ANTHROPIC_API_KEY")
    budget = float((cfg.get("llm") or {}).get("claude_daily_usd", 0.5))
    if claude_spent() >= budget:
        raise LLMError(f"Claude daily budget of ${budget:.2f} used up (waiting for Gemini / Groq)")
    content = [{"type": "image", "source": {"type": "base64", "media_type": m, "data": base64.b64encode(b).decode()}}
               for m, b in images or []] + [{"type": "text", "text": prompt}]
    body = {"model": cfg.get("llm_model", "claude-sonnet-5-5"), "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": content}]}
    if search:
        body["tools"] = [{"type": "web_search_20250305", "name": "web_search", "max_uses": search}]
    r = requests.post("https://api.anthropic.com/v1/messages",
                      headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                               "content-type": "application/json"},
                      json=body, timeout=300)
    if r.status_code >= 400:
        raise LLMError(f"Claude {r.status_code}: {_api_error(r)}")
    data = r.json()
    try:
        _note_claude(body["model"], data.get("usage") or {})
    except Exception as e:
        print(f"[llm] could not note Claude usage: {e}", file=sys.stderr)
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")


def _groq(prompt, max_tokens, search, cfg, images=None):
    """Free backup (console.groq.com, key in GROQ_API_KEY). Text only: no pictures and no live web
    search (an answer without the search would be made up), so those calls skip to the next provider."""
    key = (os.environ.get("GROQ_API_KEY") or "").strip()
    if not key:
        raise LLMError("no GROQ_API_KEY")
    if images or search:
        raise LLMError("Groq has no pictures or web search")
    model = (cfg.get("llm") or {}).get("groq_model") or GROQ_MODEL
    r = requests.post("https://api.groq.com/openai/v1/chat/completions",
                      headers={"Authorization": f"Bearer {key}", "content-type": "application/json"},
                      json={"model": model, "temperature": 0.8,
                            "max_completion_tokens": min(max(max_tokens, 4096), 16000),
                            "messages": [{"role": "user", "content": prompt}]}, timeout=120)
    if r.status_code >= 400:
        raise LLMError(f"Groq {r.status_code}: {_api_error(r)}")
    choices = r.json().get("choices") or []
    text = ((choices[0].get("message") or {}).get("content") or "") if choices else ""
    if not text.strip():
        raise LLMError("Groq: empty reply")
    return text


PROVIDERS = {"gemini": _gemini, "groq": _groq, "claude": _claude}


def _note_failed_job(prompt):
    """state/ai_failed.json: the last 50 failed AI calls (which part of the code asked, first words
    of the prompt), so the owner/agents can see what to retry. Never raises."""
    try:
        import json, time, inspect
        from .common import ROOT
        caller = "?"
        for fr in inspect.stack()[1:8]:
            if not fr.filename.endswith("llm.py"):
                caller = f"{fr.filename.rsplit('/', 1)[-1]}:{fr.function}"
                break
        path = ROOT / "state" / "ai_failed.json"
        try:
            items = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            items = []
        items.append({"at": int(time.time()), "caller": caller,
                      "prompt": " ".join(str(prompt).split())[:120],
                      "run": os.environ.get("GITHUB_RUN_ID")})
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(items[-50:], indent=1, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def complete(cfg, prompt, max_tokens=12000, search=0, images=None):
    """Text reply to `prompt`. `search` > 0 lets the model use live web search.
    `images` = [(mime type, bytes), ...] lets the model look at pictures."""
    order = (cfg.get("llm") or {}).get("order") or ["gemini", "groq", "claude"]
    errors = []
    for name in order:
        try:
            text = PROVIDERS[name](prompt, max_tokens, search, cfg, images)
            if errors:
                print(f"[llm] used {name} after: {' | '.join(errors)}", file=sys.stderr)
            return text
        except (LLMError, requests.RequestException) as e:
            errors.append(f"{name}: {str(e)[:400]}")
    from .common import log_error
    log_error("ai", "all AI providers failed: " + " | ".join(errors))
    _note_failed_job(prompt)
    raise LLMError("all AI providers failed: " + " | ".join(errors))


def search_web(cfg, prompt, max_tokens=3000):
    """Gemini with live Google search, or "" when search isn't available (the free tier often has none).
    Quiet on purpose: callers must say that they could not search instead of guessing."""
    c = dict(cfg, llm=dict(cfg.get("llm") or {}, gemini_models=["gemini-3.6-flash", "gemini-3.5-flash-lite"]))
    try:
        with no_wait():                    # "no search quota" says nothing about the key's normal quota
            return _gemini(prompt, max_tokens, 1, c)
    except Exception as e:
        print(f"[llm] web search not available: {str(e)[:160]}", file=sys.stderr)
        return ""
