"""Settings, project folders and checks on the storyboard."""
import glob
import importlib.util
import json
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_EXT = (".glb", ".gltf", ".obj", ".fbx", ".blend")

OBJECTS = ("phone laptop coins coin clock bulb rocket book tea house heart star gear camera lock trophy battery "
           "chat magnifier gift plant robot mic car bag pizza globe "
           "tooth toothbrush stethoscope pills thermometer medkit clipboard water calendar "
           "apple ball cat duck fish sun moon tree crayon "
           "tablet arch malwiya ziggurat gate roundcity pencil plank jeans crown brick fire sand window coffee orange ship").split()
TEMPLATES = ("hero", "versus", "swarm", "chart", "steps", "reveal", "count")
CAMERAS = ("push_in", "pull_out", "orbit", "crane_up", "drift")
EFFECTS = ("none", "confetti", "sparkles", "rings", "bubbles")
THEMES = ("saffron", "night", "coral", "mint", "sky", "clinic", "playroom")
MUSIC = ("calm", "upbeat", "tense")
LANGUAGES = {"ar": "Arabic (Iraqi)", "msa": "Arabic (standard)", "ku": "Kurdish (Sorani)", "en": "English"}

QUALITY = {
    # samples are (eevee, cycles)
    "draft": dict(width=540, height=960, fps=24, samples=(12, 6), raytracing=False, motion_blur=False),
    "final": dict(width=1080, height=1920, fps=30, samples=(32, 48), raytracing=True, motion_blur=True),
}


SYMBOL = re.compile(r"^(letter:[^\W\d_]|number:\d{1,2})$")  # 3D letters and numbers, such as letter:ب and number:7


class Problem(Exception):
    """An error with a message the person can act on."""


def load_config():
    with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    load_env()
    return cfg


def load_env():
    """Reads keys from .env on your computer. On GitHub they come from the repository secrets."""
    env = os.path.join(ROOT, ".env")
    if os.path.exists(env):
        for line in open(env, encoding="utf-8-sig"):
            m = re.match(r"\s*([A-Z_]+)\s*=\s*(.*?)\s*$", line)
            if m and m.group(2):
                os.environ.setdefault(m.group(1), m.group(2).strip("'\""))


def custom_models():
    found = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "assets", "models", "*"))):
        name, ext = os.path.splitext(os.path.basename(path))
        if ext.lower() in MODEL_EXT:
            found[name.lower().replace(" ", "_")] = path
    return found


def find_blender(cfg):
    """Returns the start of the command that runs a script inside Blender."""
    flags = ["-b", "--factory-startup", "--python-exit-code", "1", "-P"]
    wanted = cfg.get("blender_path", "").strip()
    if wanted:
        if not os.path.exists(wanted):
            raise Problem("blender_path in config.json points to a file that does not exist:\n  " + wanted)
        return [wanted] + flags
    on_path = shutil.which("blender")
    if on_path:
        return [on_path] + flags
    spots = []
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("LOCALAPPDATA", "")):
        spots += glob.glob(os.path.join(base, "Blender Foundation", "Blender*", "blender.exe"))
    spots += glob.glob(r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe")
    spots += glob.glob("/Applications/Blender*.app/Contents/MacOS/Blender") + glob.glob("/snap/bin/blender")

    def version(p):
        return [int(n) for n in re.findall(r"\d+", p)] or [0]
    if spots:
        return [max(spots, key=version)] + flags
    if importlib.util.find_spec("bpy"):
        return [sys.executable]  # Blender installed as a Python package
    raise Problem("Blender was not found. Install it from blender.org (4.2 or newer), or put the full path of "
                  "blender.exe into blender_path in config.json.")


def find_ffmpeg():
    """Prefers the copy that comes with imageio-ffmpeg because it has every filter we need."""
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        exe = shutil.which("ffmpeg")
        if exe:
            return exe
    raise Problem("ffmpeg was not found. Run: pip install -r requirements.txt")


def slug(text):
    s = re.sub(r"[^\w]+", "-", text.lower()).strip("-")[:40].strip("-")
    return s or "video"


def new_folder(title):
    base = os.path.join(ROOT, "projects", slug(title))
    path, n = base, 2
    while os.path.exists(path):
        path, n = "%s-%d" % (base, n), n + 1
    os.makedirs(os.path.join(path, "voice"))
    return path


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_board(folder):
    path = os.path.join(folder, "storyboard.json")
    if not os.path.exists(path):
        raise Problem("There is no storyboard.json in " + folder)
    try:
        with open(path, encoding="utf-8-sig") as f:
            board = json.load(f)
    except json.JSONDecodeError as e:
        raise Problem("storyboard.json has a typing mistake on line %d: %s" % (e.lineno, e.msg))
    return check(board)


def plain(text):
    """The same words without vowel marks, for the screen. Keeps the tanween that normal writing keeps: متراً، مساءً."""
    text = re.sub("\u064b\u0627", "\u0627\u064b", text)
    return re.sub("[\u064c-\u0652\u0670]|(?<![\u0627\u0621])\u064b", "", text)


SECONDS_PER_WORD = 0.72  # the documentary voice reads about 0.74 s a word; a little faster is fine (see edit.fit)
MOVES = ("left", "right", "in", "out")
MODES = ("auto", "fill", "frame")


def estimate(board, call=True):
    """About how many seconds the video lasts, with the call to follow that is added at the end (12 words)."""
    words = sum(len(str(s.get("narration", "")).split()) for s in board["scenes"]) + (12 if call else 0)
    scenes = len(board["scenes"]) + (1 if call else 0)
    return words * SECONDS_PER_WORD + scenes * 0.47 + 1.2


def check(board, limit=None):
    """Repairs small mistakes so that one wrong word never stops a render. With a limit in seconds, it also says
    whether the written episode is likely to be too long, and whether every scene has a picture or a map."""
    notes = []
    if limit:
        guess = estimate(board)
        if guess > limit:
            notes.append("about %.0f seconds with the call to follow, more than %d: shorten the narration" % (guess, limit))
        else:
            print("  length: about %.0f seconds with the call to follow" % guess)
    if not board.get("scenes"):
        raise Problem("The storyboard has no scenes.")
    board["theme"] = board.get("theme") if board.get("theme") in THEMES else "saffron"
    board["music"] = board.get("music") if board.get("music") in MUSIC else "calm"
    for i, s in enumerate(board["scenes"]):
        where = "scene %d: " % (i + 1)
        s["narration"] = " ".join(str(s.get("narration", "")).split())
        if not s["narration"]:
            raise Problem(where + "the narration is empty.")
        if not s.get("speech") or s["narration"] != plain(s["speech"]):
            s["speech"] = s["narration"]  # with vowel marks, for the voice
        s["narration"] = plain(s["narration"])  # without them, for the captions
        s["headline"] = plain(" ".join(str(s.get("headline") or "").split()))
        s["keywords"] = [plain(str(k)) for k in s.get("keywords") or []]
        for k in s["keywords"]:
            if k and k not in s["narration"]:
                notes.append(where + "keyword '%s' is not in the narration as written" % k)
        if s.get("end_card"):
            continue
        img, m = s.get("image"), s.get("map")
        if s.get("set"):
            from . import sets
            if (s["set"] or {}).get("name") not in sets.SETS:
                notes.append(where + "there is no 3D set called '%s' (there are: %s)" % ((s["set"] or {}).get("name"), ", ".join(sets.SETS)))
            if not (img or m or s.get("anim")):
                notes.append(where + "a 3D scene also needs an image, map or anim, used until its clip is rendered")
        if s.get("anim") and limit:
            notes.append(where + "icon animations ('anim') are no longer used: give the scene a photo, a map or a 3D set")
        if s.get("anim"):
            from . import anim
            if not anim.check(s["anim"], where, notes):
                s.pop("anim")
            continue
        if m:
            places = m.get("places") if isinstance(m, dict) else None
            ok = isinstance(places, list) and places and all(
                isinstance(p, dict) and p.get("name") and isinstance(p.get("lat"), (int, float))
                and isinstance(p.get("lon"), (int, float)) and -90 <= p["lat"] <= 90 and -180 <= p["lon"] <= 180 for p in places)
            if not ok:
                notes.append(where + "the map needs places, each with name, lat and lon")
                s.pop("map")
        elif img:
            if isinstance(img, str):
                img = s["image"] = {"file": img} if img.lower().startswith("file:") else {"search": img}
            if not isinstance(img, dict) or not (img.get("file") or img.get("search")):
                notes.append(where + "image needs a 'file' (File:....jpg on Wikimedia Commons) or a 'search'")
            else:
                f = img.get("focus")
                if f is not None and not (isinstance(f, list) and len(f) == 2 and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in f)):
                    notes.append(where + "focus must be two numbers from 0 to 1, like [0.5, 0.4]")
                    img.pop("focus")
                if img.get("mode", "auto") not in MODES:
                    notes.append(where + "mode '%s' does not exist (fill, frame)" % img["mode"])
                    img.pop("mode")
                if img.get("move") and img["move"] not in MOVES:
                    notes.append(where + "move '%s' does not exist (left, right, in, out)" % img["move"])
                    img.pop("move")
        else:
            notes.append(where + "no image, map or anim: give it a photo from Wikimedia Commons, a map or an animation")
    for n in notes:
        print("  note:", n)
    return board
