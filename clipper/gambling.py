"""Keeps casino footage out of clips (streamers with `skip_gambling: true`, e.g. Baka Prase).

Two checks: gambling words in what is said or written, then Gemini looks at frames of the clip.
When the pictures can't be checked, the clip is not made: better no clip than a casino clip.
"""
import base64
import re
import subprocess

from .llm import GEMINI_MODELS, LLMError, gemini_request, reply_text

WORDS = re.compile(r"\b(slot(ov\w*|s|a|u|i)?|kazin\w*|casin\w*|kock(a|e|i|u|am\w*|anj\w*|ar\w*|ao|ali)|kladi\w*|kladion\w*|"
                   r"rulet\w*|blackjack|kockmas|opklad\w*|tiket\w*|blek ?d[zž]ek|jackpot|d[zž]ekpot\w*|spin(ov\w*|uj\w*|a|s)?|bonus ?(buy|hunt|baj)\w*|"
                   r"free ?spin\w*|depozit\w*|stake|gates of olympus|sweet bonanza|multiplikator\w*)\b", re.I)

QUESTION = """These are frames from one short clip of a live stream. Is there any gambling on screen: slot machines,
roulette, card tables, crash or plinko games, sports bets, a casino website, a balance with a bet size, or casino
advertising or logos (even small, in a corner)? Answer with ONE word: YES or NO."""


def words(*texts):
    """The first gambling word in the texts, or None."""
    m = WORDS.search(" ".join(str(t or "") for t in texts))
    return m.group(0) if m else None


def frames(video, seconds, count=5):
    out = []
    for i in range(count):
        at = seconds * (i + 0.5) / count
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{at:.2f}", "-i", str(video), "-frames:v", "1",
                            "-vf", "scale=960:-2", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "5", "-"],
                           capture_output=True, timeout=120)
        if r.stdout:
            out.append(base64.b64encode(r.stdout).decode())
    return out


def on_screen(video, seconds, cfg):
    """True when a frame shows gambling. Raises LLMError when no AI could look."""
    pics = frames(video, seconds)
    if len(pics) < 3:
        raise LLMError("no frames to check for gambling")
    body = {"contents": [{"role": "user", "parts": [{"text": QUESTION}] + [
                {"inlineData": {"mimeType": "image/jpeg", "data": p}} for p in pics]}],
            "generationConfig": {"maxOutputTokens": 2048, "temperature": 0}}
    last = ""
    for model in (cfg.get("llm") or {}).get("gemini_models") or GEMINI_MODELS:
        try:
            r = gemini_request(body, model, timeout=120)
        except Exception as e:
            last = str(e)[:150]
            continue
        answer = reply_text(r.json()).strip().upper() if r.status_code < 400 else ""
        if re.match(r"\W*(YES|NO)\b", answer):
            return "YES" in answer[:6]
        last = f"{model} {r.status_code}: {answer[:60]}"
    raise LLMError(f"gambling check failed: {last}")
