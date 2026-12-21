"""Caption quality: every subtitle and on-screen text is checked before it goes on a video.

Owner's rule (21 Dec 2026): be extra careful with English and above all Serbian subtitles and captions.
Two layers:
1. Rules (always, no AI): Serbian Cyrillic → latinica, Whisper's well-known made-up lines removed
   ("Hvala na gledanju", "Thanks for watching", "Titlovi …"), stuck repeats collapsed.
2. AI proofreading (switch `caption_check`): the AI gets the numbered words of the subtitle plus the hook,
   title and caption, and returns only corrections (misheard words, wrong č/ć/š/ž/đ, names, grammar).
   Timings never change. A reply that changes too much is thrown away (the AI must not rewrite what was said).
If the AI is down the rules still apply and the video is still made.
"""
import json
import re

from .common import load_config, switch

CYR = dict(zip("абвгдђежзијклљмнњопрстћуфхцчџшАБВГДЂЕЖЗИЈКЛЉМНЊОПРСТЋУФХЦЧЏШ",
               ["a", "b", "v", "g", "d", "đ", "e", "ž", "z", "i", "j", "k", "l", "lj", "m", "n", "nj", "o", "p",
                "r", "s", "t", "ć", "u", "f", "h", "c", "č", "dž", "š",
                "A", "B", "V", "G", "D", "Đ", "E", "Ž", "Z", "I", "J", "K", "L", "Lj", "M", "N", "Nj", "O", "P",
                "R", "S", "T", "Ć", "U", "F", "H", "C", "Č", "Dž", "Š"]))

# Whisper invents these over silence or music (learned from subtitle files it was trained on)
HALLUCINATIONS = [
    "hvala na gledanju", "hvala što ste gledali", "hvala sto ste gledali", "hvala vam na pažnji",
    "pretplatite se", "lajkujte i pretplatite se", "titlovi", "titlovao", "prevod", "prevela", "preveo",
    "thanks for watching", "thank you for watching", "please subscribe", "like and subscribe",
    "subtitles by", "amara org", "translated by", "www", "copyright",
]
_H = [h.split() for h in HALLUCINATIONS]


def to_latin(text):
    """Serbian Cyrillic → latinica (Lj/Nj/Dž as two letters; all-caps words stay all caps)."""
    if not re.search("[\u0400-\u04FF]", text or ""):
        return text
    out = "".join(CYR.get(ch, ch) for ch in text)
    return out.upper() if text.isupper() else out


def norm(w):
    return re.sub(r"[^\w]", "", str(w).lower())


def clean_words(words, lang=None):
    """Rule fixes on [(start, end, word, ...)] keeping each tuple's shape and timing."""
    if not words:
        return words
    rows = [list(w) for w in words]
    if lang == "sr":
        for r in rows:
            r[2] = to_latin(r[2])
    n = [norm(r[2]) for r in rows]
    drop = set()
    for i in range(len(rows)):                       # known made-up phrases
        for h in _H:
            if n[i:i + len(h)] == h:
                drop.update(range(i, i + len(h)))
        if "www" in n[i] or n[i].endswith(("com", "org")) and len(n[i]) > 6:
            drop.add(i)
    run = 1                                          # "da da da da da da" → at most 3
    for i in range(1, len(rows)):
        run = run + 1 if n[i] and n[i] == n[i - 1] else 1
        if run > 3:
            drop.add(i)
    return [tuple(r) for i, r in enumerate(rows) if i not in drop and n[i]]


LANG_RULES = {
    "sr": ("Serbian (srpski), written in LATINICA only. Correct spelling with č ć š ž đ (č vs ć and dž vs đ "
           "matter), correct grammar and case endings, natural spoken slang is fine (brate, aj, ajde, šta, "
           "kako, jao), but fix words that are clearly misheard into the word that makes sense in context. "
           "Never write Cyrillic, never switch to Croatian or English spelling."),
    "en": ("English. Fix misheard words into what was clearly said in context, names and game terms spelled "
           "correctly, standard spelling. Keep slang and swearing as said (it is masked later)."),
}


def _ask(cfg, prompt):
    from .llm import complete
    c = dict(cfg)
    models = (cfg.get("captions") or {}).get("models")
    if models:
        c["llm"] = dict(cfg.get("llm") or {}, gemini_models=models)
    txt = complete(c, prompt, max_tokens=3000)
    t = re.sub(r"^```(?:json)?|```$", "", txt.strip(), flags=re.M).strip()
    a, b = t.find("{"), t.rfind("}")
    return json.loads(t[a:b + 1])


def proofread(words, lang, cfg=None, context="", texts=None):
    """AI check of subtitle words + texts (hook, title, caption ...). Returns (words, texts, report)."""
    cfg = cfg or load_config()
    lang = "sr" if lang == "sr" else "en"
    texts = {k: v for k, v in (texts or {}).items() if isinstance(v, str) and v.strip()}
    if lang == "sr":
        texts = {k: to_latin(v) for k, v in texts.items()}
    words = clean_words(words, lang)
    report = {"lang": lang, "words": len(words), "fixed": 0, "dropped": 0, "texts_fixed": [], "ai": False}
    if not switch("caption_check") or not (words or texts):
        return words, texts, report
    numbered = " ".join(f"{i}:{w[2].strip()}" for i, w in enumerate(words))
    prompt = (
        "You proofread the subtitles and on-screen text of a short vertical video before it is posted.\n"
        f"Language: {LANG_RULES[lang]}\nContext (who/what is in the video, names): {context or '-'}\n\n"
        "SUBTITLE WORDS (index:word, as the speech recognizer heard them):\n"
        f"{numbered or '(none)'}\n\n"
        f"TEXTS ON THE VIDEO / IN THE POST: {json.dumps(texts, ensure_ascii=False)}\n\n"
        "Rules: change only what is wrong. Keep the meaning and the speaker's words; do not rewrite, shorten, "
        "translate or make it more polite. A subtitle fix replaces ONE word with one corrected word (or two "
        "words if the recognizer glued them). Drop only words that are clearly noise (not speech). For the "
        "texts, fix spelling, grammar, wrong letters and unnatural phrasing; keep their length, emojis and style.\n"
        'Reply ONLY with JSON: {"fix": {"<index>": "<correct word>"}, "drop": [<index>, ...], '
        '"texts": {"<name>": "<corrected text>"}, "notes": "one short line: what was wrong, or ok"}\n'
        "Only include indexes and texts you changed.")
    try:
        r = _ask(cfg, prompt)
    except Exception as e:                          # AI down: rules only, the video is still made
        print(f"[captions] proofreading skipped: {str(e)[:160]}")
        report["error"] = str(e)[:160]
        return words, texts, report
    fixes = {}
    for k, v in (r.get("fix") or {}).items():
        try:
            i = int(k)
        except ValueError:
            continue
        v = to_latin(str(v).strip()) if lang == "sr" else str(v).strip()
        if 0 <= i < len(words) and v and len(v.split()) <= 2 and len(v) <= 40 and norm(v) != norm(words[i][2]):
            fixes[i] = v
    drops = {int(i) for i in (r.get("drop") or []) if str(i).lstrip("-").isdigit() and 0 <= int(i) < len(words)}
    limit = max(4, int(0.35 * len(words)))
    if len(fixes) > limit or len(drops) > max(3, int(0.25 * len(words))):
        print(f"[captions] AI changed too much ({len(fixes)} fixes, {len(drops)} drops of {len(words)}): ignored")
        report["rejected"] = True
        return words, texts, report
    out = []
    for i, w in enumerate(words):
        if i in drops:
            continue
        if i in fixes:
            keep = w[2][-1] if w[2][-1:] in "?!.," and not fixes[i].endswith(("?", "!", ".", ",")) else ""
            w = (w[0], w[1], " " + fixes[i] + keep, *w[3:])
        out.append(w)
    new_texts = dict(texts)
    for k, v in (r.get("texts") or {}).items():
        if k in texts and isinstance(v, str) and v.strip():
            v = to_latin(v.strip()) if lang == "sr" else v.strip()
            # a proofread must stay close to the original length (no rewrites)
            if 0.6 * len(texts[k]) <= len(v) <= 1.5 * len(texts[k]) + 10 and v != texts[k]:
                new_texts[k] = v
                report["texts_fixed"].append(k)
    report.update(ai=True, fixed=len(fixes), dropped=len(drops), notes=str(r.get("notes", ""))[:200],
                  examples=[f"{words[i][2].strip()} → {v}" for i, v in list(fixes.items())[:6]])
    print(f"[captions] {lang}: {len(fixes)} words fixed, {len(drops)} dropped, texts fixed: "
          f"{report['texts_fixed'] or '-'} · {report['notes']}")
    return out, new_texts, report


def proofread_text(text, lang, cfg=None, context="", name="script"):
    """Proofread one text (a narration script) before it is spoken and shown. Returns the text."""
    _, t, _ = proofread([], lang, cfg, context, {name: text})
    return t.get(name, text)


SR_HINT = re.compile(r"[čćšžđČĆŠŽĐ]|\b(je|da|se|na|što|šta|kad|kako|nije|brate|ovo|ali|samo|sve|mi|ti)\b", re.I)
SKIP_KEYS = {"url", "id", "image", "prompt", "image_prompt", "style", "voice", "lang", "language", "format",
             "tags", "hashtags", "source", "category", "color", "emoji", "answer_index"}


def guess_lang(text):
    hits = len(SR_HINT.findall(text or ""))
    return "sr" if hits >= max(2, len((text or "").split()) * 0.06) else "en"


def proofread_json(data, cfg=None, lang=None, context=""):
    """Proofread every text inside an AI reply (dicts/lists of strings) before it is drawn, spoken or posted.
    Keys that are not text for people (urls, ids, image prompts …) are left alone."""
    leaves = {}

    def walk(x, path):
        if isinstance(x, dict):
            for k, v in x.items():
                if str(k).lower() not in SKIP_KEYS:
                    walk(v, path + [k])
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, path + [i])
        elif isinstance(x, str) and len(x.strip()) >= 3 and not x.startswith("http"):
            leaves[".".join(map(str, path)) or "text"] = (path, x)

    walk(data, [])
    if not leaves:
        return data
    lang = lang or guess_lang(" ".join(v for _, v in leaves.values()))
    _, fixed, rep = proofread([], lang, cfg, context, {k: v for k, (_, v) in leaves.items()})
    for k in rep.get("texts_fixed") or []:
        path, _ = leaves[k]
        ref = data
        for p in path[:-1]:
            ref = ref[p]
        ref[path[-1]] = fixed[k]
    if lang == "sr":                                 # latinica everywhere, even if the AI check was off
        for k, (path, v) in leaves.items():
            if k not in (rep.get("texts_fixed") or []) and re.search("[\u0400-\u04FF]", v):
                ref = data
                for p in path[:-1]:
                    ref = ref[p]
                ref[path[-1]] = to_latin(v)
    return data
