"""One place for every AI call: Gemini (free tier) first, Claude as the fallback.

Order comes from config `llm.order` (default: gemini, then claude). A provider is
skipped when its key is missing; if one fails (no credit, rate limit, outage),
the next one is tried, so the bot keeps posting when one of them runs out.
"""
import os
import sys
import time

import requests

GEMINI_MODELS = ["gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"]


class LLMError(RuntimeError):
    pass


def _gemini(prompt, max_tokens, search, cfg):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise LLMError("no GEMINI_API_KEY")
    models = (cfg.get("llm") or {}).get("gemini_models") or GEMINI_MODELS
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": max(max_tokens, 8192), "temperature": 0.9}}
    if search:
        body["tools"] = [{"google_search": {}}]
    last = ""
    for model in models:
        for attempt in range(2):
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": key, "content-type": "application/json"},
                json=body, timeout=300)
            if r.status_code == 429 and attempt == 0:      # free tier: requests per minute
                time.sleep(35)
                continue
            if r.status_code >= 400:
                last = f"{model} {r.status_code}: {r.text[:200]}"
                break                                       # try the next model
            cands = r.json().get("candidates") or []
            text = "".join(p.get("text", "") for c in cands[:1]
                           for p in (c.get("content") or {}).get("parts", []) if not p.get("thought"))
            if text.strip():
                return text
            last = f"{model}: empty reply ({(cands[:1] or [{}])[0].get('finishReason')})"
            break
    raise LLMError(f"Gemini failed: {last}")


def _claude(prompt, max_tokens, search, cfg):
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise LLMError("no ANTHROPIC_API_KEY")
    body = {"model": cfg.get("llm_model", "claude-sonnet-5-5"), "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}]}
    if search:
        body["tools"] = [{"type": "web_search_20250305", "name": "web_search", "max_uses": search}]
    r = requests.post("https://api.anthropic.com/v1/messages",
                      headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                               "content-type": "application/json"},
                      json=body, timeout=300)
    if r.status_code >= 400:
        raise LLMError(f"Claude {r.status_code}: {r.text[:200]}")
    return "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")


PROVIDERS = {"gemini": _gemini, "claude": _claude}


def complete(cfg, prompt, max_tokens=12000, search=0):
    """Text reply to `prompt`. `search` > 0 lets the model use live web search."""
    order = (cfg.get("llm") or {}).get("order") or ["gemini", "claude"]
    errors = []
    for name in order:
        try:
            text = PROVIDERS[name](prompt, max_tokens, search, cfg)
            if errors:
                print(f"[llm] used {name} after: {' | '.join(errors)}", file=sys.stderr)
            return text
        except (LLMError, requests.RequestException) as e:
            errors.append(f"{name}: {str(e)[:200]}")
    raise LLMError("all AI providers failed: " + " | ".join(errors))
