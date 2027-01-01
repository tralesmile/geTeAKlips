"""Commentator version of a clip, made only for Instagram (owner, 27 Dec 2026).

Instagram stops recommending accounts that mostly repost other people's videos with only subtitles or a credit
("This content may not be original to you": plavimikimaus, carczarr). What counts as original is our own humour,
commentary and voiceover on top. So the Instagram copy of a clip gets a funny Serbian commentator:

  1. the first frame is held ~2 s while the commentator says the hook; our meme text stays on top all clip;
  2. "pause and comment": at 1-2 sentence ends (Whisper word timings) the picture freezes ~2 s for a short jab,
     then the clip goes on; nobody is ever talked over and no second of the original is cut;
  3. the funniest second (Gemini watches and hears the clip) is never paused or commented near;
  4. the last frame freezes ~2.8 s with a verdict card + a question for the comments.
The whole video and all of its sound stay. TikTok keeps the normal version, so Instagram never gets the same file.

  python -m clipper.commentary samples      # 2 samples from the queue -> release "samples" (komentar_N.mp4)
  python -m clipper.commentary queue        # make the ".ig" commentator files for queued clips that need one
                                            # (slots with `commentary: true` and mirrors with `commentary: true`)
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from . import captions, voice
from .common import ROOT, WORK, clip_streamer, load_config, queue_assets, run
from .dub import RUDE, ask, gemini_video, jtext, shorter

REPO = os.environ.get("GITHUB_REPOSITORY", "tralesmile/geTeAKlips")
FONT_DIR = ROOT / "fonts"
FONT = "Archivo Black"
VOICE = "Algenib"          # one recognisable commentator voice on every account
WPS = 2.3
DUCK = 0.45
TAIL = 2.8

LOOK = """Watch AND listen to this short clip ({what}). We will add a funny Serbian commentator on top.
Answer ONLY with JSON:
{{"what_happens": "second by second, 3-6 short sentences, who is who",
  "punch_t": seconds of the single funniest moment (the reaction people share it for),
  "people": "names / roles of who is in it if you can tell (streamer, judge, contestant ...)",
  "mood": "one word"}}"""

WRITE = """Ti si najsmešniji balkanski komentator kratkih klipova na Instagramu (kao sportski komentator koji
komentariše svakodnevni haos). Klip: {what}
Šta se dešava: {story}
Ko je u klipu: {people}
Najsmešniji trenutak je u {punch:.1f}s — tu NE pričaš, pustiš original.

Napiši komentar koji dodaje NAŠ humor (mišljenje, poređenje, balkanska referenca), ne opisuje ono što se vidi.
Svaka replika je CELA, jasna rečenica koju svako odmah razume (ne dve nepovezane reči), sa poređenjem ili obrtom.
Primeri dobrog tona: "Ovo nije savet za pevanje, ovo je recept za ćevape." / "Dara klima glavom kao da je
razumela. Nije niko." / "Beležite, biće kontrolni iz sosa." / "Ovako moj ćale objašnjava kako da popravim auto."
- intro: glasovni hook pre klipa, najviše {intro_w} reči (npr. "Desingerica drži čas pevanja, beležite!").
- jabs: na datim mestima slika STANE i ti ubaciš dosetku (5-9 reči) na ono što je upravo rečeno ili urađeno:
  {gaps}
- verdict: presuda na kraju, najviše 8 reči (npr. "Genije 1 : Igrica 0"), i question: pitanje za komentare,
  najviše 8 reči (npr. "Ko je kriv, on ili igrica?").
- top: tekst na vrhu ekrana kroz ceo klip, mem stil, najviše 7 reči (npr. "Kad kažeš mami da si zaradio").
Prirodan govorni srpski, latinica sa č ć š ž đ, bez psovki i prostih reči, bez vređanja naroda i vere, ne izmišljaj
činjenice o stvarnim ljudima (komentariši samo ono što se vidi).
Odgovori SAMO JSON: {{"intro": "...", "jabs": [{{"gap": 0, "text": "..."}}], "verdict": "...", "question": "...",
"top": "..."}}"""

WRITE_EN = """You are the funniest commentator of short clips (like a sports commentator covering everyday chaos).
Clip: {what}
What happens: {story}
Who is in it: {people}
The funniest moment is at {punch:.1f}s. Do NOT talk there, let the original play.

Write commentary that adds OUR humour (an opinion, a comparison, a reference); never describe what people already see:
- intro: voice hook for the first 1-2 seconds, at most {intro_w} words.
- jabs: at these moments the picture STOPS and you drop a short one-liner (at most 6 words) about what was just said:
  {gaps}
- verdict: the final verdict, at most 8 words (e.g. "Genius 1 : Game 0"), and question: a question for the comments,
  at most 8 words.
- top: text at the top of the screen for the whole clip, meme style, at most 7 words.
Natural spoken English, no swearing, no insults about nations or religion, never invent facts about real people (comment
only on what is visible).
Reply ONLY with JSON: {{"intro": "...", "jabs": [{{"gap": 0, "text": "..."}}], "verdict": "...", "question": "...",
"top": "..."}}"""

JUDGE = """Ti si strogi urednik humora. Komentator na klipu ({story}):
intro: {intro}
dosetke: {jabs}
presuda: {verdict} | pitanje: {question} | tekst gore: {top}
funny 1-10 (da li bi se gledalac iz Srbije nasmejao? dodaje li pravi humor, a ne opisuje sliku? kriptične kratke
fraze od 2 reči koje niko ne razume = najviše 5), serbian 1-10 (prirodan govorni srpski?).
Odgovori SAMO JSON: {{"funny": 0, "serbian": 0, "problems": "šta popraviti"}}"""


JUDGE_EN = """You are a strict comedy editor. Commentator on a clip ({story}):
intro: {intro}
one-liners: {jabs}
verdict: {verdict} | question: {question} | text on top: {top}
funny 1-10 (does it add real humour instead of describing the picture?), serbian 1-10 (here: natural spoken English?).
Reply ONLY with JSON: {{"funny": 0, "serbian": 0, "problems": "what to fix"}}"""


def points(clip, total, punch, lang=None):
    """Where to pause for a jab: sentence ends (a word followed by a 0.25 s+ gap, best after . ? !), 2 s+ from
    the start/end, 2.5 s+ from the punchline, 4 s+ apart. Returns [(time, what was just said)], 1 for short clips."""
    from .analyze import load_audio_16k, whisper_model
    segs, _ = whisper_model("small").transcribe(load_audio_16k(str(clip)), language=lang, vad_filter=True,
                                                word_timestamps=True)
    words = [w for s in segs for w in (s.words or [])]
    cands = []
    for i, w in enumerate(words):
        nxt = words[i + 1].start if i + 1 < len(words) else total
        t = w.end + 0.05
        if nxt - w.end < 0.25 or t < 3 or t > total - 2.5:
            continue
        if punch is not None and abs(t - punch) < 2.5:
            continue
        said = " ".join(x.word.strip() for x in words[max(0, i - 12): i + 1])
        score = (2 if w.word.strip()[-1:] in ".?!" else 0) + min(nxt - w.end, 1.0)
        cands.append((score, round(t, 2), said))
    want = 1          # owner, 27 Dec: one pause in the middle + the ending (keeps the clip short)
    out = []
    for score, t, said in sorted(cands, reverse=True):
        if all(abs(t - o[0]) >= 4 for o in out):
            out.append((t, said))
        if len(out) == want:
            break
    return sorted(out)


def write(cfg, what, scene, gaps, lang="sr", wish=""):
    WRITE_, JUDGE_ = (WRITE, JUDGE) if lang == "sr" else (WRITE_EN, JUDGE_EN)
    story, people = scene.get("what_happens", ""), scene.get("people", "")
    punch = float(scene.get("punch_t") or 0)
    gap_text = "; ".join(f"{i}: u {t:.1f}s, upravo rečeno: \"{said}\"" for i, (t, said) in enumerate(gaps)) \
        or "(nema mesta: jabs prazan, samo intro i presuda)"
    best, notes = None, ""
    for attempt in range(3):
        c = ask(cfg, WRITE_.format(what=what, story=story, people=people, punch=punch, intro_w=7, gaps=gap_text)
                + (f"\nThe owner's wish for this video (follow it): {wish}\n" if wish else "")
                + (f"\nPRETHODNA VERZIJA ODBIJENA: {notes}\n" if notes else ""), 2500)
        jabs = "; ".join(f"{j.get('gap')}: {j.get('text')}" for j in c.get("jabs", []) if j.get("text"))
        g = ask(cfg, JUDGE_.format(story=story, intro=c.get("intro"), jabs=jabs, verdict=c.get("verdict"),
                                  question=c.get("question"), top=c.get("top")), 800)
        f, s = int(g.get("funny") or 0), int(g.get("serbian") or 0)
        if re.search(RUDE, json.dumps(c, ensure_ascii=False), re.I):
            f, g["problems"] = min(f, 4), "proste reči zabranjene. " + str(g.get("problems"))
        print(f"[komentar] try {attempt + 1}: funny {f}, serbian {s}: {str(g.get('problems'))[:200]}")
        if best is None or f + s > best[0]:
            best = (f + s, c, f, s)
        if f >= 8 and s >= 8:
            break
        notes = str(g.get("problems"))
    c = captions.proofread_json(best[1], cfg, lang, context="smešan komentar na klipu")
    c["checks"] = {"funny": best[2], "serbian": best[3]}
    return c


def say(text, out, kind="jab", lang="sr"):
    if lang != "sr":
        tone = {"intro": "You are a hilarious commentator, excitedly introducing a clip, fast and lively:",
                "jab": "You are a funny commentator dropping a quick ironic one-liner:",
                "verdict": "You are a commentator giving the final verdict, dramatic like a boxing announcer:"}[kind]
        try:
            voice.gemini_speak(text, "en", out, VOICE, style=tone + " Say only this:")
        except Exception as e:
            print(f"[komentar] gemini voice failed, edge voice: {e}")
            voice.speak(text, voice.VOICES["en"][0], str(out), "+12%")
        return voice.duration(str(out))
    style = {"intro": "Ti si zarazno smešan balkanski komentator, uzbuđeno najavljuješ klip, brzo i živo:",
             "jab": "Ti si smešan balkanski komentator, ubaciš kratku dosetku, ironično i živo:",
             "verdict": "Ti si balkanski komentator, izgovaraš presudu dramatično, kao sudija na boksu:"}[kind]
    try:
        voice.gemini_speak(text, "sr", out, VOICE, style=style + " Prirodan govorni srpski. Izgovori samo ovo:")
    except Exception as e:
        print(f"[komentar] gemini voice failed, edge voice: {e}")
        voice.speak(text, voice.VOICES["sr"][0], str(out), "+12%")
    return voice.duration(str(out))


def fit(cfg, text, room, out, kind, lang="sr"):
    d = say(text, out, kind, lang)
    if d > room * 1.2 and lang == "sr":
        new = shorter(cfg, text, max(2, int(len(text.split()) * room / d)))
        if new != text:
            text, d = new, say(new, out, kind)
    tempo = min(max(d / room, 1.0), 1.2)
    return text, d / tempo, tempo


def ass_t(t):
    return f"0:{int(t // 60):02d}:{t % 60:05.2f}"


def esc(t):
    return str(t).replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def render(clip, total, c, plan, out, folder):
    """plan: [(source_time, freeze_seconds, kind, text, voice_file, tempo)] for intro (t=0), jabs and verdict (t=end).
    Builds: freeze / play / freeze / play ... with the voice in each freeze."""
    freezes = sorted(plan, key=lambda p: (p[0], p[2] != "intro"))
    pieces, cur = [], 0.0
    for t, d, kind, _, _, _ in freezes:
        t = min(t, total)
        if t > cur:
            pieces.append(("play", cur, t))
            cur = t
        pieces.append(("freeze", min(t, total - 0.05), d, kind))
    if cur < total:
        pieces.insert(len(pieces) - 1 if freezes and freezes[-1][2] == "verdict" else len(pieces), ("play", cur, total))
    n = len(pieces)
    f = [f"[0:v]split={n}" + "".join(f"[sv{k}]" for k in range(n)),
         f"[0:a]aresample=44100,aformat=channel_layouts=stereo,asplit={n}" + "".join(f"[sa{k}]" for k in range(n))]
    timeline, at, events, voices = [], 0.0, [], []
    for k, p in enumerate(pieces):
        if p[0] == "play":
            _, a, b = p
            f.append(f"[sv{k}]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS[v{k}]")
            f.append(f"[sa{k}]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS[a{k}]")
            at += b - a
        else:
            _, t, d, kind = p
            f.append(f"[sv{k}]trim=start={t:.3f}:duration=0.04,setpts=PTS-STARTPTS,"
                     f"tpad=stop_mode=clone:stop_duration={d:.3f},trim=duration={d:.3f}[v{k}]")
            f.append(f"[sa{k}]atrim=duration=0.01,asetpts=PTS-STARTPTS,apad=whole_dur={d:.3f}[a{k}]")
            src = next(x for x in freezes if x[2] == kind and abs(min(x[0], total - 0.05) - t) < 0.06)
            voices.append((at + 0.15, src[4], src[5]))
            events.append((at, d, kind, src[3]))
            at += d
    f.append("".join(f"[v{k}][a{k}]" for k in range(n)) + f"concat=n={n}:v=1:a=1[vc][ac]")
    end = at
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
            "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
            "MarginR, MarginV, Encoding\n"
            f"Style: Top,{FONT},50,&H00101010,&H00101010,&H0000E1FF,&H0000E1FF,0,0,0,0,100,100,0,0,3,14,0,8,60,60,0,1\n"
            f"Style: Jab,{FONT},64,&H00101010,&H00101010,&H00FFFFFF,&H00FFFFFF,0,0,0,0,100,100,0,0,3,18,0,5,70,70,0,1\n"
            f"Style: Verdict,{FONT},78,&H0000E1FF,&H0000E1FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,7,3,5,60,60,0,1\n"
            f"Style: Q,{FONT},54,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,5,2,5,70,70,0,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    ev = [f"Dialogue: 3,{ass_t(0)},{ass_t(end)},Top,,0,0,0,,{{\\pos(540,70)}}{esc(c.get('top', ''))}"]
    dark = []
    for a, d, kind, text in events:
        if kind == "verdict":
            ev.append(f"Dialogue: 4,{ass_t(a)},{ass_t(a + d)},Verdict,,0,0,0,,{{\\pos(540,860)\\fad(150,0)}}"
                      f"{esc(c.get('verdict', ''))}")
            ev.append(f"Dialogue: 4,{ass_t(a + 0.4)},{ass_t(a + d)},Q,,0,0,0,,{{\\pos(540,1060)\\fad(200,0)}}"
                      f"{esc(c.get('question', ''))}")
        else:
            ev.append(f"Dialogue: 4,{ass_t(a)},{ass_t(a + d)},Jab,,0,0,0,,{{\\pos(540,960)\\fad(100,0)}}{esc(text)}")
        dark.append(f"between(t,{a:.2f},{a + d:.2f})")
    ass = folder / "komentar.ass"
    ass.write_text(head + "\n".join(ev) + "\n", encoding="utf-8")
    f.append(f"[vc]drawbox=x=0:y=0:w=iw:h=ih:color=black@0.45:t=fill:enable='{'+'.join(dark) or '0'}',"
             f"subtitles=filename='{ass.resolve()}':fontsdir='{FONT_DIR}'[v]")
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", clip]
    for _, file, _ in voices:
        cmd += ["-i", file]
    for i, (a, _, tempo) in enumerate(voices):
        ms = int(a * 1000)
        f.append(f"[{i + 1}:a]{f'atempo={tempo:.3f},' if tempo > 1.01 else ''}aresample=44100,"
                 f"aformat=channel_layouts=stereo,adelay={ms}|{ms},volume=1.8[c{i}]")
    f.append("[ac]" + "".join(f"[c{i}]" for i in range(len(voices))) +
             f"amix=inputs={len(voices) + 1}:normalize=0:duration=first,alimiter=limit=0.95[a]")
    cmd += ["-filter_complex", ";".join(f), "-map", "[v]", "-map", "[a]", "-t", f"{end:.2f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", "30", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out]
    run(cmd)
    return events


TEMPOS = {}


def make(clip, meta, out, cfg=None, lang="sr", wish="", top=""):
    """Commentator version of `clip` -> `out`. Returns the commentary dict (with checks).
    Create page: lang "en", the owner's `wish`, and `top` = his own words for the text on top."""
    cfg = cfg or load_config()
    folder = Path(out).with_suffix("")
    folder.mkdir(parents=True, exist_ok=True)
    total = voice.duration(str(clip))
    what = f"{meta.get('credit') or meta.get('streamer', '')}: {meta.get('title') or meta.get('hook', '')}"
    scene = gemini_video(clip, LOOK.format(what=what), 1500)
    punch = scene.get("punch_t")
    punch = float(punch) if isinstance(punch, (int, float)) or str(punch).replace(".", "", 1).isdigit() else None
    st = {s["name"]: s for s in cfg.get("streamers", [])}.get(meta.get("streamer"))
    lang = "en" if st and st.get("language") != "sr" else "sr"
    gaps = points(clip, total, punch, lang)
    c = write(cfg, what, scene, gaps, lang, wish)
    if top:
        c["top"] = top
    jabs = {int(j.get("gap", -1)): j.get("text") for j in c.get("jabs", []) if j.get("text")}
    # the picture is frozen while the commentator talks, so a line may take up to 4 s: never cut a joke short
    todo = [(0.0, c.get("intro"), "intro", 4.0)]
    todo += [(t, jabs[i], "jab", 4.0) for i, (t, _) in enumerate(gaps) if jabs.get(i)]
    todo.append((total, f"{c.get('verdict', '')}! {c.get('question', '')}", "verdict", 5.0))
    plan = []
    for k, (t, text, kind, room) in enumerate(todo):
        if not text:
            continue
        text, length, tempo = fit(cfg, text, room, folder / f"k{k}.mp3", kind, lang)
        plan.append((t, max(room if kind == "verdict" else 0, length + 0.45), kind, text, str(folder / f"k{k}.mp3"), tempo))
    events = render(clip, total, c, plan, out, folder)
    c.update({"scene": scene, "points": gaps, "lines": [{"at": a, "len": d, "kind": k, "text": t} for a, d, k, t in events]})
    return c


def samples():
    """2 samples (one Pinkove Zvezde, one streamer) from the queue; nothing is posted or removed."""
    cfg = load_config()
    names = [a["name"] for a in queue_assets() if a["name"].endswith(".mp4")]
    picks = []
    for want in (["pink"], ["genije", "ljatif", "zile", "bakaprase", "delic", "tutz"]):
        hit = next((n for n in sorted(names, reverse=True) if clip_streamer(n) in want), None)
        if hit:
            picks.append(hit)
    subprocess.run(["gh", "release", "create", "samples", "-R", REPO, "--title", "Style samples (not posted)",
                    "--notes", "Review samples. Nothing here is posted."], capture_output=True)
    WORK.mkdir(parents=True, exist_ok=True)
    for k, n in enumerate(picks, 1):
        for f in (n, n[:-4] + ".json"):
            run(["gh", "release", "download", "queue", "-R", REPO, "-p", f, "-D", WORK, "--clobber"], check=False)
        meta = {}
        if (WORK / (n[:-4] + ".json")).exists():
            meta = json.loads((WORK / (n[:-4] + ".json")).read_text(encoding="utf-8"))
        meta.setdefault("streamer", clip_streamer(n))
        out = WORK / f"komentar_{k}.mp4"
        try:
            c = make(WORK / n, meta, out, cfg)
        except Exception as e:
            print(f"[komentar] {n}: failed: {e}")
            continue
        (WORK / f"komentar_{k}.json").write_text(json.dumps({"source": n, **c}, ensure_ascii=False, indent=1),
                                                 encoding="utf-8")
        run(["gh", "release", "upload", "samples", "-R", REPO, out, WORK / f"komentar_{k}.json", "--clobber"])
        print(f"[komentar] sample {k} from {n}: {c.get('checks')} top: {c.get('top')}")


def needed(cfg):
    """Streamers whose clips go to an Instagram account that wants the commentator version."""
    from .post import profiles
    out = set()
    for acct in profiles(cfg).values():
        if acct.get("paused"):
            continue
        m = acct.get("mirror") or {}
        if acct.get("commentary") or (m.get("commentary") and not m.get("paused")):
            out |= set(acct["streamers"])
    return out


def queue():
    """Newest queued clips of those streamers without a ".ig" file get one (COUNT per run, funny 6+ only)."""
    cfg = load_config()
    want = needed(cfg)
    assets = queue_assets()
    have = {a["name"] for a in assets}
    log_path = ROOT / "state" / "komentar.json"
    try:
        done = json.loads(log_path.read_text())
    except (OSError, ValueError):
        done = {}
    todo = [n for n in sorted(have, reverse=True) if n.endswith(".mp4") and clip_streamer(n) in want
            and n[:-4] + ".ig" not in have and n not in done]
    print(f"[komentar] {len(todo)} clips need a commentator version ({', '.join(sorted(want))})")
    WORK.mkdir(parents=True, exist_ok=True)
    made = 0
    start = time.time()
    save = lambda: log_path.write_text(json.dumps(done, ensure_ascii=False, indent=1))  # noqa: E731
    for n in todo:
        if made >= int(os.environ.get("COUNT", "3")):
            break
        if time.time() - start > 60 * 60:     # 1 Jan: stop before the 80-min step limit, the next run goes on
            print("[komentar] 60 min used, the rest waits for the next run")
            break
        for f in (n, n[:-4] + ".json"):
            run(["gh", "release", "download", "queue", "-R", REPO, "-p", f, "-D", WORK, "--clobber"], check=False)
        if not (WORK / n).exists():
            continue
        meta = {}
        if (WORK / (n[:-4] + ".json")).exists():
            meta = json.loads((WORK / (n[:-4] + ".json")).read_text(encoding="utf-8"))
        meta.setdefault("streamer", clip_streamer(n))
        out = WORK / (n[:-4] + "_komentar.mp4")      # its work folder must not be named like the .ig file
        try:
            c = make(WORK / n, meta, out, cfg)
        except Exception as e:
            print(f"[komentar] {n}: failed: {e}")
            done[n] = {"failed": str(e)[:200], "at": int(time.time())}
            save()
            continue
        f = int(c.get("checks", {}).get("funny") or 0)
        done[n] = {"funny": f, "serbian": c.get("checks", {}).get("serbian"), "top": c.get("top"),
                   "lines": [l["text"] for l in c.get("lines", [])], "at": int(time.time())}
        save()                  # saved after every clip, so a cut-off run never redoes the same clips
        if f < 6:
            print(f"[komentar] {n}: not funny enough ({f}/10), no Instagram version")
            continue
        ig = WORK / (n[:-4] + ".ig")
        out.replace(ig)
        run(["gh", "release", "upload", "queue", "-R", REPO, ig, "--clobber"])
        made += 1
        print(f"[komentar] {n}: commentator version ready ({f}/10): {c.get('top')}")
    for k in [k for k, v in done.items() if time.time() - v.get("at", 0) > 14 * 86400]:
        del done[k]
    log_path.write_text(json.dumps(done, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    mode = (sys.argv[1:] or ["samples"])[0]
    if mode == "queue":
        queue()
    else:
        samples()
