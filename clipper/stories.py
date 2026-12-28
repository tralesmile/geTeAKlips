"""Overnight story preparation with free Kaggle moving shots (owner, 28 Dec 2026).

AI story slots (kind "toon": carczarr, yugoslovenko toons, MaloGaze what-if) are made at posting time. To give
them real AI motion without waiting, this job prepares tomorrow's stories at night:
  1. writes each story script the normal way (toons.script, same series turn and "already used" list),
  2. makes its pictures (toons.picture) and puts them on the public release "kaggle-video",
  3. one Kaggle run turns the FIRST picture of every story (the hook) into a ~5 s moving shot (kaggle_video.py),
  4. stores a package (st_<slot>_<stamp>.json + pictures + shot) on the release "stories".
At posting time toons.make takes the slot's oldest package (if switch `kaggle_video` is on), uses the shot for
scene 1 and the 3D motion for the rest. If nothing is prepared, the story is made the old way.

  python -m clipper.stories            # prepare up to one day of stories per slot (MAX_STORIES in total)
"""
import json
import os
import random
import subprocess
import time

from . import kaggle_video, toons
from .common import WORK, load_config, log_error, run, switch

REPO = os.environ.get("GITHUB_REPOSITORY", "tralesmile/geTeAKlips")
MAX_STORIES = int(os.environ.get("MAX_STORIES", "8"))
MOTION = """Write ONE short English prompt for an image-to-video AI that animates this picture for 5 seconds.
Picture: {pic}
What the narrator says over it: {text}
Describe only natural motion of what is already in the picture (people, faces, hands, hair, steam, cars, light),
plus a slow camera move (push in, pan or orbit). Never say "camera" as an object, never add new things, no text.
End with "one continuous shot". Max 45 words. Reply with the prompt only."""


def assets(tag):
    r = subprocess.run(["gh", "api", f"repos/{REPO}/releases/tags/{tag}"], capture_output=True, text=True, timeout=60)
    try:
        return [a["name"] for a in json.loads(r.stdout).get("assets", [])]
    except ValueError:
        return []


def ensure(tag, title):
    subprocess.run(["gh", "release", "create", tag, "-R", REPO, "--title", title, "--notes", title],
                   capture_output=True)


def main():
    if not switch("kaggle_video"):
        print("[stories] switch kaggle_video is off")
        return
    from .formats import load_state, save_state
    from .llm import complete
    from .post import profiles
    cfg = load_config()
    state = load_state()
    ensure(kaggle_video.TAG, "Kaggle AI video shots")
    ensure(toons.STORIES, "Stories prepared overnight (Kaggle moving shots)")
    have = assets(toons.STORIES)
    plan = []
    for slot, acct in profiles(cfg).items():
        if acct["kind"] != "toon" or acct.get("paused") or not acct.get("times"):
            continue
        waiting = sum(1 for n in have if n.startswith(f"st_{slot}_") and n.endswith(".json"))
        plan += [(slot, acct)] * max(0, len(acct["times"]) - waiting)
    plan = plan[:MAX_STORIES]
    print(f"[stories] preparing {len(plan)} stories: {[p[0] for p in plan]}")
    made, jobs = [], []
    for k, (slot, acct) in enumerate(plan):
        acct = dict(acct, slot=slot)
        try:
            series_list = acct.get("series") or ["prica"]
            series_list = series_list if isinstance(series_list, list) else [series_list]
            key = f"toon_turn_{slot}"
            turn = state.get(key, 0)
            series = series_list[turn % len(series_list)]
            used = state.setdefault(f"toon_used_{series}", [])
            s = toons.script(cfg, series, used)
            look = toons.STYLES[toons.SERIES_STYLE.get(series, "toon")]
            stamp = f"{time.strftime('%Y%m%d%H%M%S', time.gmtime())}{k:02d}"
            base = f"st_{slot}_{stamp}"
            folder = WORK / base
            folder.mkdir(parents=True, exist_ok=True)
            seed = random.randint(1, 10 ** 6)
            pics = {}
            for i in toons.own_scenes(cfg, len(s["scenes"])):
                pics[i] = toons.picture(s["scenes"][i]["picture"], folder / f"{base}_pic{i}.jpg", seed + i, look)
            run(["gh", "release", "upload", kaggle_video.TAG, "-R", REPO, pics[0], "--clobber"])
            prompt = complete(cfg, MOTION.format(pic=s["scenes"][0]["picture"], text=s["scenes"][0]["text"]),
                              max_tokens=200).strip().strip('"')
            jobs.append({"name": f"{base}_shot0", "prompt": prompt,
                         "image_url": f"https://github.com/{REPO}/releases/download/{kaggle_video.TAG}/{pics[0].name}"})
            state[key] = turn + 1
            used.append(s.get("topic") or s.get("title", ""))
            made.append((base, slot, series, s, pics, folder))
            print(f"[stories] {slot}: {s.get('title')} | motion: {prompt[:120]}")
        except Exception as e:
            print(f"[stories] {slot}: failed: {e}")
    save_state(state)
    if not made:
        return
    try:
        shots = kaggle_video.run_jobs(jobs)
    except Exception as e:
        log_error("stories", f"Kaggle moving shots failed, stories are kept with pictures only: {e}")
        shots = {}
    for base, slot, series, s, pics, folder in made:
        shot = shots.get(f"{base}_shot0")
        pack = {"slot": slot, "series": series, "script": s, "made_at": int(time.time()),
                "pics": {str(i): p.name for i, p in pics.items()}, "shots": {"0": shot.name} if shot else {}}
        (folder / f"{base}.json").write_text(json.dumps(pack, ensure_ascii=False, indent=1), encoding="utf-8")
        files = [*pics.values()] + ([shot] if shot else []) + [folder / f"{base}.json"]   # json last = complete
        run(["gh", "release", "upload", toons.STORIES, "-R", REPO, *map(str, files), "--clobber"])
        print(f"[stories] stored {base} ({'with' if shot else 'without'} a moving shot)")


if __name__ == "__main__":
    main()
