"""The automatic channel. GitHub runs this every day.

    python auto.py make                 make the next episode, in output/
    python auto.py make --number 3      make one episode again
    python auto.py make --silent        test the pictures without any voice key (no voice, so no real timing)
    python auto.py post                 post the video in output/ to Facebook, Instagram and YouTube
    python auto.py check                look at the keys without posting anything
    python auto.py youtube-login        once, on your computer: sign in to YouTube and get YT_REFRESH_TOKEN
    python auto.py youtube-connect      the same from a phone; GitHub runs it in "4. Connect YouTube"
    python auto.py wait 19:00           wait until this time in Baghdad
"""
import argparse
import datetime as dt
import glob
import json
import os
import shutil
import sys
import time

from reel import post, youtube
from reel import project as P

# reel.edit (making a video) needs Pillow and more, which posting, waiting and the key checks do not install:
# it is imported only in make(), so those small jobs never break when the video code grows.

CH = os.path.join(P.ROOT, "channels", "asl")
EPISODES, HISTORY = os.path.join(CH, "episodes"), os.path.join(CH, "done.json")
OUT = os.path.join(P.ROOT, "output")
BAGHDAD = dt.timezone(dt.timedelta(hours=3))


def read(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def episodes():
    found = [read(p) for p in sorted(glob.glob(os.path.join(EPISODES, "*.json")))]
    return {e["number"]: e for e in found}


def next_tease(number, ch, known):
    if number + 1 in known:
        return known[number + 1]["tease"]
    done = {e.get("topic") for e in known.values()}
    return next((t["tease"] for t in ch["topics"] if t["topic"] not in done), "قِصَّةٌ لَمْ تَسْمَعْهَا مِنْ قَبْل")


def make(number, quality, silent, fmt="portrait", look=None):
    from reel import edit
    P.load_env()
    ch, cfg, known = read(os.path.join(CH, "channel.json")), P.load_config(), episodes()
    cfg.update({k: ch[k] for k in ("audience", "seconds", "max_seconds", "voice", "voice_speed", "pause_max") if k in ch})
    cfg["format"] = fmt
    if fmt == "landscape":
        cfg["max_seconds"] = 0  # a YouTube video has no 90-second limit
    done = read(HISTORY) if os.path.exists(HISTORY) else []
    # MADE: episode numbers already in the queue or posted, so nothing is made twice
    # channel.json "remake": episodes made again (a new voice, say); their old makes do not count as made
    redo = {int(n) for n in (ch.get("remake") or {}).get("numbers", [])}
    made = (set(done) - redo) | {int(n) for n in os.environ.get("MADE", "").split() if n.isdigit()}
    again = number is not None and number in made
    first = int(ch.get("first_episode", 1))  # older episodes are kept, but only made when asked for by number
    number = number or min((n for n in sorted(known) if n not in made and n >= first), default=None)
    if number is None:
        raise P.Problem("Every written episode is made already. Claude writes the next ones: ask it.")
    board = known.get(number)
    if not board:
        raise P.Problem("Episode %d is not written yet. Claude writes the episodes: ask it for the next ones." % number)
    # the last scene asks people to follow, and promises the next story
    tease = next_tease(number, ch, episodes())
    call = ch["calls"][(number - 1) % len(ch["calls"])].format(next=tease)
    board["scenes"].append(dict(narration=call, headline="", keywords=[], end_card=True))
    board["next_tease"] = P.plain(tease)
    board["brand"] = ch["brand"]
    if look:
        board["look"] = look
    board["post_text"] += "\n\n➕ تابع «%s»: قصة جديدة كل يوم، الساعة 7 مساءً." % ch["name"]
    board = P.check(board)
    folder = os.path.join(P.ROOT, "projects", "%03d" % number)
    os.makedirs(os.path.join(folder, "voice"), exist_ok=True)
    for f in glob.glob(os.path.join(CH, "my-voice", "%03d.*" % number)):
        shutil.copy(f, os.path.join(folder, "voice", "all" + os.path.splitext(f)[1]))
    if silent:
        import numpy as np
        edit.get_voices = lambda folder, board, cfg: (
            [np.full(int(edit.audio.SR * (.5 + len(s["narration"]) * .068)), 1e-5, np.float32) for s in board["scenes"]], False)
    from reel import sets
    for i, path in sets.fetch(number, board, os.path.join(folder, "clips")).items():
        board["scenes"][i]["clip"] = path  # a 3D scene rendered beforehand
    P.save_json(os.path.join(folder, "storyboard.json"), board)
    print("Episode %d: %s" % (number, board["title"]))
    video = edit.make(folder, quality, cfg)
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    shutil.copy(video, os.path.join(OUT, "video.mp4"))
    shutil.copy(os.path.join(folder, "post.txt"), OUT)
    if os.path.exists(os.path.join(folder, "thumbnail.jpg")):
        shutil.copy(os.path.join(folder, "thumbnail.jpg"), OUT)
    info = read(os.path.join(folder, "build", "result.json"))
    info.update(number=number, title=board["title"])
    P.save_json(os.path.join(OUT, "info.json"), info)
    text = [board["title"], ""] + ["%d. %s" % (i, s["narration"]) for i, s in enumerate(board["scenes"], 1)]
    text += ["", "المصادر:"] + board.get("sources", [])
    with open(os.path.join(OUT, "script.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(text) + "\n")
    if not again and not silent:
        P.save_json(HISTORY, sorted(set(done) | {number}))
    print("Done: output/video.mp4")


def wait(clock):
    h, m = map(int, clock.split(":"))
    now = dt.datetime.now(BAGHDAD)
    left = (now.replace(hour=h, minute=m, second=0, microsecond=0) - now).total_seconds()
    if 0 < left <= 3600:
        print("Waiting %d minutes until %s in Baghdad" % (left // 60 + 1, clock), flush=True)
        time.sleep(left)


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    m = sub.add_parser("make")
    m.add_argument("--number", type=int)
    m.add_argument("--final", action="store_true")
    m.add_argument("--silent", action="store_true")
    m.add_argument("--format", choices=("portrait", "landscape"), default="portrait",
                   help="portrait: a Reel for Facebook and Instagram; landscape: a YouTube video")
    m.add_argument("--look", choices=("gold", "ember", "teal"))
    p = sub.add_parser("post")
    p.add_argument("--to", choices=("all", "both", "facebook", "instagram", "youtube"), default="all")
    sub.add_parser("wait").add_argument("clock")
    sub.add_parser("check").add_argument("--only", choices=("meta", "youtube"))
    sub.add_parser("youtube-login")
    c = sub.add_parser("youtube-connect")
    c.add_argument("step", choices=("start", "finish"))
    c.add_argument("--state", required=True)
    c.add_argument("--out")
    a = ap.parse_args()
    try:
        if a.command == "make":
            make(a.number, "final" if a.final else "draft", a.silent, a.format, a.look)
        elif a.command == "wait":
            wait(a.clock)
        elif a.command == "check":
            P.load_env()
            if a.only != "youtube":
                post.check()
            if a.only != "meta":
                youtube.check()
        elif a.command == "youtube-login":
            youtube.login()
        elif a.command == "youtube-connect":
            if a.step == "start":
                youtube.connect_start(a.state)
            else:
                youtube.connect_finish(a.state, a.out or youtube.STORE_FILE)
        else:
            files = [os.path.join(OUT, f) for f in ("video.mp4", "post.txt", "info.json")]
            for f in files:
                if not os.path.exists(f):
                    raise P.Problem("File not found: " + f)
            places = {"all": ("facebook", "instagram", "youtube"), "both": ("facebook", "instagram")}.get(a.to, (a.to,))
            info = read(files[2])
            with open(files[1], encoding="utf-8") as f:
                post.everywhere(files[0], f.read().strip(), places, info.get("voice_generated", True), info.get("title", ""))
    except P.Problem as e:
        sys.exit("\nProblem: %s" % e)


if __name__ == "__main__":
    main()
