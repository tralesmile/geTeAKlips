"""Original short-video formats (added 18 Dec 2026), made from scratch every time:

  quiz   - "Pogodi igrača": guess the footballer from 3 clues (Serbian), countdown, reveal.
  wyr    - "Would you rather": 3 rounds in English, comment your picks.
  story  - narrated original story over muted gameplay ("Priča" in Serbian / English).

The AI writes the text (clipper/llm.py), a free neural voice reads it (clipper/voice.py),
cards are drawn with Pillow, ffmpeg builds the video, then it posts like any other slot.
A slot uses one with `kind: quiz | wyr | story` (+ `language: sr | en`) in config.yaml.
Every post is logged to state/posts.json (streamer = the format name), so stats and the
Clip Studio dashboard compare it with the other content.

Manual test without posting: `python -m clipper.formats <slot> --render-only`.
"""
import json
import os
import random
import re
import sys
import time
import uuid
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont

from . import bg, edit, voice
from .common import ROOT, WORK, log_error, run

STATE = ROOT / "state" / "formats.json"
FONT_HEAVY = str(ROOT / "fonts" / "ArchivoBlack-Regular.ttf")
FONT_BODY = str(ROOT / "fonts" / "Montserrat.ttf")
W, H = 1080, 1920


# ── state / AI ─────────────────────────────────────────────────────────

def load_state():
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def save_state(st):
    STATE.write_text(json.dumps(st, indent=1, ensure_ascii=False))


def ask(cfg, prompt, tries=3, proofread=True):
    from .llm import complete
    for attempt in range(tries):
        text = complete(cfg, prompt, 8000)
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            try:
                data = json.loads(m.group(0))
            except ValueError:
                data = None
            if data is not None:
                if proofread:                    # owner's rule: every text checked before it is used
                    from .captions import proofread_json
                    data = proofread_json(data, cfg)
                return data
        print(f"AI reply not usable (attempt {attempt + 1}): {text[:300]}")
    raise RuntimeError("AI did not return usable JSON")


QUIZ_PROMPT = """Praviš kratak fudbalski kviz "Pogodi igrača" za Balkansku publiku (Makedonija, Srbija).
Izaberi JEDNOG poznatog fudbalera (aktivnog ili legendu): mešaj svetske zvezde i igrače sa Balkana
(Srbija, Hrvatska, Makedonija, BiH, Crna Gora, Slovenija). Ne biraj ove (već korišćeni): {used}

Napiši 3 traga od TEŽEG ka LAKŠEM. Samo opštepoznate, proverljive činjenice (klubovi, reprezentacija,
trofeji, pozicija, nadimak). Prvi trag ne sme da oda ime. Svaki trag max 70 znakova. Srpski, LATINICOM.
Ako nisi 100% siguran u neku činjenicu, ne koristi je.

Vrati SAMO JSON:
{{"answer": "Ime Prezime", "clues": ["trag 1", "trag 2", "trag 3"],
  "fact": "zanimljivost o igraču, max 90 znakova",
  "title": "naslov za YouTube Shorts, max 70 znakova, počinje sa 'Pogodi igrača'",
  "caption": "1-2 rečenice + pitanje za komentare", "hashtags": "#fudbal #kviz ... (5 tagova)"}}"""

QUIZ_CHECK = """Proveri činjenice. Igrač: {answer}. Tragovi: {clues}. Zanimljivost: {fact}
Da li je SVE tačno za tog igrača? Vrati SAMO JSON: {{"ok": true|false, "wrong": "šta nije tačno"}}"""

WYR_PROMPT = """Write a "Would you rather" short for a US audience aged 16-30 (gaming, streamers, money,
food, school, everyday life). 3 rounds, each with two options that are genuinely hard to choose
between and fun to argue about in the comments. Family-friendly, no politics, no violence.
Each option max 45 characters. Avoid these used ones: {used}

Return ONLY JSON:
{{"rounds": [["option A", "option B"], ["...", "..."], ["...", "..."]],
  "title": "max 60 chars", "caption": "1 sentence + ask to comment their picks", "hashtags": "#wouldyourather ... (5)"}}"""

STORY_PROMPT = {
    "sr": """Napiši ORIGINALNU kratku priču u prvom licu za narirani video (60 sekundi), za publiku sa Balkana.
Tema iz svakodnevnog balkanskog života: porodica, slava, svekrva/punac, komšije, svadba, posao, gazda,
diaspora, Nova godina, nasledstvo, kafana. Mora imati jaku prvu rečenicu (udica), rast napetosti i
neočekivan obrt na kraju. Smešno ili dramatično, bez seksa, nasilja i stvarnih imena poznatih ljudi.
140-170 reči, Srpski, LATINICOM, kratke rečenice, prirodan govor. Ne ponavljaj ove teme: {used}

Vrati SAMO JSON:
{{"title": "udica za ekran, max 7 reči", "story": "tekst priče",
  "caption": "1 rečenica + pitanje za komentare (npr. 'Šta biste vi uradili?')",
  "hashtags": "#prica #balkan ... (5 tagova)", "topic": "tema u 3 reči"}}""",
    "en": """Write an ORIGINAL first-person story for a 60-second narrated video (US audience).
Style of the best "Am I wrong?" / petty revenge / family drama stories: a strong first sentence hook,
rising tension, and an unexpected twist at the end. Funny or dramatic, no sex, no violence, no real
celebrities. 150-175 words, short spoken sentences. Don't repeat these topics: {used}

Return ONLY JSON:
{{"title": "on-screen hook, max 7 words", "story": "the story text",
  "caption": "1 sentence + a question for comments (e.g. 'Was I wrong?')",
  "hashtags": "#storytime ... (5)", "topic": "topic in 3 words"}}""",
}


# ── drawing ────────────────────────────────────────────────────────────

THEMES = [((10, 52, 32), (16, 92, 54), (255, 214, 64)),      # pitch green, gold
          ((18, 26, 52), (34, 56, 112), (120, 200, 255)),      # night blue, sky
          ((44, 14, 30), (92, 26, 56), (255, 150, 90))]         # wine, orange


def font(path, size):
    f = ImageFont.truetype(path, size)
    if path == FONT_BODY:                 # Montserrat is a variable font: use a bold weight
        try:
            f.set_variation_by_axes([650])
        except Exception:
            pass
    return f


def wrap(draw, text, f, width):
    lines, cur = [], ""
    for word in text.split():
        test = f"{cur} {word}".strip()
        if draw.textlength(test, font=f) <= width or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = word
    return lines + ([cur] if cur else [])


def fitted(draw, text, path, width, max_lines, start, minimum=40):
    size = start
    while size > minimum:
        f = font(path, size)
        lines = wrap(draw, text, f, width)
        if len(lines) <= max_lines and all(draw.textlength(l, font=f) <= width for l in lines):
            return f, lines
        size -= 4
    f = font(path, minimum)
    return f, wrap(draw, text, f, width)[:max_lines]


def centered(draw, lines, f, y, fill, line_h=None, stroke=0):
    line_h = line_h or int(f.size * 1.2)
    for i, l in enumerate(lines):
        w = draw.textlength(l, font=f)
        draw.text(((W - w) / 2, y + i * line_h), l, font=f, fill=fill,
                  stroke_width=stroke, stroke_fill=(0, 0, 0))
    return y + len(lines) * line_h


def pitch(theme, lines=True):
    """Dark football-pitch background with faint lines (lines=False: only the colours, for other quiz topics)."""
    top, bottom, _ = theme
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    if not lines:
        return img
    line = tuple(min(255, c + 28) for c in bottom)
    d.rectangle([60, 120, W - 60, H - 120], outline=line, width=4)
    d.line([(60, H // 2), (W - 60, H // 2)], fill=line, width=4)
    d.ellipse([W // 2 - 170, H // 2 - 170, W // 2 + 170, H // 2 + 170], outline=line, width=4)
    d.rectangle([W // 2 - 260, 120, W // 2 + 260, 420], outline=line, width=4)
    d.rectangle([W // 2 - 260, H - 420, W // 2 + 260, H - 120], outline=line, width=4)
    return img


def panel(d, box, fill, radius=34):
    d.rounded_rectangle(box, radius=radius, fill=fill)


QUIZ_TEXT = {   # words on the quiz cards; "head" can be replaced per quiz (Create page)
    "sr": {"head": "POGODI IGRAČA", "intro": ["3 TRAGA", "3 SEKUNDE"], "sub": "Koliko brzo ćeš pogoditi?", "answer": "ODGOVOR",
           "outro": "Da li si pogodio? Piši u komentar!", "say": "Pogodi igrača iz tri traga. Imaš tri sekunde posle poslednjeg!",
           "clue": "Trag {n}. {text}", "reveal": "To je {answer}! {fact}"},
    "en": {"head": "GUESS WHO", "intro": ["3 CLUES", "3 SECONDS"], "sub": "How fast can you get it?", "answer": "ANSWER",
           "outro": "Did you get it? Comment below!", "say": "Three clues. You have three seconds after the last one!",
           "clue": "Clue {n}. {text}", "reveal": "It's {answer}! {fact}"},
}


def quiz_card(theme, q, shown, stage, handle, count=None):
    """stage: intro | clue | count | reveal | outro"""
    txt = q.get("txt") or QUIZ_TEXT["sr"]
    img = pitch(theme, not txt.get("plain"))
    d = ImageDraw.Draw(img)
    accent = theme[2]
    panel(d, (140, 170, W - 140, 300), accent)
    f, head = fitted(d, txt["head"], FONT_HEAVY, W - 330, 1, 64, 30)
    centered(d, head, f, 196 + (64 - f.size) // 2, (20, 20, 20))
    y = 380
    for i, clue in enumerate(q["clues"][:shown]):
        panel(d, (90, y, W - 90, y + 250), (12, 16, 22))
        d.ellipse((120, y + 30, 200, y + 110), fill=accent)
        num = font(FONT_HEAVY, 52)
        d.text((160 - d.textlength(str(i + 1), font=num) / 2, y + 36), str(i + 1), font=num, fill=(20, 20, 20))
        for size in range(58, 33, -4):                # biggest letters that stay inside the box
            cf, lines = fitted(d, clue, FONT_BODY, W - 340, 5, size, 34)
            lh = int(cf.size * 1.22)
            if len(lines) * lh <= 226:
                break
        ty = y + (250 - len(lines) * lh) / 2
        for l in lines:
            d.text((230, ty), l, font=cf, fill=(245, 245, 245))
            ty += lh
        y += 280
    if stage == "count" and count:
        f = font(FONT_HEAVY, 300)
        centered(d, [str(count)], f, 1260, accent, stroke=10)
    if stage == "intro":
        f = font(FONT_HEAVY, 76)
        centered(d, txt["intro"], f, 820, (255, 255, 255), stroke=6)
        f2 = font(FONT_BODY, 46)
        centered(d, [txt["sub"]], f2, 1050, (230, 230, 230))
    if stage in ("reveal", "outro"):
        panel(d, (70, 1220, W - 70, 1700), (255, 255, 255))
        f2 = font(FONT_BODY, 44)
        centered(d, [txt["answer"]], f2, 1250, (90, 90, 90))
        af, alines = fitted(d, q["answer"].upper(), FONT_HEAVY, W - 200, 2, 104, 60)
        yy = centered(d, alines, af, 1320, (20, 20, 20))
        ff, flines = fitted(d, q.get("fact", ""), FONT_BODY, W - 220, 3, 40, 32)
        centered(d, flines, ff, yy + 20, (60, 60, 60))
    if stage == "outro":
        f = font(FONT_HEAVY, 54)
        centered(d, [txt["outro"]], font(FONT_HEAVY, 42), 1735, accent, stroke=4)
    if handle:
        centered(d, [handle], font(FONT_BODY, 34), H - 70, (220, 220, 220))
    return img


def wyr_card(theme, a, b, rnd, total, count=None, handle="", lang="en"):
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, H // 2), fill=(214, 48, 64))
    d.rectangle((0, H // 2, W, H), fill=(40, 96, 220))
    tf = font(FONT_HEAVY, 52)
    centered(d, [f"{'ŠTA BI RADIJE' if lang == 'sr' else 'WOULD YOU RATHER'}  {rnd}/{total}"], tf, 140, (255, 255, 255), stroke=4)
    for text, (y0, y1) in ((a, (240, H // 2 - 60)), (b, (H // 2 + 60, H - 200))):
        f, lines = fitted(d, text, FONT_HEAVY, W - 160, 4, 92, 50)
        lh = int(f.size * 1.18)
        centered(d, lines, f, y0 + (y1 - y0 - len(lines) * lh) / 2, (255, 255, 255), lh, stroke=5)
    d.ellipse((W // 2 - 95, H // 2 - 95, W // 2 + 95, H // 2 + 95), fill=(255, 255, 255))
    of = font(FONT_HEAVY, 64)
    centered(d, [("ILI" if lang == "sr" else "OR") if not count else str(count)], of, H // 2 - 40, (20, 20, 20))
    if handle:
        centered(d, [handle], font(FONT_BODY, 34), H - 90, (235, 235, 235))
    return img


# ── video building blocks ──────────────────────────────────────────────

def segment(img, audio, dur, out):
    """One still card for `dur` seconds with optional audio (padded with silence)."""
    png = str(out) + ".png"
    img.save(png)
    cmd = ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", "30", "-i", png]
    if audio:
        cmd += ["-i", str(audio), "-filter_complex", "[1:a]apad,aresample=48000[a]", "-map", "0:v", "-map", "[a]"]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "1:a"]
    cmd += ["-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-r", "30", "-c:a", "aac", "-b:a", "160k", "-ac", "2", str(out)]
    run(cmd, timeout=600)
    return out


def tick(path, freq=880, length=0.09):
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=f={freq}:d={length}",
         "-af", "volume=0.6", "-ar", "48000", str(path)], timeout=60)
    return path


def concat(parts, out):
    lst = Path(str(out) + ".txt")
    lst.write_text("".join(f"file '{Path(p).resolve()}'\n" for p in parts))
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
         "-af", "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", str(out)],
        timeout=900)
    return out


def say(text, lang, folder, name, rate="+6%"):
    mp3 = folder / f"{name}.mp3"
    try:
        voice.gemini_speak(text, lang, str(mp3), "Orus")
    except Exception as e:
        print(f"[voice] gemini voice failed, using edge: {e}")
        voice.speak(text, VOICE_OF.get(lang) or voice.VOICES[lang][0], str(mp3), rate)
    return mp3, voice.duration(str(mp3))


VOICE_OF = {}


# ── the formats ────────────────────────────────────────────────────────

def make_quiz(cfg, acct, folder, state):
    used = state.get("quiz_used", [])[-80:]
    for _ in range(3):
        q = ask(cfg, QUIZ_PROMPT.format(used=", ".join(used) or "-"))
        if q.get("answer") in used or len(q.get("clues", [])) < 3:
            continue
        chk = ask(cfg, QUIZ_CHECK.format(answer=q["answer"], clues=json.dumps(q["clues"], ensure_ascii=False),
                                         fact=q.get("fact", "")))
        if chk.get("ok") is True:
            break
        print(f"quiz rejected by fact check: {chk.get('wrong')}")
    else:
        raise RuntimeError("no quiz passed the fact check")
    out = render_quiz(q, "sr", acct.get("handle", ""), folder)
    state.setdefault("quiz_used", []).append(q["answer"])
    title = unique_title(state, q.get("title"), f"Pogodi igrača iz 3 traga #{len(state.get('titles_used', [])) + 1}")
    return out, {"title": title, "caption": f"{q.get('caption', '')}\n{q.get('hashtags', '#fudbal #kviz')}".strip(),
                 "hook": title, "comment": "Koji trag te je odao? 👇", "category": "17", "topic": q["answer"]}


def render_quiz(q, lang, handle, folder):
    """Quiz video from finished texts: q = {clues[3], answer, fact, optional txt (see QUIZ_TEXT)}."""
    txt = q["txt"] = dict(QUIZ_TEXT[lang], **(q.get("txt") or {}))
    theme, parts = random.choice(THEMES), []
    VOICE_OF[lang] = random.choice(voice.VOICES[lang])
    a, d = say(txt["say"], lang, folder, "intro")
    parts.append(segment(quiz_card(theme, q, 0, "intro", handle), a, d + 0.3, folder / "p0.mp4"))
    for i, clue in enumerate(q["clues"][:3]):
        a, d = say(txt["clue"].format(n=i + 1, text=clue), lang, folder, f"c{i}")
        parts.append(segment(quiz_card(theme, q, i + 1, "clue", handle), a, d + 0.6, folder / f"p{i + 1}.mp4"))
    t = tick(folder / "tick.wav")
    for n in (3, 2, 1):
        parts.append(segment(quiz_card(theme, q, 3, "count", handle, n), t, 1.0, folder / f"n{n}.mp4"))
    a, d = say(txt["reveal"].format(answer=q["answer"], fact=q.get("fact", "")), lang, folder, "reveal")
    parts.append(segment(quiz_card(theme, q, 3, "reveal", handle), a, d + 0.4, folder / "r.mp4"))
    a, d = say(txt["outro"], lang, folder, "outro")
    parts.append(segment(quiz_card(theme, q, 3, "outro", handle), a, d + 0.8, folder / "o.mp4"))
    return concat(parts, folder / "quiz.mp4")


def unique_title(state, title, fallback):
    """Never repeat a title (owner, 25 Dec: "The Hardest Would You Rather Ever" went out 3 times)."""
    used = state.setdefault("titles_used", [])
    if not title or title.lower() in (u.lower() for u in used):
        title = fallback
    used.append(title)
    del used[:-200]
    return title


def make_wyr(cfg, acct, folder, state):
    used = state.get("wyr_used", [])[-60:]
    w = ask(cfg, WYR_PROMPT.format(used="; ".join(used) or "-"))
    rounds = [r for r in w.get("rounds", []) if isinstance(r, list) and len(r) == 2][:3]
    if len(rounds) < 3:
        raise RuntimeError("would-you-rather reply had fewer than 3 rounds")
    out = render_wyr(rounds, "en", acct.get("handle", ""), folder)
    state.setdefault("wyr_used", []).extend(f"{x} / {y}" for x, y in rounds)
    title = unique_title(state, w.get("title"), f"Would you rather {rounds[0][0]}?"[:70])
    return out, {"title": title, "caption": f"{w.get('caption', '')}\n{w.get('hashtags', '#wouldyourather')}".strip(),
                 "hook": title, "comment": "Drop your 3 picks 👇 (e.g. red, blue, red)", "category": "24",
                 "topic": rounds[0][0]}


def render_wyr(rounds, lang, handle, folder):
    """'Would you rather' video from 3 finished rounds [[A, B], ...]."""
    theme, parts = random.choice(THEMES), []
    VOICE_OF[lang] = random.choice(voice.VOICES[lang])
    line = "Šta bi radije: {a}... ili {b}?" if lang == "sr" else "Would you rather {a}... or {b}?"
    end = ("Napiši svoja tri izbora. Crveno ili plavo?", "Napiši svoja 3 izbora", "Crveno ili plavo?") if lang == "sr" else \
        ("Comment your three picks. Red or blue?", "Comment your 3 picks", "Red or blue?")
    t = tick(folder / "tick.wav")
    for i, (a_txt, b_txt) in enumerate(rounds):
        a, d = say(line.format(a=a_txt, b=b_txt), lang, folder, f"r{i}", "+4%")
        parts.append(segment(wyr_card(theme, a_txt, b_txt, i + 1, 3, handle=handle, lang=lang), a, d + 0.3, folder / f"q{i}.mp4"))
        for n in (3, 2, 1):
            parts.append(segment(wyr_card(theme, a_txt, b_txt, i + 1, 3, n, handle, lang), t, 0.8, folder / f"q{i}n{n}.mp4"))
    a, d = say(end[0], lang, folder, "outro")
    parts.append(segment(wyr_card(theme, end[1], end[2], 3, 3, handle=handle, lang=lang), a, d + 0.8,
                         folder / "o.mp4"))
    return concat(parts, folder / "wyr.mp4")


def make_story(cfg, acct, folder, state):
    lang = acct.get("language", "sr")
    used = state.get(f"story_used_{lang}", [])[-40:]
    s = ask(cfg, STORY_PROMPT[lang].format(used="; ".join(used) or "-"))
    text, title = s["story"].strip(), s.get("title", "").strip()
    out = render_story(text, title, lang, acct.get("handle", ""), folder)
    state.setdefault(f"story_used_{lang}", []).append(s.get("topic") or title)
    note = "Izmišljena priča." if lang == "sr" else "Fictional story."
    return out, {"title": title or ("Priča" if lang == "sr" else "Storytime"),
                 "caption": f"{s.get('caption', '')} {note}\n{s.get('hashtags', '')}".strip(),
                 "hook": title, "category": "24", "topic": s.get("topic") or title,
                 "comment": "Šta biste vi uradili? 👇" if lang == "sr" else "What would you have done? 👇"}


def render_story(text, title, lang, handle, folder):
    """Narrated story over muted gameplay from finished texts."""
    mp3 = folder / "story.mp3"
    words = voice.speak_best(text, lang, str(mp3))
    dur = voice.duration(str(mp3)) + 0.8
    back = bg.pick(folder / "bg.mp4", dur)
    ass = folder / "story.ass"
    edit.write_ass(ass, words, title, handle, dur, "gameplay", 3.2)
    out = folder / "story.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-stream_loop", "-1", "-i", str(back), "-i", str(mp3),
         "-filter_complex",
         f"[0:v]scale=1080:1920,setsar=1,subtitles=filename='{ass.resolve()}':fontsdir='{edit.FONT_DIR}'[v];"
         "[1:a]apad,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]",
         "-map", "[v]", "-map", "[a]", "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "medium", "-crf", "21",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", str(out)], timeout=1500)
    return out


def make_toon(cfg, acct, folder, state):
    from . import toons
    return toons.make(cfg, acct, folder, state)


def make_chat(cfg, acct, folder, state):
    from . import chats
    return chats.make(cfg, acct, folder, state)


MAKERS = {"quiz": make_quiz, "wyr": make_wyr, "story": make_story, "toon": make_toon, "chat": make_chat}


# ── posting ────────────────────────────────────────────────────────────

def upload(user, platforms, video, meta, cfg, slot):
    from . import direct
    done = {}
    platforms, done = direct.try_instagram(cfg, slot, list(platforms), video=str(video), caption=meta["caption"],
                                           comment=meta.get("comment", ""), cover_ms=800)
    if not platforms:
        return direct.Resp({"instagram": done["instagram"].get("link") or ""}), done
    yt_title = (meta["title"][:88] + " #shorts")[:100]
    data = [("user", user), ("title", meta["caption"][:280]), ("tiktok_title", meta["caption"][:2200]),
            ("instagram_title", meta["caption"][:2200]), ("youtube_title", yt_title),
            ("youtube_description", meta["caption"]), ("privacyStatus", "public"),
            ("categoryId", meta.get("category", "24")), ("media_type", "REELS"), ("share_to_feed", "true"),
            ("first_comment", meta.get("comment", "")), ("thumb_offset", "800"), ("cover_timestamp", "800")]
    if (cfg["posting"]["profiles"].get(slot) or {}).get("kind") == "toon":
        # animated stories, cars, What if: made with AI pictures and AI voice. Platforms require the AI label
        # (TikTok held back a car video on 23 Dec without it). One flag covers TikTok, YouTube, Instagram, Threads, X.
        data += [("is_ai_generated", "true"), ("facebook_is_ai_generated", "true")]
    data += [("platform[]", p) for p in platforms]
    with open(video, "rb") as f:
        r = requests.post("https://api.upload-post.com/api/upload",
                          headers={"Authorization": f"Apikey {os.environ['UPLOAD_POST_API_KEY']}",
                                   "Idempotency-Key": str(uuid.uuid4())},
                          data=data, files={"video": (Path(video).name, f, "video/mp4")}, timeout=600)
    print(f"[{slot}] upload:", r.status_code, r.text[:400])
    return r, done


def make(profile, acct, cfg):
    kind = acct["kind"]
    folder = WORK / f"fmt_{profile}_{int(time.time())}"
    folder.mkdir(parents=True, exist_ok=True)
    state = load_state()
    acct = dict(acct, slot=profile)
    video, meta = MAKERS[kind](cfg, acct, folder, state)
    return video, meta, state


def make_and_post(profile, acct, cfg):
    from .post import log_post, DIRECT_IDS
    from .common import switch
    if not switch("formats"):
        print(f"[{profile}] new formats switched off in Clip Studio")
        return False
    try:
        video, meta, state = make(profile, acct, cfg)
    except Exception as e:
        log_error(f"post/{profile}", f"{acct['kind']} video: {e}")
        print(f"[{profile}] could not make the video: {e}")
        return False
    user = acct.get("upload_user", profile)
    resp, done = upload(user, acct["platforms"], video, meta, cfg, profile)
    if resp.status_code >= 300:
        log_error(f"post/{profile}", f"upload {resp.status_code}: {resp.text[:300]}")
        return False
    DIRECT_IDS.clear()
    DIRECT_IDS.update({k: {"acc": v.get("acc"), "id": v.get("id")} for k, v in done.items()})
    name = f"{int(time.time())}_{acct['kind']}_{profile}"
    log_post(name, {"streamer": acct["kind"], "hook": meta["hook"], "title": meta["title"],
                    "layout": acct["kind"], "source": meta.get("topic")}, resp, acct["platforms"],
             profile=profile, user=user, extra_links={k: v.get("link") for k, v in done.items()})
    save_state(state)
    return True


def main():
    """python -m clipper.formats <slot> [--render-only]: make one video now (and post unless render-only)."""
    from .common import load_config
    from .post import profiles
    cfg = load_config()
    slot = sys.argv[1]
    if slot in ("chat_sr", "chat_en"):      # samples, not a posting slot
        acct = {"kind": "chat", "language": slot[-2:]}
        sys.argv.append("--render-only")
    else:
        acct = profiles(cfg)[slot]
    if "--render-only" in sys.argv:
        video, meta, _ = make(slot, acct, cfg)
        print(json.dumps(meta, ensure_ascii=False, indent=1))
        print("VIDEO", video)
        return
    if not make_and_post(slot, acct, cfg):
        raise SystemExit("not posted")


if __name__ == "__main__":
    main()
