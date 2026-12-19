"""Keep every post in state/posts.json when two workflows save at once.

The save step rebases with `-X theirs`, so when post.yml and compile.yml both
append to posts.json, the later one wins and the other's new entries vanish
(6 Dec: the 20:12 kai + gta posts were lost). Run this right after the pull:
it adds back any entry that is on origin/main but missing locally, and
commits the merged file. Exits 0 even when there is nothing to do.
"""
import json
import subprocess
from pathlib import Path

PATH = "state/posts.json"
ROOT = Path(__file__).resolve().parent.parent


def key(p):
    return (p.get("name"), p.get("request_id"), p.get("posted_at"))


def main():
    try:
        upstream = json.loads(subprocess.run(
            ["git", "show", f"origin/main:{PATH}"], cwd=ROOT,
            capture_output=True, text=True, check=True).stdout)
        local = json.loads((ROOT / PATH).read_text())
    except (subprocess.CalledProcessError, OSError, ValueError):
        return
    have = {key(p) for p in local}
    missing = [p for p in upstream if key(p) not in have]
    if not missing:
        return
    merged = sorted(local + missing, key=lambda p: p.get("posted_at") or 0)[-400:]
    # The log keeps only the newest 400 posts, so the "missing" ones can simply be the oldest,
    # already trimmed. Nothing new then: an empty commit would fail and block the push (19 Dec).
    if {key(p) for p in merged} == have:
        return
    (ROOT / PATH).write_text(json.dumps(merged, indent=1))
    subprocess.run(["git", "add", PATH], cwd=ROOT, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "Keep all posts in log"], cwd=ROOT, check=True)
    print(f"posts.json: kept {len(missing)} post(s) another run had saved")


if __name__ == "__main__":
    main()
