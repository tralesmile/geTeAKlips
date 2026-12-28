"""Animated cartoon videos (added 19 Dec 2026): the AI writes a short script in scenes, each scene gets
an AI picture (Cloudflare Workers AI FLUX through the Clip Studio API, free daily allowance; Pollinations
as backup), Orus (Gemini voice) narrates it, captions follow the words, pictures slowly zoom.

Series (slot setting `series:` — one name, or a list to take turns):
  vic     Balkan jokes with recurring characters (Mujo, Haso, Perica, deda Mile, baba Stana)   sr
  prica   funny Balkan everyday story (slava, svekrva, komšija, Yugo, diaspora)               sr
  stabi   "Šta bi bilo kad bi…" hypotheticals                                                 sr
  auto    cars: Balkan legends, crazy car facts, Balkan mechanic humour                       sr
  whatif  "What if…?" science / world hypotheticals                                           en
  aita    animated "Am I wrong?" stories                                                      en
Factual series (stabi, auto, whatif) get a second AI pass that checks the facts.
"""
import base64
import json
import os
import random
import re
import subprocess
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter

from . import edit, voice
from .common import ROOT, run, switch

W, H = 1080, 1920
PIC_Y = 300                     # square picture sits here; captions go under it
STYLES = {   # the look that fits each series best (not everything has to be a cartoon)
    "toon": ("3D cartoon animation film still, Pixar style, vibrant colors, expressive faces, cinematic lighting, "
             "highly detailed, no text, no letters, no words, no logos. Scene: "),
    "photo": ("Cinematic photorealistic photograph, 35mm film look, natural light, shallow depth of field, ultra "
              "detailed, realistic, no text, no letters, no logos, no watermark. Scene: "),
    "epic": ("Epic cinematic photorealistic visualization, dramatic lighting, sense of scale, ultra detailed, "
             "like a documentary CGI shot, no text, no letters, no logos. Scene: "),
}
SERIES_STYLE = {"vic": "toon", "prica": "toon", "stabi": "photo", "auto": "photo", "whatif": "epic", "aita": "photo"}
STYLE = STYLES["toon"]

CHARACTERS = {
    "Mujo": "Mujo, a tall skinny Bosnian man in his 40s with a thick black mustache, flat cap and brown leather jacket",
    "Haso": "Haso, a short chubby bald Bosnian man in his 40s with stubble and a blue tracksuit",
    "Perica": "Perica, a cheeky 9-year-old boy with messy blond hair, freckles and a red striped t-shirt",
    "deda Mile": "deda Mile, an old Balkan grandpa with a white bushy mustache, grey flat cap, brown vest and walking stick",
    "baba Stana": "baba Stana, an old Balkan grandma with a black headscarf, round glasses and a floral apron",
    "Fata": "Fata, Mujo's wife, a plump Bosnian woman in her 40s with a colorful headscarf, rolling pin in hand",
    "učiteljica": "the teacher, a strict woman in her 50s with a grey bun, glasses and a cardigan",
    "doktor": "the doctor, a tired bald man in his 60s with a white coat, stethoscope and thick glasses",
    "punica": "the mother-in-law, a stern big woman in her 60s with curly dyed red hair and a leopard blouse",
    "mama": "Perica's mom, a tired woman in her 30s with a ponytail and an apron",
}
CAST = "\n".join(f"- {v}" for v in CHARACTERS.values())

COMMON_SR = """Napiši scenario za kratak animirani video (crtani film) sa naratorom. Srpski, LATINICOM, prirodan
govor kao kad drugar priča u kafani: kratke rečenice, bez književnog stila. Bez psovki, bez politike i ratova,
bez stvarnih poznatih ličnosti. Već korišćeno, ne ponavljaj: {used}

Vrati SAMO JSON:
{{"title": "udica na ekranu, max 6 reči", "scenes": [{{"text": "šta narator kaže u ovoj sceni",
  "picture": "ENGLISH description of the picture for this scene (who, where, what they do, emotion). When a
  recurring character appears, copy their description word for word."}}],
  "caption": "1 rečenica + pitanje za komentare", "hashtags": "5 tagova", "topic": "tema u 3 reči"}}"""

COMMON_EN = """Write the script for a short animated cartoon video with a narrator. Natural spoken English, short
sentences, like telling a friend. No swearing, no politics, no real celebrities. Already used, don't repeat: {used}

Return ONLY JSON:
{{"title": "on-screen hook, max 6 words", "scenes": [{{"text": "what the narrator says in this scene",
  "picture": "description of the picture for this scene (who, where, what happens, emotion)"}}],
  "caption": "1 sentence + a question for the comments", "hashtags": "5 hashtags", "topic": "topic in 3 words"}}"""

SERIES = {
    "vic": ("sr", False, f"""Ispričaj JEDAN vic kao mini crtani film: poznat balkanski vic prepričan na svoj način ili
nov vic u tom stilu. Likovi koje možeš da koristiš (stalni likovi stranice):
{CAST}
4-6 scena, ukupno 70-110 reči. Poslednja scena je poenta (kratko i jasno). Mujo i Haso su drugari, šala je
dobronamerna; bez uvreda naroda."""),
    "prica": ("sr", False, f"""Smešna priča iz balkanskog života sa obrtom na kraju: slava, svekrva, punac, komšija,
Yugo koji neće da upali, svadba, diaspora dolazi za Božić, baba i nova tehnologija, Nova godina. Možeš koristiti
stalne likove:
{CAST}
ili nove (opiši ih detaljno). 5-6 scena, ukupno 110-150 reči. Prva rečenica je jaka udica."""),
    "stabi": ("sr", True, """"Šta bi bilo kad bi…": zanimljiva hipotetička situacija za Balkan ili svet (npr. kad bi
cela diaspora došla kući istog dana, kad bi Srbija osvojila Mundijal, kad bi struja nestala na mesec dana na
Balkanu, kad bi rakija bila zabranjena, kad bi Jugo opet počeo da se proizvodi). Logično objašnjenje korak po
korak, tačne činjenice, malo humora. Bez rata i nacionalizma. 6 scena, 120-160 reči. Završi pitanjem gledaocima.
Naslov počinje sa "Šta bi bilo"."""),
    "auto": ("sr", True, """Video o automobilima za Balkansku publiku koji drži pažnju. Izaberi JEDNU od ovih vrsta:
(1) legenda balkanskih puteva: Yugo, Zastava 101 "Stojadin", Golf 2 "dvojka", Mercedes W124, Lada Niva,
Renault 4 "Kec", Opel Kadett, BMW E30, Audi 80, Fiat Punto — priča, zanimljivosti, zašto ga svi pamte;
(2) ludi automobilski rekordi i činjenice iz sveta; (3) humor "balkanski majstor" (popravka žicom, uvoz iz
Nemačke, "samo ga je baba vozila do crkve"); (4) auto mitovi: tačno ili netačno.
Tačne činjenice (godine, brojevi), ništa izmišljeno kao činjenica. 5-6 scena, 110-150 reči. Jaka prva rečenica,
završi pitanjem (npr. "Koji je vaš prvi auto?"). Na slikama automobili u crtanom 3D stilu, bez logotipa."""),
    "whatif": ("en", True, """"What if…?": a mind-blowing hypothetical (science, space, Earth, the human body,
everyday life), e.g. what if the Moon disappeared, what if you fell into the Mariana Trench, what if everyone
on Earth jumped at once, what if you stopped sleeping. Explain step by step with REAL science and correct
numbers, building to the most surprising consequence. 6-7 scenes, 130-170 words. Title starts with "What if"."""),
    "aita": ("en", False, """An "Am I wrong?" story in first person: family, roommates, wedding, work, neighbours,
money — strong hook in the first sentence, rising tension, a twist, and it ends by asking the viewer "Was I
wrong?". Original story. Describe the narrator character in detail in each picture so they look the same.
6 scenes, 130-160 words."""),
}

CHECK = """Check the facts in this video script. Script: {script}
Is every factual claim (dates, numbers, records, science) correct? Return ONLY JSON:
{{"ok": true|false, "wrong": "what is wrong (empty if ok)"}}"""


# ── pictures ───────────────────────────────────────────────────────────

def picture(prompt, out, seed, style=None):
    """AI picture for a scene: Cloudflare (Clip Studio API) first, Pollinations as backup."""
    STYLE = style or STYLES["toon"]
    try:
        api = json.loads((ROOT / "docs" / "api.json").read_text())["url"]
        r = requests.post(f"{api}/bot/image", headers={"X-Bot-Secret": os.environ.get("CS_SECRET", "")},
                          json={"prompt": STYLE + prompt, "steps": 4}, timeout=150)
        d = r.json()
        if d.get("image"):
            Path(out).write_bytes(base64.b64decode(d["image"]))
            return out
        print(f"[toon] cloudflare picture: {d.get('error')}")
    except Exception as e:
        print(f"[toon] cloudflare picture failed: {e}")
    import time
    from urllib.parse import quote
    for attempt in range(4):              # free backup allows about one picture every 15 seconds
        try:
            r = requests.get(f"https://image.pollinations.ai/prompt/{quote(STYLE + prompt)}",
                             params={"width": 1024, "height": 1104, "nologo": "true", "seed": seed + attempt,
                                     "model": "flux"}, timeout=180)
            if r.ok and r.headers.get("content-type", "").startswith("image"):
                # Pollinations prints "pollinations.ai" bottom-right even with nologo; a visible watermark makes
                # Instagram treat our own AI videos as reposts (carczarr flagged, 27 Dec) -> ask 80 px taller, cut it off
                import io
                img = Image.open(io.BytesIO(r.content)).convert("RGB")
                img.crop((0, 0, img.width, img.height - max(80, img.height // 14))).resize((1024, 1024)).save(out, quality=95)
                return out
            print(f"[toon] backup picture {r.status_code}: {r.text[:120]}")
        except Exception as e:
            print(f"[toon] backup picture failed: {e}")
        time.sleep(16 * (attempt + 1))
    raise RuntimeError(f"no picture for: {prompt[:80]}")


def frame(pic, out, accent):
    """1080x1920 still: blurred picture fills the screen, the sharp square picture sits in the middle."""
    img = Image.open(pic).convert("RGB")
    bgimg = img.resize((H, H)).crop(((H - W) // 2, 0, (H - W) // 2 + W, H)).filter(ImageFilter.GaussianBlur(28))
    bgimg = Image.blend(bgimg, Image.new("RGB", (W, H), (8, 10, 16)), 0.45)
    sq = img.resize((W - 60, W - 60))
    mask = Image.new("L", sq.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, sq.size[0], sq.size[1]), 36, fill=255)
    d = ImageDraw.Draw(bgimg)
    d.rounded_rectangle((24, PIC_Y - 6, W - 24, PIC_Y + sq.size[1] + 6), 42, fill=accent)
    bgimg.paste(sq, (30, PIC_Y), mask)
    bgimg.save(out, quality=94)
    return out


def zoom_clip(still, seconds, out, mode):
    frames = max(int(seconds * 30), 2)
    z = {"in": f"1+0.08*on/{frames}", "out": f"1.08-0.08*on/{frames}"}[mode]
    run(["ffmpeg", "-y", "-v", "error", "-i", str(still), "-vf",
         f"scale=1620:2880,zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps=30",
         "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
         str(out)], timeout=900)
    return out


# ── the video ──────────────────────────────────────────────────────────

BANK = ROOT / "data" / "vicevi.json"


def next_joke(used):
    """A real popular joke from data/vicevi.json that this page hasn't told yet."""
    try:
        bank = json.loads(BANK.read_text())
    except (OSError, ValueError):
        return None
    fresh = [j for j in bank if j["id"] not in used]
    return random.choice(fresh) if fresh else None


def script(cfg, series, used):
    from .formats import ask
    lang, factual, brief = SERIES[series]
    joke = next_joke(used) if series == "vic" else None
    if joke:
        cast = "\n".join(f"- {v}" for k, v in CHARACTERS.items() if k.split()[-1].lower() in joke["cast"].lower())
        brief = f"""Ispričaj TAČNO ovaj poznati vic kao mini crtani film. Zadrži istu poentu (poslednja scena), možeš
dodati par reči atmosfere, ali ne menjaj šalu:
"{joke['joke']}"
Likovi (opiši ih na slikama tačno ovako):
{cast or CAST}
3-5 scena, ukupno 60-100 reči. Poenta mora biti jasna i kratka, kao kad se priča u društvu."""
    base = COMMON_SR if lang == "sr" else COMMON_EN
    if SERIES_STYLE.get(series) != "toon":
        brief += ("\nSlike su REALISTIČNE fotografije (ne crtani): opiši ih kao fotograf, izmišljeni ljudi, bez "
                  "poznatih ličnosti." if lang == "sr" else
                  "\nPictures are REALISTIC cinematic photos (not cartoons): describe them like a photographer; "
                  "fictional people only, no celebrities.")
    if series == "auto":
        brief += ("\nAI za slike ne zna imena modela: za svaki auto u 'picture' opiši izgled tačno (oblik karoserije, "
                  "broj vrata, farovi, boja, epoha), npr. 'a small boxy white 1980s 3-door hatchback with square "
                  "headlights' za Yugo.")
    why, fix = "", ""
    for _ in range(4):
        s = ask(cfg, brief + fix + "\n\n" + base.format(used="; ".join(used[-40:]) or "-"))
        scenes = [x for x in s.get("scenes", []) if x.get("text") and x.get("picture")]
        if len(scenes) < 3:
            why = f"only {len(scenes)} usable scenes"
            continue
        s["scenes"] = scenes[:7]
        if joke:
            s["topic"] = joke["id"]
        if not factual:
            return s
        chk = ask(cfg, CHECK.format(script=json.dumps(s, ensure_ascii=False)))
        if chk.get("ok") is True:
            return s
        why = f"fact check: {str(chk.get('wrong'))[:150]}"
        print(f"[toon] fact check failed: {chk.get('wrong')}")
        # tell the next try what was wrong, and ask for a safer, well-known topic
        fix = (f"\nThe last script had a wrong or doubtful claim ({str(chk.get('wrong'))[:200]}). "
               "Pick a DIFFERENT topic with only well-known, safe facts, and avoid exact numbers you are unsure of."
               if lang != "sr" else
               f"\nPrethodna skripta je imala netačnu ili sumnjivu tvrdnju ({str(chk.get('wrong'))[:200]}). "
               "Izaberi DRUGU temu sa samo opštepoznatim, sigurnim činjenicama i bez brojeva u koje nisi siguran.")
    raise RuntimeError(f"no {series} script passed ({why or 'no reply'})")


def scene_times(scenes, words, total):
    """Start/end of each scene from the word timings (scene k starts at its first word)."""
    counts = [len(x["text"].split()) for x in scenes]
    starts, i = [], 0
    for c in counts:
        starts.append(0.0 if not starts else (words[min(i, len(words) - 1)][0] if words else 0))
        i += c
    ends = starts[1:] + [total]
    return [(s, max(e, s + 1.0)) for s, e in zip(starts, ends)]


STORIES = "stories"           # GitHub release with stories prepared overnight with Kaggle moving shots


def take_prepared(slot, folder):
    """A story prepared overnight for this slot (clipper/stories.py): (package, {scene: picture}, {scene: shot})."""
    import os
    repo = os.environ.get("GITHUB_REPOSITORY", "tralesmile/geTeAKlips")
    try:
        out = subprocess.run(["gh", "api", f"repos/{repo}/releases/tags/{STORIES}"], capture_output=True, text=True,
                             timeout=60)
        names = sorted(a["name"] for a in json.loads(out.stdout).get("assets", []))
    except Exception:
        return None
    pack = next((n for n in names if n.startswith(f"st_{slot}_") and n.endswith(".json")), None)
    if not pack:
        return None
    base = pack[:-5]
    files = [n for n in names if n.startswith(base)]
    for n in files:
        run(["gh", "release", "download", STORIES, "-R", repo, "-p", n, "-D", folder, "--clobber"])
    p = json.loads((folder / pack).read_text(encoding="utf-8"))
    pics = {int(k): folder / v for k, v in p.get("pics", {}).items() if (folder / v).exists()}
    shots = {int(k): folder / v for k, v in p.get("shots", {}).items() if (folder / v).exists()}
    p["_files"] = files
    return p, pics, shots


def drop_prepared(p):
    import os
    repo = os.environ.get("GITHUB_REPOSITORY", "tralesmile/geTeAKlips")
    for n in p.get("_files", []):
        subprocess.run(["gh", "release", "delete-asset", STORIES, n, "-R", repo, "-y"], capture_output=True)


def shot_clip(shot, still, seconds, out):
    """A Kaggle moving shot inside the story card (square box), held on its last frame if the scene is longer."""
    run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(still), "-i", str(shot), "-filter_complex",
         f"[1:v]scale={W - 60}:{W - 60}:flags=lanczos,fps=30,setsar=1,tpad=stop_mode=clone:stop_duration=60[s];"
         f"[0:v]fps=30,setsar=1[b];[b][s]overlay=30:{PIC_Y}:shortest=0",
         "-t", f"{seconds:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
         "-r", "30", str(out)], timeout=600)
    return out


def make(cfg, acct, folder, state):
    if switch("kaggle_video"):
        try:
            got = take_prepared(acct.get("slot", ""), folder)
        except Exception as e:
            print(f"[toon] prepared story: {e}")
            got = None
        if got:
            p, pics, shots = got
            s, series = p["script"], p["series"]
            lang = SERIES[series][0]
            print(f"[toon] using the story prepared overnight ({len(shots)} moving shot(s)): {s.get('title')}")
            out, _ = render(cfg, s, lang, SERIES_STYLE.get(series, "toon"), acct.get("handle", ""), folder,
                            reuse=pics, shots=shots)
            drop_prepared(p)
            comment = {"sr": "Šta vi mislite? 👇", "en": "What do you think? 👇"}[lang]
            return out, {"title": s.get("title") or series, "hook": s.get("title", ""),
                         "topic": f"{series}: {s.get('topic', '')}",
                         "caption": f"{s.get('caption', '')}\n{s.get('hashtags', '')}".strip(), "comment": comment,
                         "category": "2" if series == "auto" else ("28" if series == "whatif" else "23"),
                         "series": series}
    series_list = acct.get("series") or ["prica"]
    series_list = series_list if isinstance(series_list, list) else [series_list]
    key = f"toon_turn_{acct.get('slot', '')}"
    turn = state.get(key, 0)
    series = series_list[turn % len(series_list)]
    state[key] = turn + 1
    lang = SERIES[series][0]
    used = state.setdefault(f"toon_used_{series}", [])
    s = script(cfg, series, used)
    out, _ = render(cfg, s, lang, SERIES_STYLE.get(series, "toon"), acct.get("handle", ""), folder)
    used.append(s.get("topic") or s.get("title", ""))
    comment = {"sr": "Šta vi mislite? 👇", "en": "What do you think? 👇"}[lang]
    return out, {"title": s.get("title") or series, "hook": s.get("title", ""), "topic": f"{series}: {s.get('topic', '')}",
                 "caption": f"{s.get('caption', '')}\n{s.get('hashtags', '')}".strip(),
                 "comment": comment, "category": "2" if series == "auto" else ("28" if series == "whatif" else "23"),
                 "series": series}


def own_scenes(cfg, n, max_pics=None):
    """Which scenes get their own picture (spread out, always first and last); others reuse one."""
    max_pics = min(max_pics or int((cfg.get("formats") or {}).get("pictures_per_video", 4)), n)
    return sorted({0, n - 1} | {round(k * (n - 1) / max(max_pics - 1, 1)) for k in range(max_pics)})[:max_pics]


def render(cfg, s, lang, look, handle, folder, reuse=None, max_pics=None, shots=None):
    """Voice + pictures + captions for a finished script `s` (scenes with text + picture, title). `look` is a
    key of STYLES. `reuse` = {scene index: picture file} keeps pictures from an earlier version (Create page).
    Returns (video, {scene index: picture file})."""
    scenes = s["scenes"]
    reuse, pics = reuse or {}, {}

    text = " ".join(x["text"].strip() for x in scenes)
    mp3 = folder / "voice.mp3"
    words = voice.speak_best(text, lang, str(mp3))
    total = voice.duration(str(mp3)) + 0.7
    times = scene_times(scenes, words, total)

    accent = random.choice([(255, 214, 64), (154, 168, 255), (255, 143, 214), (67, 209, 158)])
    seed = random.randint(1, 10 ** 6)
    parts, stills = [], []
    max_pics = max_pics or int((cfg.get("formats") or {}).get("pictures_per_video", 4))
    # pick which scenes get their own picture (spread out, always first and last); others reuse one
    n = len(scenes)
    max_pics = min(max_pics, n)
    own = sorted({0, n - 1} | {round(k * (n - 1) / max(max_pics - 1, 1)) for k in range(max_pics)})[:max_pics]
    deep = switch("depth_motion")       # 3D depth camera moves instead of a flat zoom (owner, 27 Dec)
    depths, last_pic = {}, None
    for i, (sc, (a, b)) in enumerate(zip(scenes, times)):
        still = None
        if i in own:
            try:
                pic = reuse.get(i) or picture(sc["picture"], folder / f"pic{i}.jpg", seed + i, STYLES[look])
                pics[i] = pic
                still = frame(pic, folder / f"still{i}.jpg", accent)
                last_pic = pic
            except Exception as e:
                if not stills:
                    raise
                print(f"[toon] scene {i + 1}: {e}; reusing the previous picture")
        if still is None:
            still = stills[-1]
        stills.append(still)
        part = None
        if shots and i in shots:          # Kaggle moving shot made overnight (clipper/stories.py)
            try:
                part = shot_clip(shots[i], still, b - a, folder / f"z{i}.mp4")
            except Exception as e:
                print(f"[toon] moving shot failed, still picture: {e}")
        if part is None and deep and last_pic:
            try:
                from . import depth
                if last_pic not in depths:
                    depths[last_pic] = depth.depth_map(Image.open(last_pic).convert("RGB").resize((W - 60, W - 60)))
                part = depth.clip(last_pic, still, b - a, folder / f"z{i}.mp4", ("in", "right", "out", "left")[i % 4],
                                  (30, PIC_Y, W - 60), depth=depths[last_pic])
            except Exception as e:
                print(f"[toon] depth motion failed, plain zoom: {e}")
                deep = False
        parts.append(part or zoom_clip(still, b - a, folder / f"z{i}.mp4", "in" if i % 2 == 0 else "out"))
    lst = folder / "scenes.txt"
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
    silent = folder / "silent.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(silent)],
        timeout=600)

    ass = folder / "captions.ass"
    edit.write_ass(ass, words, s.get("title", ""), handle, total, "toon", 3.0)
    out = folder / "toon.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(silent), "-i", str(mp3), "-filter_complex",
         f"[0:v]subtitles=filename='{ass.resolve()}':fontsdir='{edit.FONT_DIR}'[v];"
         "[1:a]apad,loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]",
         "-map", "[v]", "-map", "[a]", "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "medium", "-crf", "21",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", str(out)], timeout=1500)
    return out, pics
