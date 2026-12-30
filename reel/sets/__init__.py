"""3D scenes ("sets") built from nothing in Blender: real light, mist, water, reeds, candles, camera moves.

A scene of an episode can ask for one instead of a photo:

    "set": {"name": "marsh", "options": {"eyes": true}}

The clips are rendered beforehand, on GitHub, by the workflow "6. Render 3D scenes" (tools/scenes.py), and kept as
files of the draft release "scenes". When the episode is made, its clips are downloaded and played under the
titles (film.Clip). A clip's name holds a fingerprint of the scene and of the set's script, so a changed scene or a
better set is rendered again by itself.

Each set is a Blender script in this folder, run as
    blender -b -P SET.py -- OUT_DIR SECONDS WIDTH HEIGHT SAMPLES FPS
with its options in the environment variable SET_OPTIONS (JSON).
"""
import glob
import hashlib
import json
import os
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SETS = sorted(os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(HERE, "*.py"))
              if not os.path.basename(p).startswith("_"))
FPS_RENDER = 15  # rendered at 15 frames a second, then smoothly interpolated to 30 (half the render time)
SIZE = (720, 1280)  # rendered at 720x1280 and scaled to 1080x1920 (Cycles on a CPU is slow)
SAMPLES = 16


def seconds_for(scene, speed=1.08):
    """How long the clip should be: the time to read the scene's words, with a little to spare."""
    words = len(str(scene.get("narration", "")).split())
    return round(max(words * 0.72 / speed + 1.2, 4.0), 1)


def fingerprint(scene):
    """Changes when the scene's set, its options, its length or the set's script change."""
    spec = scene.get("set") or {}
    name = spec.get("name", "")
    script = os.path.join(HERE, name + ".py")
    code = open(script, "rb").read() if os.path.exists(script) else b""
    data = json.dumps({"set": spec, "seconds": seconds_for(scene), "size": SIZE, "samples": SAMPLES},
                      sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha1(data + code).hexdigest()[:10]


def clip_name(number, index, scene):
    return "%03d-%02d-%s.mp4" % (int(number), index + 1, fingerprint(scene))


def render(scene, out, blender, ffmpeg="ffmpeg", options=None, quick=False):
    """Renders one scene's set to the video file out (1080x1920, 30 frames a second)."""
    spec = scene.get("set") or {}
    name = spec.get("name")
    if name not in SETS:
        raise ValueError("There is no 3D set called %r (there are: %s)" % (name, ", ".join(SETS)))
    seconds = seconds_for(scene)
    w, h = (360, 640) if quick else SIZE
    frames = tempfile.mkdtemp(prefix="set-")
    env = dict(os.environ, SET_OPTIONS=json.dumps(dict(spec.get("options") or {}, **(options or {})), ensure_ascii=False))
    cmd = [blender, "-b", "--python-exit-code", "1", "-P", os.path.join(HERE, name + ".py"), "--",
           frames + os.sep, str(seconds), str(w), str(h), str(8 if quick else SAMPLES), str(FPS_RENDER)]
    subprocess.run(cmd, check=True, env=env)
    vf = "minterpolate=fps=30:mi_mode=mci:mc_mode=aobmc:vsbmc=1,scale=1080:1920:flags=lanczos"
    subprocess.run([ffmpeg, "-y", "-v", "error", "-framerate", str(FPS_RENDER), "-i", os.path.join(frames, "f_%04d.jpg"),
                    "-vf", vf, "-c:v", "libx264", "-crf", "16", "-preset", "slow", "-pix_fmt", "yuv420p", out], check=True)
    shutil.rmtree(frames, ignore_errors=True)
    return out


def fetch(number, board, folder):
    """Downloads the clips of this episode that match it as written now (needs gh and GH_TOKEN, as on GitHub).
    Returns {scene index: path}; a scene whose clip is not rendered yet falls back to its picture."""
    want = {i: clip_name(number, i, s) for i, s in enumerate(board["scenes"]) if s.get("set")}
    if not want or not shutil.which("gh") or not os.environ.get("GH_TOKEN"):
        return {}
    try:
        out = subprocess.run(["gh", "release", "view", "scenes", "--json", "assets"], check=True,
                             capture_output=True, text=True).stdout
        kept = {a["name"] for a in json.loads(out).get("assets", [])}
    except (subprocess.CalledProcessError, ValueError):
        return {}
    os.makedirs(folder, exist_ok=True)
    got = {}
    for i, name in want.items():
        if name not in kept:
            print("  scene %d: its 3D clip is not rendered yet" % (i + 1))
            continue
        try:
            subprocess.run(["gh", "release", "download", "scenes", "--pattern", name, "--dir", folder, "--clobber"],
                           check=True, capture_output=True)
            got[i] = os.path.join(folder, name)
        except subprocess.CalledProcessError:
            print("  scene %d: its 3D clip could not be downloaded" % (i + 1))
    return got
