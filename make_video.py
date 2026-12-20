"""Idea to finished vertical video.

    python make_video.py                  guided: topic, ideas, script, video
    python make_video.py check            is everything installed?
    python make_video.py render           choose a project and build it again after editing it
        --final     full quality (1080x1920, 30 fps). Without it you get a fast draft
        --stills    only a few pictures per scene, to check the look quickly
"""
import argparse
import os
import subprocess
import sys

from reel import edit
from reel import project as P


def ask(question, default=""):
    answer = input("%s%s: " % (question, " [%s]" % default if default else "")).strip()
    return answer or default


def show_board(folder, board):
    """Prints the script, and saves it as text because some terminals show Arabic backwards."""
    lines = [board["title"], ""]
    for i, s in enumerate(board["scenes"], 1):
        lines += ["%d. %s" % (i, s["narration"]),
                  "   [%s: %s, camera %s, effect %s]" % (s["template"], ", ".join(s["objects"]), s["camera"], s["effect"]), ""]
    if board.get("claims_to_check"):
        lines += ["Check these facts before you post:"] + ["- " + c for c in board["claims_to_check"]]
    text = "\n".join(lines)
    with open(os.path.join(folder, "script.txt"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    print("\n" + text + "\n")


def guided(cfg):
    from reel.gemini import Gemini
    api = Gemini(cfg)
    topic = ask("What is the video about? (a topic, a product or a niche)")
    if not topic:
        return
    print("Languages: " + ", ".join("%s = %s" % kv for kv in P.LANGUAGES.items()))
    lang = ask("Language", "ar")
    if lang not in P.LANGUAGES:
        raise P.Problem("Unknown language: " + lang)
    while True:
        print("\nThinking of ideas...")
        ideas = api.ideas(topic, lang)
        listing = "\n".join("%d. %s\n   %s\n   %s\n" % (i, x["title"], x["hook"], x["summary"]) for i, x in enumerate(ideas, 1))
        with open(os.path.join(P.ROOT, "ideas.txt"), "w", encoding="utf-8") as f:
            f.write(listing)
        print("\n" + listing + "(also saved in ideas.txt)")
        choice = ask("Number of the idea, Enter for new ideas, or type your own idea")
        if choice.isdigit() and 1 <= int(choice) <= len(ideas):
            x = ideas[int(choice) - 1]
            idea = "%s. Hook: %s. %s" % (x["title"], x["hook"], x["summary"])
        elif choice and not choice.isdigit():
            idea = choice
        else:
            continue
        break
    print("\nWriting the script...")
    board = P.check(api.storyboard(idea, lang))
    folder = P.new_folder(board["title"])
    P.save_json(os.path.join(folder, "storyboard.json"), board)
    show_board(folder, board)
    print("Saved in " + os.path.relpath(folder, P.ROOT))
    print("Read it now. To change something, edit storyboard.json in that folder and save it.")
    print("To use your own voice, put scene_01.mp3, scene_02.mp3 ... in its voice folder.")
    if ask("Press Enter to make the draft video, or type q to stop").lower() == "q":
        return
    finish(folder, "draft", cfg)
    if ask("\nHappy with it? Type final for full quality, or press Enter to stop").lower() == "final":
        finish(folder, "final", cfg)


def choose_project():
    root = os.path.join(P.ROOT, "projects")
    found = [d for d in (os.listdir(root) if os.path.isdir(root) else []) if os.path.exists(os.path.join(root, d, "storyboard.json"))]
    if not found:
        raise P.Problem("There are no projects yet. Run: python make_video.py")
    found.sort(key=lambda d: -os.path.getmtime(os.path.join(root, d, "storyboard.json")))
    for i, d in enumerate(found, 1):
        print("%d. %s" % (i, d))
    n = ask("Number of the project", "1")
    if not n.isdigit() or not 1 <= int(n) <= len(found):
        raise P.Problem("There is no project number " + n)
    return os.path.join(root, found[int(n) - 1])


def finish(folder, quality, cfg):
    out = edit.make(folder, quality, cfg)
    print("\nDone: " + out)
    print("Text and hashtags for the post: " + os.path.join(folder, "post.txt"))


def check(cfg):
    ok = True
    for name, test in (("Blender", lambda: P.find_blender(cfg)[0]), ("ffmpeg", P.find_ffmpeg)):
        try:
            print("OK       %s: %s" % (name, test()))
        except P.Problem as e:
            ok = False
            print("MISSING  %s: %s" % (name, e))
    try:
        cmd = P.find_blender(cfg)
        if len(cmd) > 1:
            v = subprocess.run([cmd[0], "--version"], capture_output=True, text=True).stdout.split("\n")[0]
            nums = tuple(int(n) for n in v.split()[1].split(".")[:2])
            print("%s %s" % ("OK      " if nums >= (4, 2) else "TOO OLD ", v + ("" if nums >= (4, 2) else ", version 4.2 or newer is needed")))
            ok = ok and nums >= (4, 2)
    except (P.Problem, IndexError, ValueError):
        pass
    key = os.environ.get("GEMINI_API_KEY", "")
    good = bool(key) and not key.startswith("paste")
    print("OK       Gemini key found" if good else "MISSING  Gemini key: copy .env.example to .env and paste your key")
    print("OK       Your own 3D models: " + (", ".join(P.custom_models()) or "none yet"))
    print("\nEverything is ready." if ok and good else "\nFix the lines marked MISSING or TOO OLD, then run this again.")


def main():
    for s in (sys.stdout, sys.stdin):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", default="guided", choices=("guided", "check", "render"))
    ap.add_argument("folder", nargs="?")
    ap.add_argument("--final", action="store_true")
    ap.add_argument("--stills", action="store_true")
    a = ap.parse_args()
    cfg = P.load_config()
    quality = "final" if a.final else "draft"
    try:
        if a.command == "guided":
            return guided(cfg)
        if a.command == "check":
            return check(cfg)
        folder = a.folder or choose_project()
        if a.stills:
            print("\nPictures:\n  " + "\n  ".join(edit.make(folder, quality, cfg, only=[.15, .5, .9])))
        else:
            finish(folder, quality, cfg)
    except P.Problem as e:
        sys.exit("\nProblem: %s" % e)
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nStopped. Run the same command again to continue where it left off.")


if __name__ == "__main__":
    main()
