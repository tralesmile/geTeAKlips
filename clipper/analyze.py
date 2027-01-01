"""Transcribe a VOD's audio, mark loud moments, and ask Claude for the best clips."""
import json
import os
import re
import subprocess
import sys

import numpy as np
import requests

_whisper = {}


def whisper_model(name):
    if name not in _whisper:
        from faster_whisper import WhisperModel
        _whisper[name] = WhisperModel(name, device="cpu", compute_type="int8")
    return _whisper[name]


def _decode(path, rate):
    """Decode audio to mono s16 PCM at `rate`, skipping broken pieces.
    Kick downloads sometimes have corrupt AAC (at the end, or near the start: "SBR was found
    before the first channel element"). 1st try: ignore bad packets. 2nd try: start 60 s in and
    pad the start with silence so timestamps still match the video."""
    base = ["ffmpeg", "-v", "error", "-err_detect", "ignore_err", "-fflags", "+discardcorrupt",
            "-max_error_rate", "1.0"]
    tail = ["-vn", "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"]
    errors = ""
    for skip in (0, 60, 300):
        proc = subprocess.run(base + (["-ss", str(skip)] if skip else []) + ["-i", str(path)] + tail,
                              capture_output=True)
        if not proc.returncode or len(proc.stdout) >= rate * 2 * 30:
            return b"\0" * (rate * 2 * skip) + proc.stdout
        errors = proc.stderr.decode(errors="ignore")[-300:]
    raise RuntimeError(f"audio decode failed: {errors}")


def load_audio_16k(path):
    """Decode any media file to 16 kHz mono float32 with ffmpeg (avoids PyAV)."""
    return np.frombuffer(_decode(path, 16000), dtype=np.int16).astype(np.float32) / 32768.0


def loudness_per_second(audio_path):
    """RMS loudness (dB) for each second of audio."""
    pcm = np.frombuffer(_decode(audio_path, 8000), dtype=np.int16).astype(np.float32)
    n = len(pcm) // 8000
    if n == 0:
        return np.array([])
    sec = pcm[: n * 8000].reshape(n, 8000)
    rms = np.sqrt((sec ** 2).mean(axis=1)) + 1e-6
    return 20 * np.log10(rms / 32768)


def fmt(t):
    t = int(t)
    return f"{t // 3600:d}:{t % 3600 // 60:02d}:{t % 60:02d}"


def build_transcript(audio_path, cfg, offset=0.0):
    model = whisper_model(cfg.get("whisper_model", "base"))
    segments, _ = model.transcribe(load_audio_16k(audio_path), language=cfg.get("language"),
                                   vad_filter=True, beam_size=1)
    loud = loudness_per_second(audio_path)
    threshold = np.percentile(loud, 97) if len(loud) else 0
    lines = []
    for s in segments:
        window = loud[int(s.start): int(s.end) + 1]
        tag = " [LOUD]" if len(window) and window.max() >= threshold else ""
        lines.append(f"[{fmt(s.start + offset)}] {s.text.strip()}{tag}")
    return "\n".join(lines)


PROMPT = """You are an expert short-form video editor making viral clips \
for TikTok, Instagram Reels and YouTube Shorts from a stream by {credit}.

Below is the timestamped transcript of the stream. [LOUD] marks screaming, \
laughing or big reactions.{hint} Pick the {n} best self-contained moments {focus}: \
funny fails, crazy chases, big reactions, surprising moments, memorable \
quotes. The streamer ({credit}) must be the main focus: their words and reactions \
drive the clip. Never pick moments that make them look bad. \
{learn}Viewers decide in the first 2 seconds, and clips that are watched to the end \
get shown to more people. So each clip must be {min_s}-{max_s} seconds (shorter \
is better when the moment allows), start the instant the action or line begins \
(no greetings, no setup, no dead air) and end right after the payoff, ideally \
on a beat that makes people rewatch. Clips must not overlap.

HONEST TEXT (platform rule, owner 21 Dec): hook, title, comment and caption must describe what \
really happens IN THIS CLIP. Name a game (e.g. GTA 6) only if the clip itself shows it being \
played or talks about it; a stream being "a GTA 6 stream" is NOT a reason to write GTA 6 when the \
moment is just chatting, IRL, music or another topic. Misleading titles and tags get accounts \
flagged on YouTube and TikTok.

CASINO (owner, 29 Dec): a moment during casino / slots play is allowed ONLY when the point is the streamer's \
reaction, words or story (shouting, laughing, rage, a funny line, talking with chat or friends) that is funny even \
without seeing the game. The casino screen will be blurred, so never pick a moment that needs the slots screen to \
be understood. Hooks, titles and captions never mention casino, slots, bets, spins, odds or gambling winnings.

Return ONLY a JSON array, best clip first, each item:
{{"start": "H:MM:SS", "end": "H:MM:SS",
  "peak": "H:MM:SS of the single funniest/loudest second inside the clip",
  "hook": "on-screen hook that makes people stay, names the streamer, max 7 words, \
no emojis, e.g. 'Lacy did NOT expect this' or 'Clix finds the worst car in Vice City'",
  "hook_b": "a second hook in a DIFFERENT style (if hook is a statement, make this a \
question or a curiosity gap, e.g. 'Why did Lacy just do this?'), same rules",
  "title": "YouTube title, max 70 chars: name the moment, include the streamer name \
(and 'GTA 6' only if the clip shows GTA 6 gameplay), no story spoilers",
  "game": "the game played IN THIS CLIP, e.g. 'GTA 6', or '' if none (just chatting, IRL)",
  "comment": "a short, fun question to post as the first comment, max 12 words, \
e.g. 'Who's watching the whole marathon?'",
  "caption": "80-150 characters, natural English for TikTok/Instagram search: \
include the streamer name and what happens (e.g. police chase, mission fail, a fan \
encounter, a freestyle; name the game only if it is in the clip). End with a short question \
to get comments."}}

TRANSCRIPT:
{transcript}"""


def to_seconds(ts):
    parts = [float(p) for p in str(ts).split(":")]
    total = 0.0
    for p in parts:
        total = total * 60 + p
    return total


def _first_json_array(text):
    """First '[' in the reply that starts a valid JSON list (skips prose like '[Lacy]')."""
    dec = json.JSONDecoder()
    for m in re.finditer(r"\[", text):
        try:
            val, _ = dec.raw_decode(text, m.start())
        except ValueError:
            continue
        if isinstance(val, list) and (not val or isinstance(val[0], dict)):
            return val
    return None


def parse_clips(text, cfg, duration, window_start=0.0):
    # AI sometimes writes almost-JSON: a comma before } or ], or curly quotes (genije, 24 Dec)
    text = re.sub(r",\s*([}\]])", r"\1", text.replace("\u201c", '"').replace("\u201d", '"'))
    match = re.search(r"\[.*\]", text, re.S)
    raw = None
    if match:
        try:
            raw = json.loads(match.group(0))
        except ValueError:
            # greedy match swallowed a non-JSON bracket (e.g. "[laughs]") before the array
            raw = _first_json_array(text)
    if raw is not None:
        pass
    elif "[" in text and "}" in text:
        # reply cut off (max_tokens): keep the complete items
        body = text[text.index("["): text.rindex("}") + 1]
        try:
            raw = json.loads(body + "]")
        except ValueError:
            raw = _first_json_array(body + "]") or []
    else:
        raise ValueError("model did not return a JSON array")
    clips, taken = [], []
    lo, hi = cfg["clip_min_seconds"], cfg["clip_max_seconds"]
    for c in raw:
        try:
            start, end = to_seconds(c["start"]), to_seconds(c["end"])
        except (KeyError, ValueError):
            continue
        if end - start < lo:
            end = start + lo
        if end - start > hi:
            end = start + hi
        if start < window_start or (duration and end > duration):
            continue
        if any(start < e and end > s for s, e in taken):
            continue
        taken.append((start, end))
        try:
            peak = to_seconds(c.get("peak", ""))
            peak = peak if start < peak < end else None
        except ValueError:
            peak = None
        clips.append({"start": start, "end": end, "peak": peak,
                      "hook": str(c.get("hook", ""))[:60],
                      "hook_b": str(c.get("hook_b", "") or "")[:60],
                      "title": str(c.get("title", ""))[:90],
                      "comment": str(c.get("comment", ""))[:150],
                      "caption": str(c.get("caption", ""))[:220]})
    return clips[: cfg["clips_per_vod"]]


def winners_note():
    """Hooks/titles that got the most views on our own accounts (state/winners.json,
    written by the daily stats job), so new clips learn from what works."""
    try:
        from .common import ROOT
        best = json.loads((ROOT / "state" / "winners.json").read_text())[:6]
    except (OSError, ValueError):
        return ""
    if not best:
        return ""
    lines = "\n".join(f'- "{w["hook"]}" ({w["views"]} views)' for w in best if w.get("hook"))
    try:                              # 1 Jan: the Grower's "what works this week" (clipper/growth.py)
        from .growth import note_for_clips
        now_note = note_for_clips()
    except Exception:
        now_note = ""
    return ((f"On our own accounts these hooks got the most views, so write hooks in a "
             f"similar style (don't copy them):\n{lines}\n\n") if lines else "") + now_note


def pick_clips(transcript, cfg, credit, duration, window_start=0.0, n=None, hint="",
               focus="(any game, IRL or just chatting)"):
    n = n or cfg["clips_per_vod"]
    hint = (f"\nIMPORTANT: this part of the stream is popular: {hint}. Find exactly "
            "that moment and cut it so it works on its own.") if hint else ""
    prompt = PROMPT.format(credit=credit, n=n, hint=hint, learn=winners_note(), focus=focus,
                           min_s=cfg["clip_min_seconds"],
                           max_s=cfg["clip_max_seconds"], transcript=transcript)
    if cfg.get("language") == "sr":
        prompt += ("\n\nIMPORTANT: this stream is in Serbian/Croatian/Bosnian and the clips are "
                   "for a Balkan audience. It may be any game or just chatting; name a "
                   "game only if it is in the clip. Write hook, title, comment and "
                   "caption in Serbian latinica (no Cyrillic), natural Balkan slang, the way a "
                   "Balkan meme page would. Hook max 7 words and names the streamer, e.g. "
                   "'Delić nije očekivao ovo' or 'Ljatif izgubio živce'. What goes viral with this "
                   "audience: MONEY (big wins, losing money, prices, debts), getting robbed or "
                   "scammed, arguments and fights, women/relationship drama and shocked "
                   "reactions. Strongly prefer those moments; skip quiet ones (eating, "
                   "showering, waiting, menus). Our best hooks so far: 'Ljatif opet opljačkan "
                   "usred snimanja', 'Zile ostao bez teksta zbog love', 'Mire se posvađao oko "
                   "tuđe žene'.")
    from .llm import complete
    text = complete(cfg, prompt, 12000)
    if not re.search(r"\[.*\]", text, re.S):
        # show why (truncated, refusal, empty transcript) so failures can be fixed
        print(f"model reply without JSON array (transcript {len(transcript)} chars): "
              f"{text[:300]!r}", file=sys.stderr)
    return parse_clips(text, dict(cfg, clips_per_vod=n), duration, window_start)
