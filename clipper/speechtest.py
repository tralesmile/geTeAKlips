"""Compare speech models on waiting clips (workflow speech-test.yml). Prints only; changes nothing."""
import os
import time

from .common import WORK, clip_streamer, queue_assets, run
from .pink import transcribe


def main():
    who, count = os.environ.get("STREAMER", "pink"), int(os.environ.get("COUNT") or 3)
    names = sorted(a["name"] for a in queue_assets()
                   if a["name"].endswith(".mp4") and clip_streamer(a["name"]) == who)[:count]
    folder = WORK / "speech"
    folder.mkdir(parents=True, exist_ok=True)
    for n in names:
        run(["gh", "release", "download", "queue", "-p", n, "-D", folder, "--clobber"])
    for model in os.environ.get("MODELS", "small medium").split():
        t = time.time()
        transcribe(folder / names[0], model, words=True)      # load + warm up
        print(f"RESULT {model}: load + first clip {time.time() - t:.0f}s", flush=True)
        for n in names:
            t = time.time()
            words = transcribe(folder / n, model, words=True)
            print(f"RESULT {model} | {n} | {time.time() - t:.0f}s | {''.join(w[2] for w in words).strip()}",
                  flush=True)


if __name__ == "__main__":
    main()
