"""Free text-to-speech (Microsoft Edge neural voices via the edge-tts package, no key)
with per-word timings for captions.

speak(text, voice, out_mp3) -> [(start, end, word)] in seconds.
Voices used: sr-RS-NicholasNeural / sr-RS-SophieNeural (Serbian, reads latinica),
en-US-AndrewNeural / en-US-ChristopherNeural / en-US-AvaNeural (English).
"""
import asyncio
import json
import os
import random
import re
import subprocess

VOICES = {
    "sr": ["sr-RS-NicholasNeural", "sr-RS-SophieNeural"],
    "en": ["en-US-AndrewNeural", "en-US-ChristopherNeural", "en-US-AvaNeural"],
}


async def _speak(text, voice, out, rate):
    import edge_tts
    try:
        comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    except TypeError:                         # older edge-tts: word boundaries are the default
        comm = edge_tts.Communicate(text, voice, rate=rate)
    words, sentences = [], []
    with open(out, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                start = chunk["offset"] / 1e7
                item = (start, start + chunk["duration"] / 1e7, chunk["text"])
                (words if chunk["type"] == "WordBoundary" else sentences).append(item)
    if not words and sentences:               # spread each sentence's words over its time
        for s, e, t in sentences:
            ws = t.split()
            step = (e - s) / max(len(ws), 1)
            words += [(s + i * step, s + (i + 1) * step, w) for i, w in enumerate(ws)]
    return words


GEMINI_TTS_MODELS = ["gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts"]
GEMINI_VOICES = {"male": ["Orus"], "female": ["Kore"]}   # owner picked Orus (19 Dec)
STYLE = {
    "sr": "Pričaj ovo na srpskom kao momak sa Balkana koji drugaru u kafani priča šta mu se desilo: prirodno, "
          "opušteno, sa emocijom, malo brže, sa pauzama na pravim mestima. Ne čitaj kao spiker.",
    "en": "Tell this like a friend telling a crazy story: natural, casual, expressive, slightly fast.",
}


def gemini_speak(text, lang, out, voice_name=None, style=None):
    """Natural speech from Gemini TTS (uses the same free keys). Writes mp3, returns its path."""
    import base64
    from .llm import gemini_request
    voice_name = voice_name or random.choice(GEMINI_VOICES["male"])
    body = {"contents": [{"parts": [{"text": f"{style or STYLE[lang]}\n\n{text}"}]}],
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}}}}
    last = ""
    for model in GEMINI_TTS_MODELS:
        r = gemini_request(body, model, timeout=int(os.environ.get("GEMINI_TIMEOUT") or 240))
        if r.status_code >= 300:
            last = f"{model}: {r.status_code} {r.text[:200]}"
            continue
        parts = r.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
        data = next((p["inlineData"]["data"] for p in parts if "inlineData" in p), None)
        if not data:
            last = f"{model}: no audio"
            continue
        pcm = str(out) + ".pcm"
        open(pcm, "wb").write(base64.b64decode(data))
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", pcm,
                        "-b:a", "160k", str(out)], check=True, timeout=120)
        return out
    raise RuntimeError(f"gemini voice failed: {last}")


def align(text, audio, lang):
    """Word timings for known text. Whisper hears the voice; our script words are matched to the heard words
    (same word = exact time), and words between two matches share the time between them. Falls back to
    spreading by text length when too few words match. Captions therefore show the SCRIPT (correct text)
    at the moment it is spoken."""
    from difflib import SequenceMatcher
    from faster_whisper import WhisperModel
    from .analyze import load_audio_16k      # decode with ffmpeg (PyAV in faster-whisper can break)
    from .captions import to_latin
    model = WhisperModel("small", device="cpu", compute_type="int8")
    segs, _ = model.transcribe(load_audio_16k(audio), language=lang, word_timestamps=True, vad_filter=True)
    heard = [(w.start, w.end, w.word) for s in segs for w in (s.words or [])]
    ours = text.split()
    end_mark = lambda w: bool(re.search(r"[.!?…]$", w))   # noqa: E731
    if not heard:
        d = duration(str(audio))
        step = d / max(len(ours), 1)
        return [(i * step, (i + 1) * step, w, end_mark(w)) for i, w in enumerate(ours)]
    key = lambda w: re.sub(r"[^\w]", "", to_latin(w).lower())   # noqa: E731
    anchors = {}
    sm = SequenceMatcher(None, [key(w) for w in ours], [key(w) for _, _, w in heard], autojunk=False)
    for a, b, n in sm.get_matching_blocks():
        for k in range(n):
            anchors[a + k] = heard[b + k][:2]
    if len(anchors) >= max(3, 0.3 * len(ours)):
        first, last = heard[0][0], heard[-1][1]
        times = [None] * len(ours)
        for i, t in anchors.items():
            times[i] = t
        i = 0
        while i < len(ours):                  # fill gaps between matched words by character share
            if times[i]:
                i += 1
                continue
            j = i
            while j < len(ours) and not times[j]:
                j += 1
            t0 = times[i - 1][1] if i > 0 else first
            t1 = times[j][0] if j < len(ours) else last
            span = [len(w) + 1 for w in ours[i:j]]
            tot, acc = sum(span), 0
            for k, n in zip(range(i, j), span):
                s0 = t0 + (t1 - t0) * acc / tot
                acc += n
                times[k] = (s0, t0 + (t1 - t0) * acc / tot)
            i = j
        print(f"[voice] captions aligned: {len(anchors)}/{len(ours)} words matched exactly")
        return [(s0, max(e0, s0 + 0.08), w, end_mark(w)) for (s0, e0), w in zip(times, ours)]
    # map by position in the text (character share), robust to whisper mishearing words
    total_ours = sum(len(w) + 1 for w in ours)
    total_heard = sum(len(w.strip()) + 1 for _, _, w in heard)
    out, pos = [], 0
    marks, acc = [], 0
    for s, e, w in heard:
        n = len(w.strip()) + 1
        marks.append((acc / total_heard, (acc + n) / total_heard, s, e))
        acc += n
    def at(frac):
        for a, b, s, e in marks:
            if frac <= b:
                return s + (e - s) * ((frac - a) / max(b - a, 1e-6))
        return marks[-1][3]
    for w in ours:
        n = len(w) + 1
        out.append((at(pos / total_ours), at((pos + n - 1) / total_ours), w, end_mark(w)))
        pos += n
    return out


def speak_best(text, lang, out):
    """Gemini voice when it works (much more natural), else the Edge voice. Returns word timings."""
    try:
        gemini_speak(text, lang, out)
        return align(text, out, lang)
    except Exception as e:
        print(f"[voice] gemini voice not available, using edge voice: {e}")
        return speak(text, random.choice(VOICES[lang]), out, "+10%")


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", path],
                         capture_output=True, text=True, timeout=60).stdout
    return float(json.loads(out)["format"]["duration"])


def speak(text, voice, out, rate="+8%"):
    """Write `out` (mp3) and return word timings [(start, end, word, sentence_end)]."""
    text = re.sub(r"\s+", " ", text).strip()
    for attempt in range(3):
        try:
            words = asyncio.run(_speak(text, voice, out, rate))
            break
        except Exception as e:                # the service sometimes drops a connection
            if attempt == 2:
                raise RuntimeError(f"voice failed: {e}")
    return [(s, e, w, bool(re.search(r"[.!?…]$", w))) for s, e, w in words]


if __name__ == "__main__":   # python -m clipper.voice sr "tekst" out.mp3 -> both engines for comparison
    import sys
    lang, text, out = sys.argv[1], sys.argv[2], sys.argv[3]
    speak(text, VOICES[lang][0], out.replace(".mp3", "_edge.mp3"), "+10%")
    for v in ("Charon", "Orus", "Kore"):
        try:
            gemini_speak(text, lang, out.replace(".mp3", f"_gemini_{v}.mp3"), v)
        except Exception as e:
            print(v, e)
