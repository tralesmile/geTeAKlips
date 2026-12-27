"""Free "3D depth" motion for AI pictures (owner, 27 Dec 2026): instead of a plain zoom, the camera moves and
the near things (people, objects) move more than the background, like a real camera shot.

Depth Anything V2 Small (ONNX, ~100 MB, runs on the CPU of GitHub Actions; cached in ~/.cache/huggingface)
estimates how near each pixel is; OpenCV shifts every pixel by its nearness while the "camera" moves.
Used by toons.py for cartoon / picture stories and by the Create page. Switch: `depth_motion`.
If anything fails, toons.py falls back to the old zoom.
"""
import subprocess

import numpy as np
from PIL import Image, ImageDraw

MODEL = ("onnx-community/depth-anything-v2-small", "onnx/model.onnx")
_session = None


def session():
    global _session
    if _session is None:
        import onnxruntime as ort
        from huggingface_hub import hf_hub_download
        _session = ort.InferenceSession(hf_hub_download(*MODEL), providers=["CPUExecutionProvider"])
    return _session


def depth_map(img):
    """float32 nearness 0 (far) .. 1 (near), same size as `img` (PIL RGB)."""
    import cv2
    s = session()
    x = np.asarray(img.convert("RGB").resize((518, 518), Image.BICUBIC), np.float32) / 255.0
    x = (x - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
    x = x.transpose(2, 0, 1)[None]
    out = s.run(None, {s.get_inputs()[0].name: x})[0]
    d = np.squeeze(out).astype(np.float32)
    lo, hi = np.percentile(d, 2), np.percentile(d, 98)
    d = np.clip((d - lo) / max(hi - lo, 1e-6), 0, 1)
    d = cv2.resize(d, img.size, interpolation=cv2.INTER_CUBIC)
    return cv2.GaussianBlur(d, (0, 0), 3)        # soft edges = fewer tears around people


def clip(pic, still, seconds, out, mode, box, accent=None, depth=None, fps=30):
    """Video of `still` (1080x1920 card) with the square picture at `box` (x, y, size) moving in 3D.
    mode: "in" (push in), "out" (pull back), "left" / "right" (side move)."""
    import cv2
    card = np.asarray(Image.open(still).convert("RGB")).copy()
    x0, y0, size = box
    src = np.asarray(Image.open(pic).convert("RGB").resize((size, size), Image.LANCZOS))
    d = depth if depth is not None else depth_map(Image.fromarray(src))
    d = cv2.resize(d, (size, size)) if d.shape != (size, size) else d
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size, size), 36, fill=255)
    m = (np.asarray(mask, np.float32) / 255.0)[..., None]
    # grow near areas a little and blur hard, so edges of people bend instead of tearing / doubling
    d = cv2.GaussianBlur(cv2.dilate(d, np.ones((21, 21), np.uint8)), (0, 0), 14)
    gy, gx = np.mgrid[0:size, 0:size].astype(np.float32)
    cx = cy = (size - 1) / 2
    frames = max(int(seconds * fps), 2)
    amp = size * 0.028                                  # strongest shift (near things), in pixels
    proc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s",
                             f"{card.shape[1]}x{card.shape[0]}", "-r", str(fps), "-i", "-", "-c:v", "libx264",
                             "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(out)],
                            stdin=subprocess.PIPE)
    region = card[y0:y0 + size, x0:x0 + size].astype(np.float32)
    near = d - 0.5
    try:
        for f in range(frames):
            t = f / (frames - 1)
            e = t * t * (3 - 2 * t)                     # smooth start and stop
            if mode in ("in", "out"):
                z = 1.0 + 0.09 * (e if mode == "in" else 1 - e)
                push = (e if mode == "in" else 1 - e)
                # zoom the whole picture, near pixels "come closer" a bit more
                k = z * (1 + 0.04 * push * near)
                mx = cx + (gx - cx) / k
                my = cy + (gy - cy) / k
            else:
                s = (e - 0.5) * 2 * (1 if mode == "right" else -1)   # -1 .. 1
                z = 1.07
                mx = cx + (gx - cx) / z + s * amp * near
                my = cy + (gy - cy) / z + abs(s) * amp * 0.15 * near
            frame = cv2.remap(src, mx.astype(np.float32), my.astype(np.float32), cv2.INTER_LINEAR,
                              borderMode=cv2.BORDER_REFLECT)
            card[y0:y0 + size, x0:x0 + size] = (frame * m + region * (1 - m)).astype(np.uint8)
            proc.stdin.write(card.tobytes())
    finally:
        proc.stdin.close()
        proc.wait(timeout=600)
    if proc.returncode:
        raise RuntimeError("ffmpeg failed making the depth clip")
    return out


def sample():
    """Two real AI pictures with the 3D motion -> release "samples" as depth_sample.mp4 (nothing is posted)."""
    import os
    from pathlib import Path
    from . import toons
    from .common import WORK, run
    repo = os.environ.get("GITHUB_REPOSITORY", "tralesmile/geTeAKlips")
    WORK.mkdir(parents=True, exist_ok=True)
    look = next(iter(toons.STYLES))
    shots = [("a Balkan grandmother in a cosy village kitchen holding a big pot of sarma, steam rising, warm light", "in"),
             ("a young man standing next to an old red Yugo car on a snowy street at dusk, street lamps", "right"),
             ("two neighbours arguing over a wooden fence in a sunny village yard, chickens around", "out")]
    parts = []
    for i, (prompt, mode) in enumerate(shots):
        pic = toons.picture(prompt, WORK / f"dp{i}.jpg", 40 + i, toons.STYLES[look])
        still = toons.frame(pic, WORK / f"ds{i}.jpg", (255, 200, 0))
        parts.append(clip(pic, still, 4.0, WORK / f"dc{i}.mp4", mode, (30, toons.PIC_Y, toons.W - 60)))
    lst = WORK / "dlist.txt"
    lst.write_text("".join(f"file '{Path(p).resolve()}'\n" for p in parts))
    out = WORK / "depth_sample.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out])
    subprocess.run(["gh", "release", "create", "samples", "-R", repo, "--title", "Style samples (not posted)",
                    "--notes", "Review samples. Nothing here is posted."], capture_output=True)
    run(["gh", "release", "upload", "samples", "-R", repo, out, "--clobber"])
    print("depth sample uploaded")


if __name__ == "__main__":
    sample()
