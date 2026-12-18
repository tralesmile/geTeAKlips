"""Free text-to-speech (Microsoft Edge neural voices via the edge-tts package, no key)
with per-word timings for captions.

speak(text, voice, out_mp3) -> [(start, end, word)] in seconds.
Voices used: sr-RS-NicholasNeural / sr-RS-SophieNeural (Serbian, reads latinica),
en-US-AndrewNeural / en-US-ChristopherNeural / en-US-AvaNeural (English).
"""
import asyncio
import json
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
