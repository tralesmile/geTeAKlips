"""Look at a clip before it is edited (owner, 23 Dec 2026).

Gemini sees a few frames of the raw 16:9 clip and decides:
  * frame: "vertical" (cut a 9:16 part, as before) or "wide" (keep the whole wide picture in the middle of the
    9:16 video on a blurred background) when the important action fills the whole width;
  * blur: fixed areas that could get the post restricted (casino / betting ads and promo codes, QR codes,
    phone numbers, addresses, licence plates, nudity, gore, another platform's logo or watermark);
  * skip: the clip itself is not safe to post (sex, real violence or gore, drug use, a child at risk).
The video files stay 9:16 for every account, because Shorts, Reels and TikTok need vertical videos.
If the AI can't answer, the clip is made the old way (never blocked by a failed check).
"""
import json
import re

from .gambling import frames
from .llm import GEMINI_MODELS, gemini_request, reply_text

QUESTION = """You are the safety and layout editor of a short-video channel. You see {n} frames, in time order,
from one 16:9 livestream / TV clip that will become a vertical (9:16) TikTok / Reels / Shorts video.

Answer ONLY with JSON:
{{"frame": "vertical" or "wide",
  "blur": [{{"x": 0-1, "y": 0-1, "w": 0-1, "h": 0-1, "what": "short label"}}],
  "skip": true or false,
  "why": "one short sentence"}}

frame: "vertical" when the important part (a face cam, one or two people close together, the middle of a game)
fits in a narrow 9:16 strip. "wide" ONLY when cutting would lose the point: people far apart on both sides,
a wide scene, text or a map across the whole screen.

blur: boxes (fractions of the full 16:9 frame, x/y = top-left corner) around fixed areas that platforms restrict:
casino, betting or crypto ads, promo codes and sponsor panels, QR codes, phone numbers, home addresses, licence
plates, nudity, gore, another platform's logo or watermark. Only areas visible in most frames, at most 4 boxes,
a bit larger than the thing itself. Ordinary game HUD, chat, names and faces are NOT blurred. Nothing: [].

CASINO (owner, 29 Dec): if an online casino / slots / roulette / betting game is on screen, put ONE blur box
over the whole game area (keep the streamer's face cam and chat clear), plus any casino ads or promo codes.
skip: true only if the clip itself cannot be posted even with blur: sexual content, real violence or gore,
drug use, a child at risk, self-harm, OR nothing is left once the casino is blurred (no face cam / person
visible, nothing funny to watch or hear)."""


def check(video, seconds, cfg):
    """{"frame": "vertical"|"wide", "blur": [[x, y, w, h], ...], "skip": bool, "why": str} or None."""
    pics = frames(video, seconds, count=6)
    if len(pics) < 3:
        return None
    body = {"contents": [{"role": "user", "parts": [{"text": QUESTION.format(n=len(pics))}] + [
                {"inlineData": {"mimeType": "image/jpeg", "data": p}} for p in pics]}],
            "generationConfig": {"maxOutputTokens": 2048, "temperature": 0}}
    for model in (cfg.get("llm") or {}).get("gemini_models") or GEMINI_MODELS:
        try:
            r = gemini_request(body, model, timeout=120)
            if r.status_code >= 400:
                continue
            m = re.search(r"\{.*\}", reply_text(r.json()), re.S)
            if not m:
                continue
            d = json.loads(m.group(0))
        except Exception:
            continue
        boxes = []
        for b in (d.get("blur") or [])[:4]:
            try:
                x, y, w, h = (min(max(float(b[k]), 0.0), 1.0) for k in ("x", "y", "w", "h"))
            except (KeyError, TypeError, ValueError):
                continue
            w, h = min(w, 1 - x), min(h, 1 - y)
            if 0.01 < w and 0.01 < h and w * h < 0.5:        # a huge box would hide the whole clip
                boxes.append([x, y, w, h])
        return {"frame": "wide" if str(d.get("frame")).lower() == "wide" else "vertical",
                "blur": boxes, "skip": bool(d.get("skip")), "why": str(d.get("why") or "")[:200],
                "what": [str(b.get("what", ""))[:40] for b in (d.get("blur") or [])[:4] if isinstance(b, dict)]}
    return None


def blur_graph(boxes, sw, sh, src="[vc]", out="[vb]"):
    """FFmpeg filter: strong blur inside each box of the 16:9 source."""
    if not boxes:
        return ""
    n = len(boxes)
    g = f"{src}split={n + 1}[base]" + "".join(f"[s{i}]" for i in range(n)) + ";"
    cur = "[base]"
    for i, (x, y, w, h) in enumerate(boxes):
        bx, by = int(x * sw) // 2 * 2, int(y * sh) // 2 * 2
        bw, bh = max(int(w * sw) // 2 * 2, 8), max(int(h * sh) // 2 * 2, 8)
        r = max(4, min(bw, bh) // 6)
        nxt = out if i == n - 1 else f"[o{i}]"
        g += (f"[s{i}]crop={bw}:{bh}:{bx}:{by},boxblur={r}:4[b{i}];"
              f"{cur}[b{i}]overlay={bx}:{by}{nxt};")
        cur = nxt
    return g
