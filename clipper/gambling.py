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


# ── finding the parts of a long stream without gambling ────────────────

STEP = 300             # one frame every 5 minutes
MAP_QUESTION = """You see {n} frames from a live stream, numbered 1 to {n} in this order. For each frame decide: is there
gambling on screen (slot machine, roulette, cards, crash game, sports bets, casino website, balance with a bet size)?
Return ONLY a JSON array with the numbers of the frames that DO show gambling, e.g. [3, 4, 7]. None: []"""


def stream_frames(url, times):
    """{second: jpeg} for a Kick/Twitch recording, read straight from the stream (no full download)."""
    from .common import run, ytdlp_base
    link = run(ytdlp_base() + ["-g", "-f", "best[height<=480]/worst", url], capture=True).strip().split("\n")[0]
    picky = ["-extension_picky", "0"] if "kick.com" in url else []
    out = {}
    for t in times:
        for extra in (picky, []) if picky else ([],):      # older ffmpeg doesn't know the option
            try:
                r = subprocess.run(["ffmpeg", "-v", "error", *extra, "-ss", str(t), "-i", link, "-frames:v", "1", "-vf",
                                    "scale=640:-2", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "6", "-"],
                                   capture_output=True, timeout=60)
            except subprocess.TimeoutExpired:
                break
            if r.stdout:
                out[t] = r.stdout
                break
    return out


def clean_parts(url, duration, cfg, shortest=600):
    """[[start, end], ...] of the stretches where no checked frame shows gambling, longest first."""
    import json
    times = list(range(60, int(duration) - 30, STEP))
    pics = stream_frames(url, times)
    if len(pics) < len(times) * 0.6:
        raise LLMError(f"only {len(pics)} of {len(times)} frames could be read")
    bad, order = {t for t in times if t not in pics}, sorted(pics)
    for i in range(0, len(order), 12):
        group = order[i: i + 12]
        parts = [{"text": MAP_QUESTION.format(n=len(group))}]
        for k, t in enumerate(group):
            parts += [{"text": f"Frame {k + 1}:"},
                      {"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(pics[t]).decode()}}]
        body = {"contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"maxOutputTokens": 4096, "temperature": 0}}
        for model in (cfg.get("llm") or {}).get("gemini_models") or GEMINI_MODELS:
            try:
                r = gemini_request(body, model, timeout=180)
                found = re.search(r"\[[\d,\s]*\]", reply_text(r.json())) if r.status_code < 400 else None
            except Exception:
                found = None
            if found:
                bad |= {group[n - 1] for n in json.loads(found.group(0)) if 1 <= n <= len(group)}
                break
        else:
            raise LLMError("gambling map failed: no AI answered")
    print("[gambling] " + "".join("X" if t in bad else "." for t in times) + f"  (X = gambling, every {STEP // 60} min)")
    out, start = [], None
    for t in times + [None]:
        if t is not None and t not in bad:
            start = t if start is None else start
            last = t
        elif start is not None:
            a, b = max(0, start - 60), min(duration, last + 120)
            if b - a >= shortest:
                out.append([int(a), int(b)])
            start = None
    return sorted(out, key=lambda p: p[0] - p[1])


def next_clean_window(vod, duration, state, cfg):
    """The next gambling-free stretch of this stream that wasn't clipped yet, or None. Checked once per stream."""
    maps = state.setdefault("clean_parts", {})
    if vod["id"] not in maps:
        maps[vod["id"]] = clean_parts(vod["url"], duration, cfg)
        for old in list(maps)[:-20]:
            del maps[old]
    if not maps[vod["id"]]:
        return None
    a, b = maps[vod["id"]].pop(0)
    top = cfg.get("chunk_hours", 1.5) * 3600
    if b - a > top + 600:                    # long stretch: the rest waits for the next run
        maps[vod["id"]].insert(0, [int(a + top), b])
        b = a + top
    return a, b
