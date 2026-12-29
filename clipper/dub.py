"""Funny Serbian dubs of old public-domain cartoons for Biciklom YouTube (owner, 26 Dec 2026).

Only cartoons whose US copyright has ended (config `cartoon_dubs.cartoons`, from the public-domain lists).
Never Tom & Jerry, Scooby-Doo or other cartoons someone still owns.

For each cartoon:
  1. find it on the Internet Archive and download one MP4;
  2. Whisper (word timings) finds every speech turn; turns are split at pauses so two characters are never one
     piece; the 25-30 s window with the most talking is picked;
  3. Gemini WATCHES AND HEARS that window: who talks in each turn (mouth moving or off-screen narrator), the
     voice heard (man / woman / child), what happens and the visual gags with their times;
  4. comedy, in 3 steps (owner, 26 Dec: "push your limits"): 6 story ideas for this exact scene (inspired by
     `dub_premises.txt`, our bank of everyday Balkan situations) -> a judge picks the funniest -> the script
     is written line by line on the mouth timings, with a punchline at the end;
  5. a strict "Balkan comedy editor + Serbian lector" AI scores it (funny 8+, Serbian 8+ needed); rewritten with
     its notes up to 3 times; crude words and lines too long for their mouth time always fail;
     captions.proofread_json checks the text;
  6. every character gets its own Gemini voice matching the voice heard (man / woman / child, narrator fixed),
     acted with the line's emotion. A line that is longer than the mouth time is shortened by the AI and spoken
     again, then slightly sped up, so the voice never keeps talking after the mouth stops;
  7. the original voices are removed (Demucs), music and sound effects stay;
  8. vertical 9:16 video: the cartoon in the middle, hook on top, coloured subtitles per character;
  9. final check: Gemini watches and hears the FINISHED dub and scores sync + right voices + funny.
     A clip that fails is not used.

  python -m clipper.dub            # samples: COUNT (3) clips -> GitHub release "samples"
  python -m clipper.dub queue      # tops up Biciklom YouTube's queue (streamer name "crtaci") to queue_target
"""
import base64
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

import requests

from . import captions, voice
from .common import ROOT, WORK, clip_streamer, load_config, log_error, queue_assets, run
from .llm import GEMINI_MODELS, complete, gemini_request, reply_text

REPO = os.environ.get("GITHUB_REPOSITORY", "tralesmile/geTeAKlips")
IA = "https://archive.org"
W, H = 1080, 1920
FONT_DIR = ROOT / "fonts"
FONT = "Archivo Black"
STATE = ROOT / "state" / "dubs.json"
NAME = "crtaci"
NARRATOR = {"male": "Charon", "female": "Aoede"}
VOICES = {"male": ["Fenrir", "Puck", "Algenib", "Orus", "Enceladus", "Iapetus"],
          "female": ["Kore", "Leda", "Zephyr", "Despina"],
          "child": ["Leda", "Puck", "Zephyr"]}
RUDE = r"\b(kur[čc]\w*|pi[čc]k\w*|jeb\w*|sjeb\w*|zajeb\w*|govn\w*|sran\w*|dupe|guzic\w*|kurv\w*|pederu?)\b"
COLOURS = ["&H004DE1FF", "&H00FFC04D", "&H007CFF6B", "&H00B48CFF", "&H006B8CFF"]   # ASS &HBBGGRR
WPS = 2.2            # words per second our acted Serbian voices manage


def jtext(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ValueError("no JSON in AI reply")
    raw = m.group(0)
    try:
        return json.loads(raw)
    except ValueError:
        return json.loads(re.sub(r",\s*([}\]])", r"\1", raw.replace("“", '"').replace("”", '"')))


def gemini_video(clip, prompt, tokens=6000):
    """Gemini watches AND hears a clip (vision call, as safety.py does)."""
    small = Path(str(clip) + ".small.mp4")
    run(["ffmpeg", "-y", "-v", "error", "-i", clip, "-vf", "scale=480:-2", "-r", "15", "-c:v", "libx264",
         "-crf", "30", "-preset", "veryfast", "-c:a", "aac", "-b:a", "64k", small])
    data = base64.b64encode(small.read_bytes()).decode()
    body = {"contents": [{"role": "user", "parts": [{"inlineData": {"mimeType": "video/mp4", "data": data}},
                                                    {"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": tokens, "temperature": 0.2}}
    from . import llm
    last = ""
    for round_ in range(2):
        with llm.no_wait():      # a busy key is skipped at once (26 Dec: waiting 35 s per key took 43 min)
            for model in GEMINI_MODELS:
                try:
                    r = gemini_request(body, model, timeout=int(os.environ.get("GEMINI_TIMEOUT") or 240))
                    if r is not None and r.status_code < 300:
                        return jtext(reply_text(r.json()))
                    last = f"{model}: {getattr(r, 'status_code', '')} {getattr(r, 'text', '')[:150]}"
                except Exception as e:
                    last = f"{model}: {e}"
        time.sleep(60)
    raise RuntimeError(f"Gemini video check failed: {last}")


def ask(cfg, prompt, tokens):
    """complete() + JSON, asked twice if the reply is not valid JSON."""
    from . import llm
    for attempt in range(3):
        before = set(llm._dead_keys)
        os.environ["GEMINI_NO_WAIT"] = "1"   # busy Gemini key -> next key / Groq / Claude at once (27 Dec: 30 min waits)
        try:
            return jtext(complete(cfg, prompt + ("\n\nVAŽNO: odgovori ISPRAVNIM JSON-om." if attempt else ""),
                                  max_tokens=tokens))
        except ValueError as e:
            err = e
        finally:
            os.environ.pop("GEMINI_NO_WAIT", None)
            llm._dead_keys.difference_update(llm._dead_keys - before)
    raise err


# ── 1. find and download ───────────────────────────────────────────────

def find_video(title):
    """Internet Archive search -> URL of one MP4 (largest under 250 MB) or None."""
    q = " AND ".join(f"title:({w})" for w in re.findall(r"[A-Za-z']{3,}", title)[:5]) + " AND mediatype:movies"
    r = requests.get(f"{IA}/advancedsearch.php", params={"q": q, "fl[]": "identifier", "rows": 8,
                                                         "output": "json"}, timeout=60)
    for doc in r.json().get("response", {}).get("docs", []):
        ident = doc["identifier"]
        try:
            files = requests.get(f"{IA}/metadata/{ident}", timeout=60).json().get("files", [])
        except (requests.RequestException, ValueError):
            continue
        mp4 = [f for f in files if f.get("name", "").lower().endswith(".mp4")
               and 3e6 < int(f.get("size") or 0) < 250e6]
        if mp4:
            best = max(mp4, key=lambda f: int(f["size"]))
            return f"{IA}/download/{ident}/{requests.utils.quote(best['name'])}", ident
    return None, None


def download(url, out):
    run(["curl", "-sSL", "--fail", "--retry", "3", "--max-time", "900", "-o", out, url], timeout=960)
    return out


# ── 2. speech turns ────────────────────────────────────────────────────

def speech(video):
    """Speech turns from word timings: a pause of 0.35 s or more starts a new turn (usually another speaker)."""
    from .analyze import load_audio_16k, whisper_model
    segs, _ = whisper_model("base").transcribe(load_audio_16k(str(video)), language="en", vad_filter=True,
                                               word_timestamps=True)
    turns = []
    for s in segs:
        words = [w for w in (s.words or []) if w.end > w.start]
        if not words:
            continue
        cur = [words[0]]
        for w in words[1:]:
            if w.start - cur[-1].end >= 0.35:
                turns.append(cur)
                cur = []
            cur.append(w)
        turns.append(cur)
    out = []
    for t in turns:
        a, b, text = t[0].start, t[-1].end, "".join(w.word for w in t).strip()
        if out and b - a < 0.5 and a - out[-1][1] < 0.2:       # tiny bit right after: same turn
            out[-1] = (out[-1][0], round(b, 2), out[-1][2] + " " + text)
        elif b - a >= 0.4:
            out.append((round(a, 2), round(b, 2), text))
    return out


def windows(segs, total, length=28, count=3):
    """Non-overlapping windows with the most talking (skipping opening titles and end card)."""
    cands = []
    for s0, _, _ in segs:
        start = max(0.0, s0 - 0.4)
        if start < 15 or start + length > total - 10:
            continue
        inside = [s for s in segs if s[0] >= start and s[1] <= start + length]
        talk = sum(e - s for s, e, _ in inside)
        if len(inside) >= 4:
            cands.append((talk, start, inside))
    out = []
    for talk, start, inside in sorted(cands, key=lambda c: -c[0]):
        if all(abs(start - o[1]) > length for o in out):
            out.append((talk, start, inside))
        if len(out) == count:
            break
    return out


# ── 3. Gemini watches and hears the scene ──────────────────────────────

LOOK = """You watch AND listen to a {d:.0f}-second scene from an old cartoon ("{title}", {year}). We will replace
the original voices with a funny Serbian dub, so we must know EXACTLY who speaks each piece.
Speech pieces found by Whisper (seconds from the scene start, original words):
{pieces}

For every piece decide, by looking at whose MOUTH MOVES at that moment and by LISTENING to the voice:
- the speaker id (a character on screen), or "N" if nobody on screen moves their mouth (narrator, off-screen
  voice, someone outside the frame) or "S" if it is singing/chanting rather than talk;
- the voice heard: "man", "woman" or "child";
- mouth_on_screen: true only if you can see that character's mouth move.

Answer ONLY with JSON:
{{"characters": [{{"id": "A", "name": "original name if known", "voice": "man" or "woman" or "child",
                  "age": "kid" or "adult" or "old", "looks": "short description", "personality": "in this scene"}}],
  "narrator_voice": "man" or "woman" or "none",
  "speakers": [{{"piece": 0, "speaker": "A" or "N" or "S", "voice": "man/woman/child",
                "mouth_on_screen": true, "action": "what the speaker and the others do while it is said"}}],
  "beats": [{{"t": 3.5, "what": "visual gag or important action at that second (hit, fall, kiss, run, surprise)"}}],
  "scene": "what happens, second by second, in 4-8 short sentences",
  "talking_score": 0-10 (how clearly characters talk on screen with moving mouths),
  "funny_potential": 0-10,
  "safe": true or false (false if violence with weapons, racist caricature or anything a platform would flag)}}"""


def look(clip, title, year, pieces):
    text = "\n".join(f"{i}: {s:.1f}-{e:.1f}s \"{t}\"" for i, (s, e, t) in enumerate(pieces))
    return gemini_video(clip, LOOK.format(d=pieces[-1][1] + 1, title=title, year=year, pieces=text))


# ── 4-5. ideas, script, judge ──────────────────────────────────────────

def bank():
    lines = [l.strip() for l in (ROOT / "clipper" / "dub_premises.txt").read_text(encoding="utf-8").splitlines()]
    return [l for l in lines if l and not l.startswith("#")]


IDEAS = """Ti si glavni pisac najgledanijeg balkanskog kanala sa smešnim sinhronizacijama starih crtaća (kao Bad Lip
Reading, ali na srpskom). Scena iz crtaća "{title}" ({year}), {d:.0f} sekundi:
{scene}
Ko govori i šta radi: {who}
Vizuelne fore u kadru: {beats}

Smisli 6 RAZLIČITIH ideja za priču koja će se staviti preko ove scene. Ideja mora da se uklopi u ono što gledalac
VIDI (pokreti, udarci, izrazi lica), jer je najsmešnije kad nova priča savršeno objasni sliku na neočekivan način.
Dobar humor ovde: svakodnevne balkanske situacije koje je svako doživeo — porodica, komšije, muž i žena, svekrva,
novac, šalter, majstori, dijaspora, kafana, slava. Primeri situacija (ne moraš njih, ali u tom duhu):
{examples}
{season}{learn}Bez politike, bez vređanja naroda i vere, bez prostih reči.

Odgovori SAMO JSON: {{"ideas": [{{"idea": "priča u 1-2 rečenice", "punchline": "poenta na kraju (obrt)",
"why_fits": "kako se slaže sa slikom"}}]}}"""

PICK = """Ti si najstroži urednik humora na Balkanu. Za scenu: {scene}
Ponuđene ideje:
{ideas}
Izaberi 2 koje će NAJVIŠE nasmejati običnog gledaoca iz Srbije/BiH/CG/HR u prve 3 sekunde i imaju najjaču poentu,
i koje se najbolje slažu sa slikom. Odgovori SAMO JSON: {{"best": [index, index], "why": "..."}}"""

WRITE = """Ti si scenarista najsmešnije balkanske sinhronizacije crtaća na YouTube Shorts. Pišeš NOVI srpski dijalog
za stari crtać "{title}" ({year}). Originalni glasovi se brišu; naši glasovi idu TAČNO kad se usta pomeraju.

PRIČA (drži se nje): {idea}
POENTA na kraju: {punchline}

Scena: {scene}
Vizuelne fore: {beats}
Likovi: {chars}
Stalne balkanske uloge (koristi ih ako lik odgovara): {personas}

Mesta za replike — tačno jedna replika za svako mesto, istim redom. Govornik je već određen (gledali smo usta):
{slots}

Pravila:
- Replika mora da stane u svoje vreme: NIKAD više reči od datog maksimuma (čita se naglas, glumljeno).
- "N" je narator van kadra (komentariše kao spiker dokumentarca ili sportski komentator — to je često najsmešnije).
- Svaka replika prati sliku u tom trenutku; udarci/padovi/iznenađenja dobijaju repliku koja ih objašnjava.
- Uvod odmah u situaciju (bez "zdravo"), zaplet raste, poslednja replika je POENTA koja nasmeje.
- Prirodan govorni srpski kako se stvarno priča (bre, ajde, ma daj, e pa), latinica sa č ć š ž đ.
  Bez psovki i prostih reči, bez politike, bez vređanja naroda i vere.
- Imena: Popaj, Olivija, Badža samo u Popaju (stara jugoslovenska sinhronizacija); drugim crtaćima daj
  balkanska imena po ulozi (Lois = Ljilja novinarka, Supermen = Supermen). Ženski likovi govore u ženskom rodu.
- Emocija za svaku repliku (ljut, uplašen, tužan, oduševljen, zbunjen, ponosan, panika, šapuće, plače, smeje se).
- hook: tekst na vrhu ekrana prve 3 sekunde, max 6 reči, da niko ne skroluje (npr. "Kad svekrva dođe nenajavljeno").
{feedback}
Odgovori SAMO JSON:
{{"lines": [{{"slot": 0, "speaker": "A", "role": "ime/uloga", "emotion": "...", "text": "..."}}],
  "hook": "...", "title": "YouTube naslov max 60 znakova", "description": "1-2 rečenice za opis"}}"""

JUDGE = """Ti si strogi urednik balkanskog humora i lektor srpskog jezika. Ovo je sinhronizacija starog crtaća
(Shorts, {d:.0f} s). Scena: {scene}
Priča: {idea}

Replike (vreme u sekundama, ko govori):
{lines}

Oceni iskreno, kao da plaćaš za svaki loš video:
- funny 1-10: da li bi se prosečan gledalac iz Srbije stvarno NASMEJAO naglas? Ima li jasnu priču i pravu poentu?
  Da li replike objašnjavaju ono što se vidi na smešan način? 8 = poslao bih drugu, 10 = viralno.
- serbian 1-10: prirodan govorni srpski (ne prevod, ne robot), pravilna gramatika, latinica, nema prostih reči?
- problems: konkretno koja replika ne valja i KAKO da bude smešnija (predloži bolju foru).
Odgovori SAMO JSON: {{"funny": 0, "serbian": 0, "problems": "..."}}"""


def who_text(scene, pieces):
    sp = {s.get("piece"): s for s in scene.get("speakers", [])}
    return "; ".join(f"{s:.1f}s {sp.get(i, {}).get('speaker', '?')}: {sp.get(i, {}).get('action', '')}"
                     for i, (s, e, _) in enumerate(pieces))


SEASONS = [((12, 15), (12, 31), "Nova godina se bliži: novogodišnja kupovina, slavlje, petarde, dočeci, odluke za novu godinu."),
           ((1, 1), (1, 14), "Praznici: Božić (7. januar), Badnje veče, česnica, srpska Nova godina, prejedanje."),
           ((2, 1), (2, 20), "Zima: grejanje, računi, sneg, Dan zaljubljenih se bliži."),
           ((3, 1), (3, 10), "Osmi mart: muškarci kupuju cveće u poslednjem trenutku."),
           ((6, 15), (8, 31), "Leto: more u Grčkoj/Crnoj Gori, gužve na granici, dijaspora dolazi kući, svadbe."),
           ((9, 1), (9, 20), "Početak škole: knjige, roditeljski sastanak, kraj odmora."),
           ((10, 15), (11, 30), "Jesen: zimnica, ajvar, slave, grejna sezona.")]


def season():
    import datetime
    d = datetime.date.today()
    for a, b, text in SEASONS:
        if (d.month, d.day) >= a and (d.month, d.day) <= b:
            return f"Aktuelno sada (iskoristi ako se uklapa, to diže preglede): {text}\n"
    return ""


def learned():
    """Our own results: which dub titles got the most and the fewest views (learn what works)."""
    try:
        stats = json.loads((ROOT / "state" / "stats.json").read_text()).get("posts", [])
        rows = [(sum((v or {}).get("views") or 0 for v in (p.get("per_platform") or {}).values()), p.get("title"))
                for p in stats if p.get("streamer") == NAME and time.time() - p.get("posted_at", 0) > 2 * 86400]
        rows = sorted(r for r in rows if r[1])
        if len(rows) < 4:
            return ""
        top = "; ".join(f"{t} ({v})" for v, t in rows[-3:][::-1])
        low = "; ".join(f"{t} ({v})" for v, t in rows[:3])
        return f"Naši rezultati — NAJGLEDANIJE: {top}. NAJSLABIJE: {low}. Piši više u stilu najgledanijih.\n"
    except Exception:
        return ""


def ideas(cfg, title, year, scene, pieces):
    beats = "; ".join(f"{b.get('t')}s {b.get('what')}" for b in scene.get("beats", []))
    ex = "\n".join("- " + p for p in random.sample(bank(), min(14, len(bank()))))
    got = ask(cfg, IDEAS.format(title=title, year=year, d=pieces[-1][1], scene=scene.get("scene", ""),
                                who=who_text(scene, pieces), beats=beats, examples=ex, season=season(),
                                learn=learned()), 4000).get("ideas", [])
    if not got:
        raise RuntimeError("no story ideas")
    listing = "\n".join(f"{i}: {x.get('idea')} POENTA: {x.get('punchline')}" for i, x in enumerate(got))
    try:
        pick = ask(cfg, PICK.format(scene=scene.get("scene", ""), ideas=listing), 1500)
        order = [int(i) for i in pick.get("best", []) if 0 <= int(i) < len(got)]
    except Exception:
        order = []
    order += [i for i in range(len(got)) if i not in order]
    print(f"[dub] ideas: {listing[:600]}\n[dub] picked {order[:2]}")
    return [got[i] for i in order[:2]]


def slots(scene, pieces):
    sp = {s.get("piece"): s for s in scene.get("speakers", [])}
    out = []
    for i, (s, e, _) in enumerate(pieces):
        x = sp.get(i, {})
        who = x.get("speaker") or "N"
        out.append({"slot": i, "start": s, "end": e, "speaker": who, "voice": x.get("voice") or "",
                    "mouth": bool(x.get("mouth_on_screen")), "action": x.get("action", ""),
                    "max_words": max(2, int((e - s + 0.3) * WPS)), "singing": who == "S"})
    return out


def write(cfg, title, year, scene, pieces, personas):
    chars = "; ".join(f"{c['id']} = {c.get('name') or '?'} ({c.get('voice')}, {c.get('age')}, {c.get('looks')}, "
                      f"{c.get('personality', '')})" for c in scene.get("characters", []))
    beats = "; ".join(f"{b.get('t')}s {b.get('what')}" for b in scene.get("beats", []))
    sl = slots(scene, pieces)
    slot_text = "\n".join(f"{x['slot']}: {x['start']:.1f}-{x['end']:.1f}s govori {x['speaker']}"
                          f"{' (narator, van kadra)' if x['speaker'] == 'N' else ''}"
                          f"{' (peva)' if x['singing'] else ''}, max {x['max_words']} reči, u kadru: {x['action']}"
                          for x in sl)
    limit = {x["slot"]: x["max_words"] for x in sl}
    best, tries = None, []
    for idea in ideas(cfg, title, year, scene, pieces):
        feedback = ""
        for attempt in range(2):
            script = ask(cfg, WRITE.format(title=title, year=year, idea=idea.get("idea"),
                                           punchline=idea.get("punchline"), scene=scene.get("scene", ""),
                                           beats=beats, chars=chars, personas=personas, slots=slot_text,
                                           feedback=feedback), 4000)
            for l in script.get("lines", []):                 # the speaker comes from watching the mouths
                k = int(l.get("slot", -1))
                if 0 <= k < len(sl):
                    l["speaker"] = sl[k]["speaker"]
            lines = "\n".join(f"{sl[int(l['slot'])]['start']:.1f}s {l.get('role') or l.get('speaker')} "
                              f"({l.get('emotion')}): {l.get('text')}"
                              for l in script.get("lines", []) if 0 <= int(l.get("slot", -1)) < len(sl))
            grade = ask(cfg, JUDGE.format(d=pieces[-1][1], scene=scene.get("scene", ""),
                                          idea=idea.get("idea"), lines=lines), 1500)
            f, s = int(grade.get("funny") or 0), int(grade.get("serbian") or 0)
            notes = str(grade.get("problems") or "")
            long = [f"replika {l.get('slot')} ima {len(str(l.get('text')).split())} reči, sme {limit[int(l['slot'])]}"
                    for l in script.get("lines", []) if int(l.get("slot", -1)) in limit
                    and len(str(l.get("text")).split()) > limit[int(l["slot"])] + 1]
            if long:          # can't be spoken while the mouth moves = out of sync: always a failed try
                f = min(f, 6)
                notes = "PREDUGAČKE REPLIKE: " + "; ".join(long) + ". " + notes
            rude = re.findall(RUDE, json.dumps(script, ensure_ascii=False), re.I)
            if rude:          # family audience
                f = min(f, 5)
                notes = f"PROSTE REČI ZABRANJENE: {', '.join(set(rude))}. " + notes
            tries.append({"idea": idea.get("idea"), "funny": f, "serbian": s, "problems": notes})
            print(f"[dub] try {len(tries)}: funny {f}/10, serbian {s}/10: {notes[:300]}")
            if best is None or f + s > best[0]:
                best = (f + s, script, idea)
            if f >= 8 and s >= 8:
                break
            feedback = (f"\nPRETHODNA VERZIJA JE ODBIJENA (smešno {f}/10, srpski {s}/10). Urednik kaže: {notes}\n"
                        "Napiši potpuno bolju verziju iste priče.\n")
        if best[0] >= 16 and tries[-1]["funny"] >= 8:
            break
    script, idea = best[1], best[2]
    # 29 Dec: 8+ was so strict that no dub passed in 2 days and Biciklom missed posts; 7+ is what the owner
    # approved as "ok to start" on 26 Dec. Writers still aim for 8.
    script["passed"] = any(t["funny"] >= 7 and t["serbian"] >= 7 for t in tries)
    script = captions.proofread_json(script, cfg, "sr", context=f"smešna sinhronizacija crtaća {title}")
    script["checks"], script["idea"] = tries, idea
    return script, sl


# ── 6. voices that fit the mouths ──────────────────────────────────────

def kind(v):
    v = str(v or "").lower()
    return "child" if "child" in v or "kid" in v else "female" if v.startswith(("w", "f")) else "male"


def cast(characters, narrator, fixed=None):
    """One voice per character. Known characters always get THEIR voice (config cartoon_dubs.voices), so
    Popaj sounds the same in every episode; others get a free voice of the right kind."""
    fixed = {k.lower(): v for k, v in (fixed or {}).items()}
    out = {"N": NARRATOR["female" if kind(narrator) == "female" else "male"]}
    for c in characters:
        name = str(c.get("name") or "").lower()
        hit = next((v for k, v in fixed.items() if k in name), None)
        if hit and hit not in out.values():
            out[c["id"]] = hit
    for c in characters:
        if c["id"] in out:
            continue
        g = "child" if c.get("age") == "kid" else kind(c.get("voice"))
        free = [v for v in VOICES[g] if v not in out.values() and v not in fixed.values()]
        free = free or [v for v in VOICES[g] if v not in out.values()]
        out[c["id"]] = free[0] if free else random.choice(VOICES[g])
    return out


def say(text, emotion, voice_name, role, out):
    style = (f"Ovo je smešna sinhronizacija crtaća na srpskom. Ti si {role}. Glumi preterano, kao glumac u crtanom "
             f"filmu, emocija: {emotion}. Prirodan balkanski govorni srpski, brzo i živo, ne čitaj kao spiker. "
             f"Izgovori samo ovu repliku:")
    if role.startswith("narator"):
        style = ("Ti si narator smešne srpske sinhronizacije crtaća: dubok glas, ozbiljan ton kao u dokumentarcu, "
                 f"što pojačava humor. Emocija: {emotion}. Izgovori samo ovo:")
    try:
        voice.gemini_speak(text, "sr", out, voice_name, style=style)
    except Exception as e:
        print(f"[dub] gemini voice failed, edge voice: {e}")
        female = voice_name in VOICES["female"] or voice_name == NARRATOR["female"]
        voice.speak(text, voice.VOICES["sr"][1 if female else 0], str(out), "+15%")
    return voice.duration(str(out))


def shorter(cfg, text, words):
    try:
        t = complete(cfg, f"Skrati ovu smešnu srpsku repliku na NAJVIŠE {words} reči, zadrži foru i smisao, "
                          f"prirodan govorni srpski, latinica. Odgovori samo novom replikom.\n\n{text}",
                     max_tokens=300).strip().strip('"„“')
        return t if 0 < len(t.split()) <= words + 1 else text
    except Exception:
        return text


def fit(cfg, line, slot, voice_name, role, folder):
    """Speak the line so it fits the mouth time: shorten + re-speak, then speed up a little, then trim."""
    room = slot["end"] - slot["start"] + 0.3
    text, f = line["text"], folder / f"l{slot['slot']}.mp3"
    d = say(text, line.get("emotion"), voice_name, role, f)
    for _ in range(2):
        if d <= room * 1.22:
            break
        words = max(2, int(len(text.split()) * room / d))
        new = shorter(cfg, text, words)
        if new == text:
            break
        text = new
        d = say(text, line.get("emotion"), voice_name, role, f)
    tempo = min(max(d / room, 1.0), 1.25)
    length = min(d / tempo, room + 0.35)        # never more than 0.35 s after the mouth time ends
    return {"at": slot["start"], "len": length, "tempo": tempo, "file": str(f), "speaker": line["speaker"],
            "text": text, "cut": d / tempo > length + 0.05}


# ── 7-8. sound and picture ─────────────────────────────────────────────

def no_vocals(clip, folder):
    wav = folder / "orig.wav"
    run(["ffmpeg", "-y", "-v", "error", "-i", clip, "-vn", "-ac", "2", "-ar", "44100", wav])
    try:
        run(["python", "-m", "demucs", "--two-stems", "vocals", "-n", "htdemucs", "-o", folder / "sep", wav],
            timeout=1200)
        bed = folder / "sep" / "htdemucs" / "orig" / "no_vocals.wav"
        if bed.exists():
            return bed, 1.0
    except Exception as e:
        print(f"[dub] demucs failed, using quiet original sound: {e}")
    return wav, 0.12


def ass_time(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def ass_text(t):
    return t.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def render(clip, dur, placed, script, colour, names, credit, out, folder):
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
            "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
            "MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Sub,{FONT},62,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,6,2,8,70,70,0,1\n"
            f"Style: Hook,{FONT},62,&H00101010,&H00101010,&H00FFFFFF,&H00FFFFFF,0,0,0,0,100,100,0,0,3,18,0,8,70,70,0,1\n"
            f"Style: Credit,{FONT},30,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,3,0,2,40,40,"
            "70,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    # no credit / "AI" line on the picture (owner, 26 Dec): the credit and AI note are in the description,
    # and the platform AI label is set on upload
    ev = [f"Dialogue: 2,{ass_time(0)},{ass_time(3.2)},Hook,,0,0,0,,{{\\pos(540,250)\\an8}}{ass_text(script['hook'])}"]
    for p in placed:
        c = colour.get(p["speaker"], "&H00FFFFFF")
        who = names.get(p["speaker"], "")
        ev.append(f"Dialogue: 1,{ass_time(p['at'])},{ass_time(p['at'] + p['len'] + 0.25)},Sub,,0,0,0,,"
                  f"{{\\pos(540,1430)\\an8}}" + (f"{{\\c{c}}}{ass_text(who)}:{{\\c&H00FFFFFF&}} " if who else "")
                  + ass_text(p["text"]))
    ass = folder / "dub.ass"
    ass.write_text(head + "\n".join(ev) + "\n", encoding="utf-8")
    bed, vol = no_vocals(clip, folder)
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", clip, "-i", bed]
    for p in placed:
        cmd += ["-i", p["file"]]
    mix = [f"[1:a]volume={vol}[bed]"]
    for i, p in enumerate(placed):
        tempo = f"atempo={p['tempo']:.3f}," if p["tempo"] > 1.01 else ""
        ms = int(p["at"] * 1000)
        fade = f"atrim=0:{p['len']:.2f},afade=t=out:st={max(0, p['len'] - 0.15):.2f}:d=0.15," if p["cut"] else ""
        mix.append(f"[{i + 2}:a]{tempo}{fade}aresample=44100,adelay={ms}|{ms},volume=1.7[v{i}]")
    mix.append("[bed]" + "".join(f"[v{i}]" for i in range(len(placed))) +
               f"amix=inputs={len(placed) + 1}:normalize=0:duration=first,alimiter=limit=0.95[a]")
    video = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:3,"
             f"eq=brightness=-0.15[bg];[0:v]scale={W}:-2[fg];[bg][fg]overlay=0:520,"
             f"subtitles=filename='{ass.resolve()}':fontsdir='{FONT_DIR}'[v]")
    cmd += ["-filter_complex", ";".join([video] + mix), "-map", "[v]", "-map", "[a]", "-t", f"{dur:.2f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", "30", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out]
    run(cmd)


# ── 9. final check on the finished dub ─────────────────────────────────

FINAL = """Watch AND listen to this finished Serbian comedy dub of an old cartoon. The script we meant:
{lines}
Score strictly:
- sync 0-10: does each Serbian voice start and stop while that character's mouth moves? (10 = perfect;
  below 7 if a voice keeps talking when the mouth stopped or speaks when nobody's mouth moves, except the narrator)
- voices 0-10: does every voice fit its character (man = male voice, woman = female voice, child = young voice),
  and does each character keep the same voice?
- funny 0-10: would a Serbian viewer laugh?
- problems: which seconds are wrong and why.
Answer ONLY with JSON: {{"sync": 0, "voices": 0, "funny": 0, "problems": "..."}}"""


def final_check(out, placed, names):
    lines = "\n".join(f"{p['at']:.1f}-{p['at'] + p['len']:.1f}s {names.get(p['speaker'], p['speaker'])}: {p['text']}"
                      for p in placed)
    try:
        return gemini_video(out, FINAL.format(lines=lines), 2000)
    except Exception as e:
        print(f"[dub] final check failed: {e}")
        return {}


# ── one clip ───────────────────────────────────────────────────────────

def make_one(cfg, item, folder, used):
    dcfg = cfg.get("cartoon_dubs") or {}
    title, year = item["title"], item["year"]
    url, ident = find_video(item.get("search", title))
    if not url:
        raise RuntimeError(f"not found on the Internet Archive: {title}")
    full = download(url, folder / "full.mp4")
    total = voice.duration(str(full))
    segs = speech(full)
    best = None
    for talk, start, inside in windows(segs, total):
        if f"{ident}@{round(start)}" in used:
            continue
        end = min(inside[-1][1] + 1.5, start + 30)
        clip = folder / f"w{int(start)}.mp4"
        run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.2f}", "-i", full, "-t", f"{end - start + 3:.2f}",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-c:a", "aac", "-b:a", "192k", clip])
        pieces = [(round(s - start, 2), round(e - start, 2), t) for s, e, t in inside]
        try:
            scene = look(clip, title, year, pieces)
        except Exception as e:
            print(f"[dub] {title} @{start:.0f}s: {e}")
            continue
        sp = scene.get("speakers", [])
        mouths = sum(1 for s in sp if s.get("mouth_on_screen")) / max(1, len(sp))
        score = int(scene.get("talking_score") or 0) * 2 + int(scene.get("funny_potential") or 0) + mouths * 6
        print(f"[dub] {title} @{start:.0f}s: talk {scene.get('talking_score')} fun {scene.get('funny_potential')} "
              f"mouths {mouths:.0%} safe {scene.get('safe')}")
        if scene.get("safe") is False:
            continue
        if best is None or score > best[0]:
            best = (score, start, end, clip, pieces, scene)
    if not best:
        raise RuntimeError(f"no good talking scene in {title}")
    _, start, end, clip, pieces, scene = best
    script, sl = write(cfg, title, year, scene, pieces, dcfg.get("personas", ""))
    lines = {int(l.get("slot", i)): l for i, l in enumerate(script.get("lines", [])) if l.get("text")}
    voices = cast(scene.get("characters", []), scene.get("narrator_voice"), dcfg.get("voices"))
    colour = {c["id"]: COLOURS[i % len(COLOURS)] for i, c in enumerate(scene.get("characters", []))}
    names, placed = {"N": "", "S": ""}, []
    for x in sl:
        line = lines.get(x["slot"])
        if not line:
            continue
        line["speaker"] = x["speaker"]
        who = x["speaker"]
        if who not in names:
            names[who] = re.sub(r"\s*\(.*", "", line.get("role") or who).split(",")[0].strip()[:20]
        if who in ("N", "S"):
            v = voices["N"] if who == "N" else voices.get(next(iter(voices)), "Fenrir")
            role = "narator" if who == "N" else "pevač"
        else:
            v = voices.get(who) or random.choice(VOICES[kind(x["voice"])])
            role = line.get("role") or "lik iz crtaća"
        p = fit(cfg, line, x, v, role, folder)
        if placed and placed[-1]["at"] + placed[-1]["len"] > p["at"] - 0.05:   # never two voices on top
            placed[-1]["len"] = max(0.4, p["at"] - 0.05 - placed[-1]["at"])
            placed[-1]["cut"] = True
        placed.append(p)
    dur = min(max(placed[-1]["at"] + placed[-1]["len"] + 1.2, end - start), end - start + 3)
    out = folder / "dub.mp4"
    credit = f"Crtać: {title} ({year}), javno vlasništvo • Glasovi: AI"
    render(clip, dur, placed, script, colour, names, credit, out, folder)
    check = final_check(out, placed, names)
    print(f"[dub] final check {title}: {check}")
    script["final"] = check
    ok = script.get("passed") and int(check.get("sync") or 0) >= 7 and int(check.get("voices") or 0) >= 7
    used.add(f"{ident}@{round(start)}")
    return out, {"cartoon": title, "year": year, "archive_id": ident, "start": round(start, 1),
                 "seconds": round(dur, 1), "scene": scene, "script": script, "voices": voices, "ok": bool(ok)}


def next_episode():
    try:
        d = json.loads(STATE.read_text())
    except (OSError, ValueError):
        d = {}
    d["episode"] = int(d.get("episode", 3)) + 1        # the first 3 (26 Dec) were posted without numbers
    STATE.write_text(json.dumps(d, indent=1))
    return d["episode"]


def load_used():
    try:
        return set(json.loads(STATE.read_text()).get("used", []))
    except (OSError, ValueError):
        return set()


def save_used(used):
    try:
        d = json.loads(STATE.read_text())
    except (OSError, ValueError):
        d = {}
    d["used"] = sorted(used)
    STATE.write_text(json.dumps(d, indent=1))


def produce(want, keep_fail=False, each=None):
    cfg = load_config()
    items = (cfg.get("cartoon_dubs") or {}).get("cartoons") or []
    random.shuffle(items)
    items.sort(key=lambda c: not c.get("sample"))     # the talkiest cartoons (sample: true) first
    used, made = load_used(), []
    started = time.time()
    for n, item in enumerate(items * 2):
        if len(made) >= want:
            break
        if time.time() - started > 95 * 60:      # leave time to upload before the job's time limit
            print("[dub] time budget used, stopping")
            break
        folder = WORK / f"dub{n}"
        folder.mkdir(parents=True, exist_ok=True)
        try:
            out, meta = make_one(cfg, item, folder, used)
        except Exception as e:
            print(f"[dub] {item['title']}: failed: {e}")
            continue
        save_used(used)
        if not meta["ok"] and not keep_fail:
            print(f"[dub] {item['title']}: did not pass the checks, not used: {meta['script'].get('checks')} "
                  f"final {meta['script'].get('final')}")
            continue
        made.append((out, meta))
        if each:
            each(len(made), out, meta)
    return cfg, made


def samples():
    subprocess.run(["gh", "release", "create", "samples", "-R", REPO, "--title", "Style samples (not posted)",
                    "--notes", "Review samples. Nothing here is posted."], capture_output=True)

    def upload(k, out, meta):          # each sample goes up as soon as it is made
        mp4, js = WORK / f"crtac_{k}.mp4", WORK / f"crtac_{k}.json"
        out.replace(mp4)
        js.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        run(["gh", "release", "upload", "samples", "-R", REPO, mp4, js, "--clobber"])
        print(f"samples: crtac_{k}.mp4 uploaded")
    produce(int(os.environ.get("COUNT", "3")), each=upload)


def queue_meta(cfg, meta):
    s = meta["script"]
    tags = (cfg.get("cartoon_dubs") or {}).get("hashtags", "#crtani #smesno #balkan #sinhronizacija #shorts")
    ep = next_episode()
    title = re.sub(r"\s*#\d+\s*$", "", s.get("title") or s.get("hook", "")).strip()
    return {"streamer": NAME, "credit": f"{meta['cartoon']} ({meta['year']}), javno vlasništvo",
            "hook": s.get("hook", ""), "title": f"{title} | Crtani #{ep}"[:90], "episode": ep,
            "media_type": "REELS",
            "caption": f"{s.get('description', '')} Glasovi su AI.".strip(), "tags": tags,
            "comment": "Koji lik je najsmešniji? 😂 Piši u komentar koji crtać da sledeći sinhronizujemo!",
            "category": "23", "ai_generated": True, "notify": False, "layout": "wide", "cover_ms": 1500,
            "made_at": int(time.time()), "dub": {k: meta[k] for k in ("cartoon", "year", "archive_id", "start")}}


def queue():
    """Keep `queue_target` Biciklom YouTube dubs waiting in the normal clip queue."""
    cfg = load_config()
    target = int((cfg.get("cartoon_dubs") or {}).get("queue_target", 4))
    have = sum(1 for a in queue_assets() if a["name"].endswith(".mp4") and clip_streamer(a["name"]) == NAME)
    want = min(int(os.environ.get("COUNT", "2")), max(0, target - have))
    print(f"[dub] queue has {have} dubs, target {target}, making {want}")
    if not want:
        return
    cfg, made = produce(want)
    for k, (out, meta) in enumerate(made):
        ident = re.sub(r"[^A-Za-z0-9-]", "-", meta["archive_id"])[:40]
        base = f"{time.strftime('%Y%m%d%H%M%S', time.gmtime())}_{k}_{NAME}_{ident}_{int(meta['start'])}"
        mp4, js = WORK / f"{base}.mp4", WORK / f"{base}.json"
        out.replace(mp4)
        js.write_text(json.dumps(queue_meta(cfg, meta), indent=2, ensure_ascii=False), encoding="utf-8")
        run(["gh", "release", "upload", "queue", "-R", REPO, mp4, js, "--clobber"])
        print(f"[dub] queued {base}: {meta['script'].get('title')}")
    if len(made) < want:
        log_error("cartoon-dubs", f"made {len(made)} of {want} cartoon dubs (the rest failed the funny/sync checks)")


def promote(folder):
    """Put owner-approved finished dubs (mp4 + json from a branch) into the queue."""
    cfg = load_config()
    for k, mp4 in enumerate(sorted(Path(folder).glob("*.mp4"))):
        meta = json.loads(mp4.with_suffix(".json").read_text(encoding="utf-8"))
        ident = re.sub(r"[^A-Za-z0-9-]", "-", meta["archive_id"])[:40]
        base = f"{time.strftime('%Y%m%d%H%M%S', time.gmtime())}_{k}_{NAME}_{ident}_{int(meta['start'])}"
        dst, js = WORK / f"{base}.mp4", WORK / f"{base}.json"
        WORK.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(mp4.read_bytes())
        js.write_text(json.dumps(queue_meta(cfg, meta), indent=2, ensure_ascii=False), encoding="utf-8")
        run(["gh", "release", "upload", "queue", "-R", REPO, dst, js, "--clobber"])
        print(f"[dub] promoted {mp4.name} -> {base}")


def weekly():
    """Sunday: this week's dubs as one longer YouTube video on Biciklom (owner, 26 Dec)."""
    import uuid
    from .compile import POSTED, assets, stamp_of
    try:
        d = json.loads(STATE.read_text())
    except (OSError, ValueError):
        d = {}
    week = time.strftime("%Y-%W")
    if d.get("weekly") == week and os.environ.get("FORCE") != "1":
        print("[dub weekly] already done this week")
        return
    got = {a["name"] for a in assets()}
    names = sorted(n for n in got if n.endswith(".mp4") and clip_streamer(n) == NAME
                   and time.time() - stamp_of(n) < 7.5 * 86400 and n[:-4] + ".json" in got)
    if len(names) < 3:
        print(f"[dub weekly] only {len(names)} dubs this week; skipping")
        return
    folder = WORK / "weekly"
    folder.mkdir(parents=True, exist_ok=True)
    metas = []
    for n in names:
        for f in (n, n[:-4] + ".json"):
            run(["gh", "release", "download", POSTED, "-R", REPO, "-p", f, "-D", folder, "--clobber"])
        metas.append(json.loads((folder / (n[:-4] + ".json")).read_text(encoding="utf-8")))
    out = folder / f"crtani_nedelje_{week}.mp4"
    cmd = ["ffmpeg", "-y", "-v", "error"]
    for n in names:
        cmd += ["-i", folder / n]
    parts = "".join(f"[{i}:v]scale=1080:1920,fps=30,setsar=1[v{i}];[{i}:a]aresample=44100[a{i}];"
                    for i in range(len(names)))
    cmd += ["-filter_complex", parts + "".join(f"[v{i}][a{i}]" for i in range(len(names))) +
            f"concat=n={len(names)}:v=1:a=1[v][a]", "-map", "[v]", "-map", "[a]", "-c:v", "libx264",
            "-preset", "veryfast", "-crf", "22", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out]
    run(cmd, timeout=1800)
    title = "Najsmešniji crtani nedelje 😂 Popaj, Badža i ekipa na srpskom"
    lines = "\n".join(f"• {m.get('title')}" for m in metas)
    credits = "; ".join(sorted({m.get("credit", "") for m in metas}))
    desc = (f"Sve smešne sinhronizacije ove nedelje u jednom videu:\n{lines}\n\nCrtani: {credits}. "
            f"Glasovi su AI.\n#crtani #smesno #balkan #sinhronizacija #popaj")
    if os.environ.get("DRY_RUN") == "1":
        print(f"[dub weekly] dry run: {out.name}, {len(names)} dubs")
        return
    with open(out, "rb") as f:
        r = requests.post("https://api.upload-post.com/api/upload",
                          headers={"Authorization": f"Apikey {os.environ['UPLOAD_POST_API_KEY']}",
                                   "Idempotency-Key": str(uuid.uuid5(uuid.NAMESPACE_URL, f"dub-weekly-{week}"))},
                          data=[("user", "dom"), ("platform[]", "youtube"), ("title", title),
                                ("youtube_title", title), ("youtube_description", desc[:4900]),
                                ("privacyStatus", "public"), ("categoryId", "23"), ("thumb_offset", "1500"),
                                ("is_ai_generated", "true")],
                          files={"video": (out.name, f, "video/mp4")}, timeout=1200)
    print(f"[dub weekly] {r.status_code} {r.text[:300]}")
    if r.status_code < 300:
        from .post import log_post
        log_post(out.name, {"streamer": "crtaci-weekly", "title": title, "hook": title, "layout": "weekly"},
                 r, ["youtube"])
        d["weekly"] = week
        STATE.write_text(json.dumps(d, indent=1))
    else:
        log_error("cartoon-dubs", f"weekly video upload failed: {r.text[:200]}")


def profile_check():
    """Which platforms are connected on each Upload-Post profile (names only, no secrets)."""
    key = os.environ.get("UPLOAD_POST_API_KEY")
    if not key:
        return
    try:
        r = requests.get("https://api.upload-post.com/api/uploadposts/users",
                         headers={"Authorization": f"Apikey {key}"}, timeout=30)
        for p in r.json().get("profiles", []):
            acc = {k: (v.get("display_name") or v.get("username") or "connected") if isinstance(v, dict) else v
                   for k, v in (p.get("social_accounts") or {}).items() if v}
            print(f"[upload-post] {p.get('username')}: {acc}")
    except Exception as e:
        print(f"[upload-post] profile check failed: {e}")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "samples"
    if mode == "queue":
        queue()
    elif mode == "weekly":
        weekly()
    elif mode == "promote":
        promote(sys.argv[2])
    else:
        profile_check()
        samples()
