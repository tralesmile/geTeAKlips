"""Commentator version of a clip, made only for Instagram (owner, 27 Dec 2026).

Instagram stops recommending accounts that mostly repost other people's videos with only subtitles or a credit
("This content may not be original to you": plavimikimaus, carczarr). What counts as original is our own humour,
commentary and voiceover on top. So the Instagram copy of a clip gets a funny Serbian commentator:

  1. a 1-2 s voice hook at the start + our meme text at the top for the whole clip;
  2. short jabs only in the natural pauses (Whisper finds where nobody talks), never over the streamer;
  3. the funniest second (Gemini watches and hears the clip) is left completely clean: no voice around it;
  4. while our voice talks the original sound only drops to ~45 %, then comes straight back;
  5. the last frame freezes ~2.8 s with a verdict card + a question for the comments.
The whole video and all of its sound stay. TikTok keeps the normal version, so Instagram never gets the same file.

  python -m clipper.commentary samples      # 2 samples from the queue -> release "samples" (komentar_N.mp4)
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

Napiši komentar koji dodaje NAŠ humor (mišljenje, poređenje, balkanska referenca), ne opisuje ono što se vidi:
- intro: glasovni hook za prve 1-2 sekunde, najviše {intro_w} reči (npr. "Pazi šta radi kad misli da ga niko ne gleda").
- jabs: kratke dosetke za pauze, za svaku datu pauzu najviše dati broj reči; slobodno izostavi pauzu ("" ).
  Pauze: {gaps}
- verdict: presuda na kraju, najviše 8 reči (npr. "Genije 1 : Igrica 0"), i question: pitanje za komentare,
  najviše 8 reči (npr. "Ko je kriv, on ili igrica?").
- top: tekst na vrhu ekrana kroz ceo klip, mem stil, najviše 7 reči (npr. "Kad kažeš mami da si zaradio").
Prirodan govorni srpski, latinica sa č ć š ž đ, bez psovki i prostih reči, bez vređanja naroda i vere, ne izmišljaj
činjenice o stvarnim ljudima (komentariši samo ono što se vidi).
Odgovori SAMO JSON: {{"intro": "...", "jabs": [{{"gap": 0, "text": "..."}}], "verdict": "...", "question": "...",
"top": "..."}}"""

JUDGE = """Ti si strogi urednik humora. Komentator na klipu ({story}):
intro: {intro}
dosetke: {jabs}
presuda: {verdict} | pitanje: {question} | tekst gore: {top}
funny 1-10 (da li dodaje pravi humor, a ne opisuje sliku?), serbian 1-10 (prirodan govorni srpski?).
Odgovori SAMO JSON: {{"funny": 0, "serbian": 0, "problems": "šta popraviti"}}"""


def pauses(clip, total, punch):
    """Gaps of 0.9 s+ where nobody talks (Whisper words), away from the punchline and the first 2 s."""
    from .analyze import load_audio_16k, whisper_model
    segs, _ = whisper_model("base").transcribe(load_audio_16k(str(clip)), vad_filter=True, word_timestamps=True)
    words = [(w.start, w.end) for s in segs for w in (s.words or [])]
    edges = [(0.0, 0.0)] + words + [(total, total)]
    out = []
    for (_, a), (b, _) in zip(edges, edges[1:]):
        a, b = a + 0.15, b - 0.15
        if b - a < 0.9 or a < 2.2:
            continue
        if punch is not None and a < punch + 1.6 and b > punch - 1.2:     # keep the punchline clean
            continue
        out.append((round(a, 2), round(min(b, a + 3.0), 2)))
    return out[:5]


def write(cfg, what, scene, gaps):
    story, people = scene.get("what_happens", ""), scene.get("people", "")
    punch = float(scene.get("punch_t") or 0)
    gap_text = "; ".join(f"{i}: {a:.1f}-{b:.1f}s, max {max(2, int((b - a) * WPS))} reči" for i, (a, b) in enumerate(gaps)) \
        or "(nema pauza: samo intro i presuda)"
    best, notes = None, ""
    for attempt in range(3):
        c = ask(cfg, WRITE.format(what=what, story=story, people=people, punch=punch, intro_w=5, gaps=gap_text)
                + (f"\nPRETHODNA VERZIJA ODBIJENA: {notes}\n" if notes else ""), 2500)
        jabs = "; ".join(f"{j.get('gap')}: {j.get('text')}" for j in c.get("jabs", []) if j.get("text"))
        g = ask(cfg, JUDGE.format(story=story, intro=c.get("intro"), jabs=jabs, verdict=c.get("verdict"),
                                  question=c.get("question"), top=c.get("top")), 800)
        f, s = int(g.get("funny") or 0), int(g.get("serbian") or 0)
        if re.search(RUDE, json.dumps(c, ensure_ascii=False), re.I):
            f, g["problems"] = min(f, 4), "proste reči zabranjene. " + str(g.get("problems"))
        print(f"[komentar] try {attempt + 1}: funny {f}, serbian {s}: {str(g.get('problems'))[:200]}")
        if best is None or f + s > best[0]:
            best = (f + s, c, f, s)
        if f >= 7 and s >= 8:
            break
        notes = str(g.get("problems"))
    c = captions.proofread_json(best[1], cfg, "sr", context="smešan komentar na klipu")
    c["checks"] = {"funny": best[2], "serbian": best[3]}
    return c


def say(text, out, kind="jab"):
    style = {"intro": "Ti si zarazno smešan balkanski komentator, uzbuđeno najavljuješ klip, brzo i živo:",
             "jab": "Ti si smešan balkanski komentator, ubaciš kratku dosetku, ironično i živo:",
             "verdict": "Ti si balkanski komentator, izgovaraš presudu dramatično, kao sudija na boksu:"}[kind]
    try:
        voice.gemini_speak(text, "sr", out, VOICE, style=style + " Prirodan govorni srpski. Izgovori samo ovo:")
    except Exception as e:
        print(f"[komentar] gemini voice failed, edge voice: {e}")
        voice.speak(text, voice.VOICES["sr"][0], str(out), "+12%")
    return voice.duration(str(out))


def fit(cfg, text, room, out, kind):
    d = say(text, out, kind)
    if d > room * 1.2:
        new = shorter(cfg, text, max(2, int(len(text.split()) * room / d)))
        if new != text:
            text, d = new, say(new, out, kind)
    tempo = min(max(d / room, 1.0), 1.2)
    return text, d / tempo, tempo


def ass_t(t):
    return f"0:{int(t // 60):02d}:{t % 60:05.2f}"


def esc(t):
    return str(t).replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def render(clip, total, c, lines, out, folder):
    end = total + TAIL
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
            "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
            "MarginR, MarginV, Encoding\n"
            f"Style: Top,{FONT},50,&H00101010,&H00101010,&H0000E1FF,&H0000E1FF,0,0,0,0,100,100,0,0,3,14,0,8,60,60,0,1\n"
            f"Style: Mic,{FONT},40,&H00FFFFFF,&H00FFFFFF,&H00000000,&HA0000000,0,0,0,0,100,100,0,0,3,10,0,8,60,60,0,1\n"
            f"Style: Verdict,{FONT},78,&H0000E1FF,&H0000E1FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,7,3,5,60,60,0,1\n"
            f"Style: Q,{FONT},54,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,5,2,5,70,70,0,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    ev = [f"Dialogue: 3,{ass_t(0)},{ass_t(total)},Top,,0,0,0,,{{\\pos(540,70)}}{esc(c.get('top', ''))}"]
    for at, length, text, kind in lines:
        if kind != "verdict":
            ev.append(f"Dialogue: 3,{ass_t(at)},{ass_t(at + length + 0.2)},Mic,,0,0,0,,{{\\pos(540,1640)}}KOMENTATOR: {esc(text)}")
    ev.append(f"Dialogue: 4,{ass_t(total)},{ass_t(end)},Verdict,,0,0,0,,{{\\pos(540,860)\\fad(150,0)}}{esc(c.get('verdict', ''))}")
    ev.append(f"Dialogue: 4,{ass_t(total + 0.4)},{ass_t(end)},Q,,0,0,0,,{{\\pos(540,1060)\\fad(200,0)}}{esc(c.get('question', ''))}")
    ass = folder / "komentar.ass"
    ass.write_text(head + "\n".join(ev) + "\n", encoding="utf-8")
    duck = "+".join(f"between(t,{at:.2f},{at + length:.2f})" for at, length, _, k in lines if k != "verdict") or "0"
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", clip]
    for i, l in enumerate(lines):
        cmd += ["-i", folder / f"k{i}.mp3"]
    mix = [f"[0:a]aresample=44100,volume={DUCK}:enable='{duck}',apad=pad_dur={TAIL}[o]"]
    for i, (at, length, _, _) in enumerate(lines):
        tempo = TEMPOS.get(i, 1.0)
        ms = int(at * 1000)
        mix.append(f"[{i + 1}:a]{f'atempo={tempo:.3f},' if tempo > 1.01 else ''}aresample=44100,"
                   f"adelay={ms}|{ms},volume=1.8[c{i}]")
    mix.append("[o]" + "".join(f"[c{i}]" for i in range(len(lines))) +
               f"amix=inputs={len(lines) + 1}:normalize=0:duration=first,alimiter=limit=0.95[a]")
    video = (f"[0:v]tpad=stop_mode=clone:stop_duration={TAIL},"
             f"drawbox=x=0:y=0:w=iw:h=ih:color=black@0.55:t=fill:enable='gte(t,{total:.2f})',"
             f"subtitles=filename='{ass.resolve()}':fontsdir='{FONT_DIR}'[v]")
    cmd += ["-filter_complex", ";".join([video] + mix), "-map", "[v]", "-map", "[a]", "-t", f"{end:.2f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
            "-movflags", "+faststart", out]
    run(cmd)


TEMPOS = {}


def make(clip, meta, out, cfg=None):
    """Commentator version of `clip` -> `out`. Returns the commentary dict (with checks)."""
    cfg = cfg or load_config()
    folder = Path(out).with_suffix("")
    folder.mkdir(parents=True, exist_ok=True)
    total = voice.duration(str(clip))
    what = f"{meta.get('credit') or meta.get('streamer', '')}: {meta.get('title') or meta.get('hook', '')}"
    scene = gemini_video(clip, LOOK.format(what=what), 1500)
    punch = scene.get("punch_t")
    punch = float(punch) if isinstance(punch, (int, float)) or str(punch).replace(".", "", 1).isdigit() else None
    gaps = pauses(clip, total, punch)
    c = write(cfg, what, scene, gaps)
    TEMPOS.clear()
    lines = []
    plan = [(0.15, 1.9, c.get("intro"), "intro")]
    jabs = {int(j.get("gap", -1)): j.get("text") for j in c.get("jabs", []) if j.get("text")}
    plan += [(a, b - a, jabs[i], "jab") for i, (a, b) in enumerate(gaps) if jabs.get(i)]
    plan.append((total + 0.25, TAIL - 0.4, f"{c.get('verdict', '')}! {c.get('question', '')}", "verdict"))
    for at, room, text, kind in plan:
        if not text:
            continue
        i = len(lines)
        text, length, tempo = fit(cfg, text, room, folder / f"k{i}.mp3", kind)
        TEMPOS[i] = tempo
        lines.append((at, min(length, room + 0.3), text, kind))
    render(clip, total, c, lines, out, folder)
    c.update({"scene": scene, "gaps": gaps, "lines": [{"at": a, "len": l, "text": t, "kind": k} for a, l, t, k in lines]})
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


if __name__ == "__main__":
    if (sys.argv[1:] or ["samples"])[0] == "samples":
        samples()
