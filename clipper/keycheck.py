"""Tests every Gemini key once (workflow key-check.yml). Prints key numbers, never keys."""
import collections
import os

import requests

from .llm import gemini_keys

MODEL = "gemini-3.5-flash-lite"


def studio_keys():
    """Keys saved in the Clip Studio app (Cloudflare), used by the AI agents."""
    import json
    import os
    try:
        api = json.load(open("docs/api.json"))["url"]
        r = requests.get(f"{api}/bot/keys", headers={"X-Bot-Secret": os.environ.get("CS_SECRET", "")}, timeout=20)
        return [k for k in (r.json() or {}).get("gemini") or [] if k] if r.ok else []
    except (OSError, ValueError, KeyError, requests.RequestException):
        return []


def main():
    github = gemini_keys()
    app = [k for k in studio_keys() if k not in github]
    print(f"KEYS FOUND: {len(github)} in GitHub secret, {len(app)} more saved in Clip Studio")
    result = collections.Counter()
    for i, k in enumerate(github + app, 1):
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
                              headers={"x-goog-api-key": k},
                              json={"contents": [{"role": "user", "parts": [{"text": "Reply OK"}]}],
                                    "generationConfig": {"maxOutputTokens": 20}}, timeout=60)
            state = {200: "works", 429: "out of quota now", 400: "invalid key",
                     403: "blocked / API not enabled"}.get(r.status_code, f"error {r.status_code}")
        except requests.RequestException as e:
            state = f"no answer ({type(e).__name__})"
        result[state] += 1
        print(f"KEY {i:2} ({'GitHub' if i <= len(github) else 'Clip Studio'}): {state}", flush=True)
    print("SUMMARY:", dict(result))
    from .common import load_config
    from .llm import LLMError, _claude
    cfg = load_config()
    try:
        print("CLAUDE BACKUP:", "works" if "OK" in _claude("Reply with the word OK.", 20, 0, cfg).upper() else "odd answer")
    except (LLMError, requests.RequestException) as e:
        print("CLAUDE BACKUP: fails:", str(e)[:200])
    groq = os.environ.get("GROQ_API_KEY", "").strip()
    if not groq:
        print("GROQ KEY: not found (GitHub secret GROQ_API_KEY is missing or empty)")
    else:
        try:
            r = requests.get("https://api.groq.com/openai/v1/models", timeout=30,
                             headers={"Authorization": f"Bearer {groq}"})
            print("GROQ KEY:", {200: "works", 401: "invalid key", 429: "out of quota now"}.get(r.status_code,
                                                                                         f"error {r.status_code}"))
        except requests.RequestException as e:
            print("GROQ KEY: could not reach Groq:", str(e)[:150])


if __name__ == "__main__":
    main()
