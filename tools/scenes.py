"""The 3D scenes of the episodes waiting to be made: which still need rendering, rendering one, and fetching them.

    python tools/scenes.py plan              JSON list of {"number", "scene"} not yet in the release "scenes"
    python tools/scenes.py render N S OUT    renders scene S (1, 2, ...) of episode N into the folder OUT
    python tools/scenes.py fetch N FOLDER    downloads the clips of episode N that match the episode as written
    python tools/scenes.py quick N S OUT     a small, fast test render (360x640)

The release "scenes" is a draft (only the owner sees it); the workflow "6. Render 3D scenes" runs plan and render.
A scene that failed to render is simply planned again on the next run.
"""
import glob
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from reel import pictures  # noqa: E402
from reel import project as P  # noqa: E402
from reel import sets  # noqa: E402

RELEASE = "scenes"
EPISODES = os.path.join(P.ROOT, "channels", "asl", "episodes")


def episode(number):
    path = glob.glob(os.path.join(EPISODES, "%03d-*.json" % int(number)))[0]
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def gh(*args):
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def have():
    """The clip files already kept in the release."""
    try:
        out = gh("release", "view", RELEASE, "--json", "assets")
    except subprocess.CalledProcessError:
        return set()
    return {a["name"] for a in json.loads(out).get("assets", [])}


def waiting():
    """Episode numbers in the current style that are not posted yet."""
    with open(os.path.join(P.ROOT, "channels", "asl", "channel.json"), encoding="utf-8") as f:
        first = int(json.load(f).get("first_episode", 1))
    try:
        rows = json.loads(gh("release", "list", "--limit", "200", "--json", "tagName,isDraft"))
    except subprocess.CalledProcessError:
        rows = []
    posted = {int(r["tagName"].split("-")[1]) for r in rows
              if r["tagName"].startswith("asl-") and not r["isDraft"] and r["tagName"].split("-")[1].isdigit()}
    numbers = sorted(int(os.path.basename(p)[:3]) for p in glob.glob(os.path.join(EPISODES, "[0-9][0-9][0-9]-*.json")))
    return [n for n in numbers if n >= first and n not in posted]


def plan():
    kept = have()
    todo = []
    for n in waiting():
        for i, s in enumerate(episode(n)["scenes"]):
            if s.get("set") and sets.clip_name(n, i, s) not in kept:
                todo.append({"number": n, "scene": i + 1})
    return todo[:40]  # a day's work at most; the rest follows on the next run


def options(scene, folder):
    """Pictures named in the options (for example the pages of a book) are downloaded first."""
    opts = dict((scene.get("set") or {}).get("options") or {})
    if opts.get("pages"):
        paths = []
        for spec in opts["pages"]:
            got = pictures.fetch(spec, folder)
            if got:
                path = got["path"] + ".jpg"
                shutil.copy(got["path"], path)
                paths.append(path)
        opts["page_paths"] = paths
    return opts


def blender():
    return os.environ.get("BLENDER") or shutil.which("blender") or "blender"


def render(number, scene, out, quick=False):
    board = episode(number)
    s = board["scenes"][int(scene) - 1]
    os.makedirs(out, exist_ok=True)
    name = sets.clip_name(number, int(scene) - 1, s)
    path = os.path.join(out, name)
    sets.render(s, path, blender(), P.find_ffmpeg(), options(s, os.path.join(out, "pictures")), quick=quick)
    print("rendered", path)
    return path


def fetch(number, folder):
    """Downloads the clips that match the episode as it is written now; returns {scene index: path}."""
    board = episode(number)
    kept = have()
    os.makedirs(folder, exist_ok=True)
    got = {}
    for i, s in enumerate(board["scenes"]):
        if not s.get("set"):
            continue
        name = sets.clip_name(number, i, s)
        if name in kept:
            gh("release", "download", RELEASE, "--pattern", name, "--dir", folder, "--clobber")
            got[i] = os.path.join(folder, name)
        else:
            print("  scene %d: its 3D clip is not rendered yet" % (i + 1))
    return got


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "plan"
    if cmd == "plan":
        print(json.dumps(plan()))
    elif cmd in ("render", "quick"):
        render(sys.argv[2], sys.argv[3], sys.argv[4], quick=cmd == "quick")
    elif cmd == "fetch":
        print(json.dumps(fetch(sys.argv[2], sys.argv[3])))
    else:
        sys.exit(__doc__)
