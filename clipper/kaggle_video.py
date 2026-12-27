"""Free AI video on Kaggle's free GPU (owner, 27 Dec 2026).

Kaggle gives a phone-verified account ~30 GPU hours a week (2x T4). A GitHub job pushes a small Python script
to Kaggle as a private "kernel"; it runs headless on the GPU with Wan 2.2 TI2V-5B (open model, Apache 2.0):
each AI picture becomes a ~5 s moving 480p shot. The job waits, downloads the shots and puts them on the
GitHub release "kaggle-video" (toons.py / the Create page can then use them instead of a still picture).

Prompts: describe the motion of what is already in the picture; never "at the camera" (the model then draws a
camera), add "one continuous shot". First good test (27 Dec): 5 s shot in 831 s on a T4, after ~50 min in Kaggle's queue.

Secrets (GitHub): KAGGLE_API_TOKEN (new Kaggle "API token"), or KAGGLE_USERNAME + KAGGLE_KEY (old kaggle.json).

  python -m clipper.kaggle_video test        # 1 AI picture -> 1 moving shot -> release "kaggle-video"
  python -m clipper.kaggle_video run <jobs.json>   # [{"name", "image_url", "prompt"}] -> shots
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from .common import WORK, log_error, run

REPO = os.environ.get("GITHUB_REPOSITORY", "tralesmile/geTeAKlips")
TAG = "kaggle-video"
SLUG = "clipstudio-video"

KERNEL = r'''
# Clip Studio: image -> short vertical video with Wan 2.2 TI2V-5B on Kaggle's free T4 GPU.
import json, os, subprocess, sys, time, traceback, urllib.request
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "diffusers>=0.35", "transformers", "accelerate",
                "ftfy", "imageio", "imageio-ffmpeg", "sentencepiece"], check=False)
os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"
import torch
from diffusers import WanImageToVideoPipeline, AutoencoderKLWan
from diffusers.utils import export_to_video, load_image
from transformers import AutoTokenizer, UMT5EncoderModel

JOBS = json.loads(__JOBS__)
OUT = "/kaggle/working"
log = {"started": time.time(), "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "none", "shots": []}
model = "Wan-AI/Wan2.2-TI2V-5B-Diffusers"
# 1st try ran out of GPU memory (T4 = 15 GB): the big text encoder now runs on the CPU, once per prompt,
# and the GPU only holds the video model.
tok = AutoTokenizer.from_pretrained(model, subfolder="tokenizer")
te = UMT5EncoderModel.from_pretrained(model, subfolder="text_encoder", torch_dtype=torch.bfloat16)

def embed(text):
    t = tok([text], padding="max_length", max_length=512, truncation=True, add_special_tokens=True,
            return_attention_mask=True, return_tensors="pt")
    with torch.no_grad():
        e = te(t.input_ids, t.attention_mask).last_hidden_state
    n = int(t.attention_mask.sum())
    e = torch.cat([e[:, :n], e.new_zeros(1, 512 - n, e.shape[-1])], dim=1)
    return e.to(torch.float16)

# Wan's own recommended negative prompt (Chinese) + ours: the first good test still drew fake letters
NEG = ("色调艳丽，过曝，静态，细节模糊不清，字幕，风格，作品，画作，画面，静止，整体发灰，最差质量，低质量，JPEG压缩残留，丑陋的，"
       "残缺的，多余的手指，画得不好的手部，画得不好的脸部，畸形的，毁容的，形态畸形的肢体，手指融合，静止不动的画面，杂乱的背景，"
       "三条腿，背景人很多，倒着走, text, letters, subtitles, watermark, logo, new objects appearing, scene cut")
emb = {j["name"]: (embed(j["prompt"]), embed(NEG)) for j in JOBS}
del te
vae = AutoencoderKLWan.from_pretrained(model, subfolder="vae", torch_dtype=torch.float32)
pipe = WanImageToVideoPipeline.from_pretrained(model, vae=vae, text_encoder=None, tokenizer=None,
                                               torch_dtype=torch.float16)
pipe.enable_model_cpu_offload()
try:
    pipe.vae.enable_tiling()
except Exception:
    pass
W, H, FRAMES = 480, 832, 81           # vertical 480p, ~5 s at 16 fps
for job in JOBS:
    t = time.time()
    try:
        path = f"{OUT}/in_{job['name']}.jpg"
        urllib.request.urlretrieve(job["image_url"], path)
        img = load_image(path).convert("RGB")
        # fill a vertical frame: crop the middle of the (square) picture
        s = img.height / H
        w = int(W * s)
        img = img.crop(((img.width - w) // 2, 0, (img.width - w) // 2 + w, img.height)).resize((W, H))
        pe, ne = emb[job["name"]]
        frames = pipe(image=img, prompt_embeds=pe.to("cuda"), negative_prompt_embeds=ne.to("cuda"),
                      height=H, width=W, num_frames=FRAMES, num_inference_steps=int(job.get("steps", 30)),
                      guidance_scale=5.0).frames[0]
        export_to_video(frames, f"{OUT}/{job['name']}.mp4", fps=16)
        log["shots"].append({"name": job["name"], "ok": True, "seconds": round(time.time() - t)})
    except Exception as e:
        log["shots"].append({"name": job["name"], "ok": False, "error": traceback.format_exc()[-1500:]})
    torch.cuda.empty_cache()
    json.dump(log, open(f"{OUT}/log.json", "w"), indent=1)
log["finished"] = time.time()
json.dump(log, open(f"{OUT}/log.json", "w"), indent=1)
'''


def env_ok():
    return bool(os.environ.get("KAGGLE_API_TOKEN") or (os.environ.get("KAGGLE_USERNAME") and os.environ.get("KAGGLE_KEY")))


def kaggle(*args, timeout=600, check=True):
    r = subprocess.run(["kaggle", *args], capture_output=True, text=True, timeout=timeout)
    if check and r.returncode:
        raise RuntimeError(f"kaggle {' '.join(args[:2])}: {(r.stderr or r.stdout)[-400:]}")
    return r.stdout


def user():
    if os.environ.get("KAGGLE_USERNAME"):
        return os.environ["KAGGLE_USERNAME"]
    out = kaggle("config", "view", check=False)
    for line in out.splitlines():
        if "username" in line.lower():
            return line.split(":", 1)[1].strip()
    raise RuntimeError("could not tell the Kaggle user name: add the GitHub secret KAGGLE_USERNAME")


def run_jobs(jobs, wait_hours=5.0):
    """Push the script with `jobs`, wait for Kaggle, download the shots. Returns {name: Path}."""
    if not env_ok():
        raise RuntimeError("no Kaggle key: add KAGGLE_API_TOKEN (or KAGGLE_USERNAME + KAGGLE_KEY) to GitHub secrets")
    folder = WORK / "kaggle"
    folder.mkdir(parents=True, exist_ok=True)
    who = user()
    (folder / "kernel.py").write_text(KERNEL.replace("__JOBS__", repr(json.dumps(jobs))), encoding="utf-8")
    (folder / "kernel-metadata.json").write_text(json.dumps({
        "id": f"{who}/{SLUG}", "title": SLUG, "code_file": "kernel.py", "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_internet": True,
        "dataset_sources": [], "competition_sources": [], "kernel_sources": []}, indent=1))
    r = subprocess.run(["kaggle", "kernels", "push", "-p", str(folder), "--accelerator", "NvidiaTeslaT4"],
                       capture_output=True, text=True, timeout=600)
    print(f"[kaggle] push: {r.returncode} {(r.stdout + r.stderr)[-600:]}", flush=True)
    if r.returncode or "error" in (r.stdout + r.stderr).lower():
        raise RuntimeError(f"Kaggle refused the script: {(r.stdout + r.stderr)[-300:]}")
    start, status = time.time(), ""
    while time.time() - start < wait_hours * 3600:
        time.sleep(60)
        status = kaggle("kernels", "status", f"{who}/{SLUG}", check=False).lower()
        print(f"[kaggle] {int((time.time() - start) / 60)} min: {status.strip()[-80:]}")
        if any(w in status for w in ("complete", "error", "cancel", "not found", "404", "401", "403")):
            break
    out = folder / "out"
    out.mkdir(exist_ok=True)
    kaggle("kernels", "output", f"{who}/{SLUG}", "-p", str(out), timeout=1800, check=False)
    log = {}
    if (out / "log.json").exists():
        log = json.loads((out / "log.json").read_text())
    print(f"[kaggle] status {status.strip()[-60:]}; log: {json.dumps(log)[:1500]}")
    shots = {j["name"]: out / f"{j['name']}.mp4" for j in jobs if (out / f"{j['name']}.mp4").exists()}
    if len(shots) < len(jobs):
        log_error("kaggle-video", f"{len(shots)} of {len(jobs)} moving shots made on Kaggle ({status.strip()[-60:]})")
    return shots


def publish(paths):
    subprocess.run(["gh", "release", "create", TAG, "-R", REPO, "--title", "Kaggle AI video shots",
                    "--notes", "Moving shots made on Kaggle's free GPU (clipper/kaggle_video.py)."], capture_output=True)
    if paths:
        run(["gh", "release", "upload", TAG, "-R", REPO, *map(str, paths), "--clobber"])


def test():
    """One AI picture (made the normal way) -> one moving shot."""
    from . import toons
    WORK.mkdir(parents=True, exist_ok=True)
    pic = toons.picture("a Balkan grandmother in a cosy village kitchen stirring a big pot of sarma, steam rising",
                        WORK / "kg_test.jpg", 7, toons.STYLES["toon"])
    publish([pic])                       # Kaggle downloads the picture from the public release
    url = f"https://github.com/{REPO}/releases/download/{TAG}/kg_test.jpg"
    shots = run_jobs([{"name": "kg_test", "image_url": url,
                       "prompt": "the grandmother stirs the pot, looks up and smiles warmly, steam rising, slow "
                                 "push in, warm kitchen light, 3D cartoon animation, one continuous shot"}])
    publish(list(shots.values()))
    print("test shots:", {k: str(v) for k, v in shots.items()})


if __name__ == "__main__":
    mode = (sys.argv[1:] or ["test"])[0]
    if mode == "run":
        jobs = json.loads(Path(sys.argv[2]).read_text())
        publish(list(run_jobs(jobs).values()))
    else:
        test()
