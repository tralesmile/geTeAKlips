"""Funny Serbian dubs of old public-domain cartoons for Biciklom YouTube (owner, 26 Dec 2026).

Only cartoons whose US copyright has ended (config `cartoon_dubs.cartoons`, from the public-domain lists).
Never Tom & Jerry, Scooby-Doo or other cartoons someone still owns.

For each cartoon:
  1. find it on the Internet Archive and download one MP4;
  2. Whisper finds where the original characters talk; the 25-30 s window with the most talking is picked;
  3. Gemini watches that window: who talks in each speech piece, what happens, how good it is for a dub;
  4. the AI writes a funny Serbian story that fits each piece's length (Balkan characters, emotions);
  5. a second AI check judges it as a harsh Serbian comedy editor: funny enough? natural Serbian?
     If not, it is rewritten with that feedback (up to 2 times), then captions.proofread_json checks the text;
  6. every character gets its own Gemini voice acted with the line's emotion (Edge voice as backup);
  7. the original voices are removed (Demucs), music and sound effects stay;
  8. vertical 9:16 video: the cartoon in the middle, hook on top, coloured subtitles per character.

  python -m clipper.dub                   # samples: COUNT (3) clips -> GitHub release "samples"
"""
import base64
import json
import os
import random
import re
import subprocess
from pathlib import Path

import requests

from . import captions, voice
from .common import ROOT, WORK, load_config, run
from .llm import GEMINI_MODELS, complete, gemini_request, reply_text

REPO = os.environ.get("GITHUB_REPOSITORY", "tralesmile/geTeAKlips")
IA = "https://archive.org"
W, H = 1080, 1920
FONT_DIR = ROOT / "fonts"
FONT = "Archivo Black"
VOICES = {"male": ["Fenrir", "Puck", "Charon", "Algenib", "Orus", "Enceladus"],
          "female": ["Kore", "Leda", "Zephyr", "Aoede"]}
RUDE = r"\b(kur[čc]\w*|pi[čc]k\w*|jeb\w*|sjeb\w*|zajeb\w*|govn\w*|sran\w*|dupe|guzic\w*|kurv\w*|pederu?)\b"
COLOURS = ["&H004DE1FF", "&H00FFC04D", "&H007CFF6B", "&H00B48CFF", "&H006B8CFF"]   # ASS &HBBGGRR


def jtext(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise ValueError("no JSON in AI reply")
    raw = m.group(0)
    try:
        return json.loads(raw)
    except ValueError:
        return json.loads(re.sub(r",\s*([}\]])", r"\1", raw.replace("“", '"').replace("”", '"')))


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


# ── 2. where do the characters talk? ───────────────────────────────────

def speech(video):
    from .analyze import load_audio_16k, whisper_model
    segs, _ = whisper_model("base").transcribe(load_audio_16k(str(video)), language="en", vad_filter=True)
    return [(round(s.start, 2), round(s.end, 2), s.text.strip()) for s in segs if s.end - s.start > 0.4]


def windows(segs, total, length=28, count=3):
    """Non-overlapping windows with the most talking (skipping opening titles and end card)."""
    cands = []
    for s0, _, _ in segs:
        start = max(0.0, s0 - 0.4)
        if start < 15 or start + length > total - 10:
            continue
        inside = [s for s in segs if s[0] >= start and s[1] <= start + length]
        talk = sum(e - s for s, e, _ in inside)
        if len(inside) >= 3:
            cands.append((talk, start, inside))
    out = []
    for talk, start, inside in sorted(cands, key=lambda c: -c[0]):
        if all(abs(start - o[1]) > length for o in out):
            out.append((talk, start, inside))
        if len(out) == count:
            break
    return out


# ── 3. Gemini watches the scene ────────────────────────────────────────

LOOK = """You watch a {d:.0f}-second scene from an old cartoon ("{title}", {year}). We will replace the original
voices with a funny Serbian dub. Whisper found these original speech pieces (seconds from the scene start):
{pieces}

Answer ONLY with JSON:
{{"characters": [{{"id": "A", "name": "original name if known", "gender": "male" or "female",
                  "age": "kid" or "adult" or "old", "looks": "short description"}}],
  "speakers": [{{"piece": 0, "speaker": "A", "action": "what this character does while saying it"}}],
  "scene": "what happens, second by second, in 3-6 short sentences",
  "talking_score": 0-10 (how clearly characters talk on screen with moving mouths),
  "funny_potential": 0-10,
  "safe": true or false (false if violence with weapons, racist caricature or anything a platform would flag)}}
Use "N" as speaker for an off-screen narrator or singing."""


def look(clip, title, year, pieces):
    small = clip.with_suffix(".small.mp4")
    run(["ffmpeg", "-y", "-v", "error", "-i", clip, "-vf", "scale=480:-2", "-r", "12", "-c:v", "libx264",
         "-crf", "32", "-preset", "veryfast", "-c:a", "aac", "-b:a", "48k", small])
    data = base64.b64encode(small.read_bytes()).decode()
    text = "\n".join(f"{i}: {s:.1f}-{e:.1f}s \"{t}\"" for i, (s, e, t) in enumerate(pieces))
    body = {"contents": [{"role": "user", "parts": [
                {"inlineData": {"mimeType": "video/mp4", "data": data}},
                {"text": LOOK.format(d=pieces[-1][1] + 1, title=title, year=year, pieces=text)}]}],
            "generationConfig": {"maxOutputTokens": 4096, "temperature": 0.2}}
    last = ""
    for model in GEMINI_MODELS:
        try:
            r = gemini_request(body, model, timeout=240)
            if r.status_code < 300:
                return jtext(reply_text(r.json()))
            last = f"{model}: {r.status_code} {r.text[:150]}"
        except Exception as e:
            last = f"{model}: {e}"
    raise RuntimeError(f"scene check failed: {last}")


# ── 4-5. write, judge, rewrite ─────────────────────────────────────────

WRITE = """Ti si scenarista najsmešnije balkanske sinhronizacije crtaća na YouTube Shorts (Srbija, BiH, Hrvatska,
Crna Gora). Pišemo NOVU, smešnu priču na srpskom za stari crtać "{title}" ({year}). Originalni dijalog se
briše; naši glasovi idu tačno preko pomeranja usta.

Šta se dešava u sceni: {scene}

Likovi: {chars}
Stalne balkanske uloge (koristi ih ako lik odgovara): {personas}

Mesta za replike (MORAŠ dati tačno jednu repliku za svako mesto, istim redom; replika mora da stane u vreme):
{slots}

Pravila:
- Jedna jasna priča sa zapletom i jakim POENTOM u poslednjoj replici (obrt koji nasmeje).
- Svakodnevne balkanske teme: komšija, svekrva, struja nestala, kafana, plata, svadba, rijaliti, autobus, Nemačka.
- Replika prati ono što lik RADI u kadru (gledalac vidi sliku), uz smešan kontrast.
- Prirodan govorni srpski kakav se stvarno priča, latinica sa č ć š ž đ, bez psovki, bez politike, bez vređanja
  naroda ili vere. Kratke rečenice. Bez engleskih reči osim ako su deo šale.
- Emocija za svaku repliku (ljut, uplašen, tužan, oduševljen, zbunjen, ponosan, panika, šapuće, plače od smeha).
- Najviše reči po mestu je dato u zagradi; bolje manje nego više.
- Imena: koristi imena iz naše stare sinhronizacije (Popaj, Olivija, Badža) ili date balkanske uloge.
- Svaka replika MORA da stane u svoje mesto: broj reči NIKAD preko datog maksimuma (inače kasni za ustima).
- hook: tekst na vrhu ekrana prve 3 sekunde, max 6 reči, da niko ne skroluje dalje.
{feedback}
Odgovori SAMO JSON:
{{"lines": [{{"slot": 0, "speaker": "A", "role": "balkanska uloga", "emotion": "...", "text": "..."}}],
  "hook": "...", "title": "YouTube naslov max 60 znakova", "description": "1-2 rečenice za opis"}}"""

JUDGE = """Ti si strogi urednik balkanskog humora i lektor srpskog jezika. Ovo je sinhronizacija starog crtaća
(Shorts, {d:.0f} s). Scena: {scene}

Replike:
{lines}

Oceni iskreno, kao da plaćaš za svaki loš video:
- funny 1-10: da li bi prosečan gledalac iz Srbije stvarno nasmejao? Ima li pravu poentu na kraju?
- serbian 1-10: da li zvuči kao prirodan govorni srpski (ne prevod, ne robot), pravilna gramatika, latinica?
- problems: konkretno šta ne valja (koja replika i zašto), i kako da bude smešnije.
Odgovori SAMO JSON: {{"funny": 0, "serbian": 0, "problems": "..."}}"""


def write(cfg, title, year, scene, pieces, personas):
    chars = "; ".join(f"{c['id']} = {c.get('name') or '?'} ({c.get('gender')}, {c.get('age')}, {c.get('looks')})"
                      for c in scene.get("characters", []))
    who = {s.get("piece"): s for s in scene.get("speakers", [])}
    slots = "\n".join(f"{i}: govori {who.get(i, {}).get('speaker', '?')}, {e - s:.1f} s "
                      f"(max {max(2, int((e - s) * 2.4))} reči), radi: {who.get(i, {}).get('action', '')}"
                      for i, (s, e, _) in enumerate(pieces))
    limit = {i: max(2, int((e - s) * 2.4)) for i, (s, e, _) in enumerate(pieces)}
    feedback, best, tries = "", None, []
    for attempt in range(3):
        script = jtext(complete(cfg, WRITE.format(title=title, year=year, scene=scene.get("scene", ""), chars=chars,
                                                  personas=personas, slots=slots, feedback=feedback),
                                max_tokens=4000))
        lines = "\n".join(f"{l.get('slot')}. {l.get('role') or l.get('speaker')} ({l.get('emotion')}): {l.get('text')}"
                          for l in script.get("lines", []))
        grade = jtext(complete(cfg, JUDGE.format(d=pieces[-1][1], scene=scene.get("scene", ""), lines=lines),
                               max_tokens=1500))
        f, s = int(grade.get("funny") or 0), int(grade.get("serbian") or 0)
        long = [f"replika {l.get('slot')} ima {len(str(l.get('text')).split())} reči, a sme {limit[int(l.get('slot', 0))]}"
                for l in script.get("lines", []) if int(l.get("slot", 0)) in limit
                and len(str(l.get("text")).split()) > limit[int(l.get("slot", 0))] + 2]
        rude = re.findall(RUDE, json.dumps(script, ensure_ascii=False), re.I)
        if rude:      # family audience: no crude words (owner sample 26 Dec had "kurči" in the hook)
            f = min(f, 5)
            grade["problems"] = f"PROSTE REČI ZABRANJENE: {', '.join(set(rude))}. " + str(grade.get("problems") or "")
        if long:      # too long = can't be spoken in time = out of sync: always a failed try
            f = min(f, 6)
            grade["problems"] = "PREDUGAČKE REPLIKE: " + "; ".join(long) + ". " + str(grade.get("problems") or "")
        tries.append({"funny": f, "serbian": s, "problems": grade.get("problems")})
        print(f"[dub] try {attempt + 1}: funny {f}/10, serbian {s}/10: {str(grade.get('problems'))[:300]}")
        if best is None or f + s > best[0]:
            best = (f + s, script)
        if f >= 7 and s >= 8:
            break
        feedback = (f"\nPRETHODNA VERZIJA JE ODBIJENA (smešno {f}/10, srpski {s}/10). Urednik kaže: "
                    f"{grade.get('problems')}\nNapiši potpuno bolju verziju.\n")
    script = best[1]
    script["passed"] = any(t["funny"] >= 7 and t["serbian"] >= 8 for t in tries)
    script = captions.proofread_json(script, cfg, "sr", context=f"smešna sinhronizacija crtaća {title}")
    script["checks"] = tries
    return script


# ── 6. voices ──────────────────────────────────────────────────────────

def cast(characters):
    pool = {k: v[:] for k, v in VOICES.items()}
    out = {}
    for c in characters:
        g = "female" if str(c.get("gender")).lower().startswith("f") else "male"
        out[c["id"]] = pool[g].pop(0) if pool[g] else random.choice(VOICES[g])
    return out


def say(line, voice_name, role, out):
    style = (f"Ovo je sinhronizacija smešnog crtaća na srpskom. Ti si {role}. Glumi preterano, kao glumac u "
             f"crtanom filmu, emocija: {line.get('emotion')}. Prirodan balkanski govorni srpski, ne čitaj kao spiker. "
             f"Izgovori samo ovu repliku:")
    try:
        voice.gemini_speak(line["text"], "sr", out, voice_name, style=style)
    except Exception as e:
        print(f"[dub] gemini voice failed, edge voice: {e}")
        female = voice_name in VOICES["female"]
        voice.speak(line["text"], voice.VOICES["sr"][1 if female else 0], str(out), "+12%")
    return voice.duration(str(out))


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
            f"Style: Hook,{FONT},70,&H00101010,&H00101010,&H00FFFFFF,&H00FFFFFF,0,0,0,0,100,100,0,0,3,18,0,8,60,60,0,1\n"
            f"Style: Credit,{FONT},30,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,3,0,2,40,40,"
            "70,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    ev = [f"Dialogue: 2,{ass_time(0)},{ass_time(3.2)},Hook,,0,0,0,,{{\\pos(540,250)\\an8}}{ass_text(script['hook'])}",
          f"Dialogue: 1,{ass_time(0)},{ass_time(dur)},Credit,,0,0,0,,{ass_text(credit)}"]
    for p in placed:
        c = colour.get(p["speaker"], "&H00FFFFFF")
        ev.append(f"Dialogue: 1,{ass_time(p['at'])},{ass_time(p['at'] + p['len'] + 0.25)},Sub,,0,0,0,,"
                  f"{{\\pos(540,1430)\\an8}}{{\\c{c}}}{ass_text(names.get(p['speaker'], ''))}:{{\\c&H00FFFFFF&}} "
                  f"{ass_text(p['text'])}")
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
        mix.append(f"[{i + 2}:a]{tempo}aresample=44100,adelay={ms}|{ms},volume=1.7[v{i}]")
    mix.append("[bed]" + "".join(f"[v{i}]" for i in range(len(placed))) +
               f"amix=inputs={len(placed) + 1}:normalize=0:duration=first,alimiter=limit=0.95[a]")
    video = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:3,"
             f"eq=brightness=-0.15[bg];[0:v]scale={W}:-2[fg];[bg][fg]overlay=0:520,"
             f"subtitles=filename='{ass.resolve()}':fontsdir='{FONT_DIR}'[v]")
    cmd += ["-filter_complex", ";".join([video] + mix), "-map", "[v]", "-map", "[a]", "-t", f"{dur:.2f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", "30", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out]
    run(cmd)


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
        if (ident, round(start)) in used:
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
        score = int(scene.get("talking_score") or 0) * 2 + int(scene.get("funny_potential") or 0)
        print(f"[dub] {title} @{start:.0f}s: talk {scene.get('talking_score')} fun {scene.get('funny_potential')} "
              f"safe {scene.get('safe')}")
        if scene.get("safe") is False:
            continue
        if best is None or score > best[0]:
            best = (score, start, end, clip, pieces, scene)
    if not best:
        raise RuntimeError(f"no good talking scene in {title}")
    _, start, end, clip, pieces, scene = best
    script = write(cfg, title, year, scene, pieces, dcfg.get("personas", ""))
    lines = {int(l.get("slot", i)): l for i, l in enumerate(script.get("lines", [])) if l.get("text")}
    voices = cast(scene.get("characters", []))
    colour = {c["id"]: COLOURS[i % len(COLOURS)] for i, c in enumerate(scene.get("characters", []))}
    names, placed, free = {}, [], 0.0
    for i, (s, e, _) in enumerate(pieces):
        line = lines.get(i)
        if not line:
            continue
        who = line.get("speaker") or "A"
        names.setdefault(who, re.sub(r"\s*\(.*", "", (line.get("role") or who)).split(",")[0].strip()[:20])
        f = folder / f"l{i}.mp3"
        d = say(line, voices.get(who, VOICES["male"][0]), line.get("role") or "lik iz crtaća", f)
        slot = max(e - s, 0.8)
        tempo = min(max(d / (slot + 0.5), 1.0), 1.3)
        at = max(s, free + 0.08)
        placed.append({"at": at, "len": d / tempo, "tempo": tempo, "file": str(f), "speaker": who,
                       "text": line["text"]})
        free = at + d / tempo
    dur = min(max(free + 1.2, end - start), end - start + 3)
    out = folder / "dub.mp4"
    credit = f"Crtać: {title} ({year}), javno vlasništvo • Glasovi: AI"
    render(clip, dur, placed, script, colour, names, credit, out, folder)
    used.add((ident, round(start)))
    return out, {"cartoon": title, "year": year, "archive_id": ident, "start": round(start, 1),
                 "seconds": round(dur, 1), "scene": scene, "script": script, "voices": voices}


def samples():
    cfg = load_config()
    items = (cfg.get("cartoon_dubs") or {}).get("cartoons") or []
    want = int(os.environ.get("COUNT", "3"))
    pick = [c for c in items if c.get("sample")] or items
    random.shuffle(pick)
    made, used = [], set()
    for n, item in enumerate(pick):
        if len(made) >= want * 2:
            break
        folder = WORK / f"dub{n}"
        folder.mkdir(parents=True, exist_ok=True)
        try:
            out, meta = make_one(cfg, item, folder, used)
        except Exception as e:
            print(f"[dub] {item['title']}: failed: {e}")
            continue
        if not meta["script"].get("passed"):
            print(f"[dub] {item['title']}: not funny enough after 3 tries, not used: {meta['script'].get('checks')}")
            continue
        k = len(made) // 2 + 1
        mp4, js = WORK / f"crtac_{k}.mp4", WORK / f"crtac_{k}.json"
        out.replace(mp4)
        js.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        made += [mp4, js]
        print(f"[dub] made {mp4.name}: {meta['cartoon']}, checks {meta['script'].get('checks')}")
    if made:
        subprocess.run(["gh", "release", "create", "samples", "-R", REPO, "--title", "Style samples (not posted)",
                        "--notes", "Review samples. Nothing here is posted."], capture_output=True)
        run(["gh", "release", "upload", "samples", "-R", REPO, *map(str, made), "--clobber"])
    print("samples:", [m.name for m in made])


def profile_check():
    """Which platforms are connected on the Upload-Post profile (names only, no secrets)."""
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
    profile_check()
    samples()
