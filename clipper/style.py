"""Extra edits for every new clip (owner approved all six on 24 Dec 2026 after the samples):
A backstory card, B karaoke captions, E zoom + shake, F progress bar, G loop ending, H "who is right?" card.
Switch "edit_style" in Control turns them off. The AI texts (A, H) are checked by captions.proofread; if the AI
fails, the clip still gets B, E, F and G."""
import json
import re

from . import captions
from .common import switch
from .llm import complete

VISUAL = {"karaoke": True, "shake": True, "progress": True, "loop": True}


def ai_texts(hook, credit, words, lang, cfg):
    said = " ".join(w[2] for w in words)[:3000]
    language = "Serbian (latinica, with č ć š ž đ)" if lang == "sr" else "English"
    prompt = f"""A short vertical clip of {credit}. Hook on screen: "{hook}".
What is said in the clip: {said}

Write in {language}, ONLY as JSON:
{{"backstory": "ONE short line (max 60 characters) of context before the moment, like a friend telling you
what's going on. Only facts the clip itself shows or says; never accuse anyone of anything not shown.",
 "question": "a short 'who is right?' style question for the end card (max 22 characters)",
 "options": ["option 1 (max 16 characters)", "option 2 (max 16 characters)"]}}"""
    m = re.search(r"\{.*\}", complete(cfg, prompt, max_tokens=4000), re.S)
    d = json.loads(m.group(0)) if m else {}
    opts = (d.get("options") or ["", ""]) + ["", ""]
    _, fixed, _ = captions.proofread([], lang, cfg, f"{credit} clip",
                                     {"backstory": str(d.get("backstory") or "")[:80],
                                      "question": str(d.get("question") or "")[:30],
                                      "o1": str(opts[0])[:22], "o2": str(opts[1])[:22]})
    return {"backstory": fixed.get("backstory", ""),
            "verdict": {"question": fixed.get("question", ""),
                        "options": [x for x in (fixed.get("o1"), fixed.get("o2")) if x]}}


def extras(hook, credit, words, lang, cfg):
    """style dict for edit.render, or None when the owner switched the extra edits off."""
    if not switch("edit_style"):
        return None
    style = dict(VISUAL)
    try:
        style.update(ai_texts(hook, credit, words, lang, cfg))
    except Exception as e:
        print("style texts failed (clip still gets the visual edits):", str(e)[:150])
    return style
