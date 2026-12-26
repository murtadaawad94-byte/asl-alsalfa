"""Decides what the channel needs right now and starts it on GitHub.

    python daily.py check        post today's video if its time has come, and keep finished episodes waiting
    python daily.py recent 12    exit code 1 if a video was posted in the last 12 hours
    python daily.py next         the tag of the next episode to post (empty if none is waiting)
    python daily.py waiting      how many finished episodes are waiting
    python daily.py made         the numbers of the episodes already made (old makes to be made again left out)

GitHub's own timer often starts late or not at all, so the "0. Daily check" workflow runs this every hour,
whenever kick.txt changes, and after every make or post. Running it twice does no harm: it never starts a
second post or a second make while one is running, and it never posts twice for the same day.
"""
import glob
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

BAGHDAD = timezone(timedelta(hours=3))
POST_AT = os.environ.get("POST_AT", "19:00")
KEEP = int(os.environ.get("KEEP", "2"))  # finished episodes to keep waiting, so a bad day never leaves the channel empty
BACK_OFF = timedelta(hours=3)  # after a failed make or post, wait this long before trying again by itself


def channel():
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "channels", "asl", "channel.json"), encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def first_episode():
    """Episodes before this number belong to the old style: they stay saved, but are never made or posted by themselves."""
    return int(channel().get("first_episode", 1))


def stale(tag):
    """True for an old make of an episode listed in channel.json "remake" (made before run "after_run"):
    it is kept in Releases, but neither posted nor counted as made, so the episode is made again."""
    redo = channel().get("remake") or {}
    return number(tag) in set(redo.get("numbers", [])) and run_id(tag) <= int(redo.get("after_run", 0))


def gh(*args):
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def when(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")) if text else None


def releases():
    rows = json.loads(gh("release", "list", "--limit", "200", "--json", "tagName,isDraft,publishedAt"))
    return [r for r in rows if r["tagName"].startswith("asl-")]


def number(tag):
    parts = tag.split("-")
    return int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None


def run_id(tag):
    parts = tag.split("-")
    return int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0


def queue(rows):
    """The finished episodes waiting to be posted, in order: one per episode number, the newest make of it
    (an episode made again replaces the older copy), and never a number that was already posted."""
    posted = {number(r["tagName"]) for r in rows if not r["isDraft"]}
    best = {}
    for r in rows:
        n = number(r["tagName"])
        if r["isDraft"] and n is not None and n not in posted and n >= first_episode() and not stale(r["tagName"]):
            if n not in best or run_id(r["tagName"]) > run_id(best[n]):
                best[n] = r["tagName"]
    return [best[n] for n in sorted(best)]


def fallback(rows):
    """Old makes of episodes that are to be made again, newest first per number. Posted only when no new make is
    waiting at posting time, so a day is never left empty (for example while Gemini's voice is down)."""
    posted = {number(r["tagName"]) for r in rows if not r["isDraft"]}
    best = {}
    for r in rows:
        n = number(r["tagName"])
        if r["isDraft"] and n is not None and n not in posted and n >= first_episode() and stale(r["tagName"]):
            if n not in best or run_id(r["tagName"]) > run_id(best[n]):
                best[n] = r["tagName"]
    return [best[n] for n in sorted(best)]


def last_posted(rows):
    times = [when(r["publishedAt"]) for r in rows if not r["isDraft"] and r.get("publishedAt")]
    return max(times, default=None)


def runs(workflow):
    return json.loads(gh("run", "list", "--workflow", workflow, "--limit", "10",
                         "--json", "status,conclusion,createdAt,event,headSha"))


def busy(rows):
    return any(r["status"] != "completed" for r in rows)


def failed_lately(rows, now):
    """True if the last make or post failed less than BACK_OFF ago, on the code this check runs on.
    A failure on an older commit does not hold back: a fix (or a push of kick.txt) gets one try at once."""
    done = [r for r in rows if r["status"] == "completed" and r["conclusion"] in ("success", "failure")]
    if not done or done[0]["conclusion"] != "failure" or now - when(done[0]["createdAt"]) >= BACK_OFF:
        return False
    sha = os.environ.get("GITHUB_SHA")
    if sha and done[0].get("headSha") and done[0]["headSha"] != sha:
        print("The last failed run was on an older commit (%s): trying again with this one." % done[0]["headSha"][:7])
        return False
    return True


def made_numbers(rows):
    """Episode numbers that are made (waiting or posted), leaving out the old makes that are to be made again."""
    return {number(r["tagName"]) for r in rows
            if number(r["tagName"]) is not None and (not stale(r["tagName"]) or not r["isDraft"])}  # posted = made


def unwritten(rows):
    made = made_numbers(rows)
    known = {int(re.match(r"(\d+)", os.path.basename(p)).group(1)) for p in glob.glob("channels/asl/episodes/*.json")}
    known = {n for n in known if n >= first_episode()}
    return len(known - made)


def start(workflow, *fields):
    args = ["workflow", "run", workflow]
    for f in fields:
        args += ["-f", f]
    gh(*args)
    print("  -> started %s %s" % (workflow, " ".join(fields)))
    time.sleep(10)  # let GitHub list the new run before anything checks again


def check():
    pause = os.path.join(os.path.dirname(os.path.abspath(__file__)), "PAUSED")
    if os.path.exists(pause):  # the owner paused the channel: nothing is posted or made until this file is removed
        print("Paused. Nothing is posted or made. To start again, delete the file PAUSED.")
        with open(pause, encoding="utf-8") as f:
            print(f.read().strip())
        return
    now = datetime.now(BAGHDAD)
    h, m = map(int, POST_AT.split(":"))
    slot = now.replace(hour=h, minute=m, second=0, microsecond=0) - timedelta(hours=1)
    rows = releases()
    waiting = queue(rows)
    posted = last_posted(rows)
    post_runs, make_runs = runs("post-video.yml"), runs("make-video.yml")
    posting, making = busy(post_runs), busy(make_runs)
    left = unwritten(rows)
    print("Baghdad time %s. Waiting: %s. Last posted: %s. Written but not made: %d."
          % (now.strftime("%Y-%m-%d %H:%M"), ", ".join(waiting) or "none",
             posted.astimezone(BAGHDAD).strftime("%Y-%m-%d %H:%M") if posted else "never", left))

    due = now >= slot and not (posted and posted >= slot)
    if due and posting:
        print("Today's post is already running.")
    elif due and not waiting and fallback(rows) and not failed_lately(post_runs, now):
        print("No new make is ready, so the older make %s is posted: a day is never left empty." % fallback(rows)[0])
        start("post-video.yml", "wait=true")
        posting = True
    elif due and waiting and failed_lately(post_runs, now):
        print("The last post failed less than %d hours ago. Not trying again yet." % (BACK_OFF.seconds // 3600))
    elif due and waiting:
        print("Today's video is due: posting %s." % waiting[0])
        start("post-video.yml", "wait=true")
        posting = True
    elif due:
        print("Today's video is due, but none is finished yet. It is posted as soon as one is made.")
    else:
        print("Nothing to post right now.")

    ready = len(waiting) - (1 if posting and waiting else 0)
    if ready >= KEEP:
        print("%d finished episodes are waiting. Enough." % ready)
    elif making:
        print("An episode is being made now.")
    elif left == 0:
        print("Every written episode is made. Claude writes the next ones.")
    elif failed_lately(make_runs, now):
        print("The last make failed less than %d hours ago. Not trying again yet." % (BACK_OFF.seconds // 3600))
    else:
        print("Only %d finished episodes are waiting: making the next one." % ready)
        start("make-video.yml")


def recent(hours):
    posted = last_posted(releases())
    if posted and datetime.now(timezone.utc) - posted < timedelta(hours=hours):
        print("A video was posted at %s in Baghdad, less than %g hours ago."
              % (posted.astimezone(BAGHDAD).strftime("%Y-%m-%d %H:%M"), hours))
        return 1
    return 0


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "check"
    if command == "check":
        check()
    elif command == "recent":
        sys.exit(recent(float(sys.argv[2]) if len(sys.argv) > 2 else 12))
    elif command == "next":
        rows = releases()
        print((queue(rows) or fallback(rows) or [""])[0])
    elif command == "waiting":
        print(len(queue(releases())))
    elif command == "made":
        print(" ".join(str(n) for n in sorted(made_numbers(releases()))))
    else:
        sys.exit(__doc__)
