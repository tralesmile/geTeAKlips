"""Tests every Gemini key once (workflow key-check.yml). Prints key numbers, never keys."""
import collections

import requests

from .llm import gemini_keys

MODEL = "gemini-3.5-flash-lite"


def main():
    keys = gemini_keys()
    print(f"KEYS FOUND: {len(keys)}  (duplicates already removed)")
    result = collections.Counter()
    for i, k in enumerate(keys, 1):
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
        print(f"KEY {i:2}: {state}", flush=True)
    print("SUMMARY:", dict(result))
    from .common import load_config
    from .llm import LLMError, _claude
    cfg = load_config()
    try:
        print("CLAUDE BACKUP:", "works" if "OK" in _claude("Reply with the word OK.", 20, 0, cfg).upper() else "odd answer")
    except (LLMError, requests.RequestException) as e:
        print("CLAUDE BACKUP: fails:", str(e)[:200])


if __name__ == "__main__":
    main()
