"""Puts everything together: voice, Blender render, effects, captions, sound."""
import hashlib
import json
import os
import platform
import shutil
import subprocess
import time

from . import audio, captions, gemini, voice
from . import project as P

CUT = 0.34  # length of a transition in seconds
MOVES = ("smoothup", "smoothleft", "circleopen", "smoothright", "slideup", "circleclose")
COLORS = {"saffron": ("#E2442F", "#1C2A33"), "night": ("#FF6B4A", "#0B171B"), "coral": ("#21406B", "#1B2440"),
          "mint": ("#2B4C7E", "#1E2D2F"), "sky": ("#E83F60", "#1B2A41"),
          "clinic": ("#1F6F8B", "#17323D"), "playroom": ("#3E7BD6", "#2A2550")}  # headline box, caption outline


def read_aloud(api, text, lang, style, path, cfg, names=()):
    """Standard Arabic is read, checked, and read again until it is right. A wrong reading is never used."""
    if lang != "msa":
        return api.speak(text, lang, style, path)
    takes, best = cfg.get("voice_takes", 4), None
    for n in range(1, takes + 1):
        take = "%s.take%d.wav" % (path[:-4], n)
        api.speak(text, lang, style, take)
        r = api.listen(take, text, names)
        bad = r["different"] + (["dialect or accent"] if r["dialect"] else [])
        print("    reading %d: %s" % (n, "; ".join(bad) or ("words correct" + (", doubtful: " + "، ".join(r["doubtful"]) if r["doubtful"] else ", nothing to correct"))))
        if not bad and (best is None or len(r["doubtful"]) < best[0]):
            best = (len(r["doubtful"]), take)
        if best and best[0] == 0:
            break
    if not best:
        raise P.Problem("The voice did not read this line correctly in %d tries, so the video was not made: %s" % (takes, P.plain(text)))
    shutil.copy(best[1], path)


def get_voices(folder, board, cfg):
    """Returns the voice of every scene and whether a computer made any of it."""
    own_dir, made = os.path.join(folder, "voice"), os.path.join(folder, "build", "voice")
    os.makedirs(made, exist_ok=True)
    files = {os.path.splitext(f)[0]: os.path.join(own_dir, f) for f in (os.listdir(own_dir) if os.path.isdir(own_dir) else [])}
    if "all" in files:  # one recording for the whole video
        return voice.split_recording(files["all"], len(board["scenes"])), False
    out, api, generated = [], None, False
    iraqi = board.get("language") == "ar" and voice.azure_ready()
    who = (cfg.get("azure_voice", "ar-IQ-BasselNeural"), cfg.get("azure_rate", "+6%")) if iraqi else (cfg["voice"],)
    for i, s in enumerate(board["scenes"], 1):
        name = "scene_%02d" % i
        if name in files:
            out.append(audio.clean_voice(files[name]))
            continue
        generated = True
        style = board.get("voice_style") or "warm, confident and lively, like talking to a friend"
        text = s.get("speech") or s["narration"]
        mark = hashlib.sha1("|".join((text, style) + who).encode()).hexdigest()[:10]
        path = os.path.join(made, "%s_%s.wav" % (name, mark))
        if not os.path.exists(path):
            print("  voice for scene %d of %d (%s)" % (i, len(board["scenes"]), who[0]))
            if iraqi:
                voice.azure(text, path, *who)
            else:
                api = api or gemini.Gemini(cfg)
                read_aloud(api, text, board.get("language", "en"), style, path, cfg, board.get("names") or ())
        out.append(audio.clean_voice(path))
    return out, generated


def run_blender(cfg, job, build):
    path = os.path.join(build, "job.json")
    P.save_json(path, job)
    cmd = P.find_blender(cfg) + [os.path.join(P.ROOT, "blender", "render.py"), "--", path]
    started, tail, first = time.time(), [], None
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    for line in p.stdout:
        if line.startswith("REEL "):
            done, total = map(int, line.split()[1:])
            first = first or (time.time(), done)
            if done > first[1]:
                left = (time.time() - first[0]) / (done - first[1]) * (total - done)
                print("\r  frame %d of %d, about %d min %02d s left   " % (done, total, left // 60, left % 60), end="", flush=True)
        else:
            tail = (tail + [line.rstrip()])[-25:]
    p.wait()
    print("\r  rendered in %d min %02d s%s" % (*divmod(int(time.time() - started), 60), " " * 30))
    if p.returncode:
        raise P.Problem("Blender stopped with an error:\n  " + "\n  ".join(tail))


def choose_engine(cfg):
    e = cfg.get("engine", "auto").lower()
    if e in ("eevee", "cycles"):
        return e
    # Eevee needs a screen on Linux, Cycles does not
    headless = platform.system() == "Linux" and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    return "cycles" if headless else "eevee"


def length(voices):
    """Seconds of video for these voices, the same way make() lays them out."""
    return sum(max(0.22 + len(v) / audio.SR + (1.0 if i == len(voices) - 1 else 0.22), 2.0) for i, v in enumerate(voices))


def fit(voices, limit, most=1.15):
    """Facebook takes Reels of 90 seconds at most. A video that would be longer is read a little faster
    (never more than 15%); if even that is not enough, nothing is rendered and the script must be shortened."""
    total = length(voices)
    if not limit or total <= limit:
        if limit:
            print("  %.0f seconds, the limit is %.0f" % (total, limit))
        return voices
    speech = sum(len(v) for v in voices) / audio.SR
    factor = speech / max(speech - (total - limit) - 0.3, 1)
    if factor > most:
        raise P.Problem("The video would be %.0f seconds long, more than %.0f, even read %d%% faster. Shorten the script."
                        % (total, limit, round((most - 1) * 100)))
    voices = [audio.faster(v, factor) for v in voices]
    print("  %.0f seconds is more than %.0f: the voice is read %.0f%% faster, now %.0f seconds"
          % (total, limit, (factor - 1) * 100, length(voices)))
    return voices


def make(folder, quality="draft", cfg=None, only=None):
    """Builds the video. `only` renders a few still pictures instead."""
    cfg = cfg or P.load_config()
    folder = os.path.abspath(folder)
    board = P.load_board(folder)
    q, engine, build = P.QUALITY[quality], choose_engine(cfg), os.path.join(folder, "build")
    os.makedirs(build, exist_ok=True)
    fps, scenes = q["fps"], board["scenes"]

    print("1/3  Voice")
    voices, generated = get_voices(folder, board, cfg)
    voices = fit(voices, float(cfg.get("max_seconds") or 0))
    board["voice_generated"] = generated
    P.save_json(os.path.join(build, "result.json"), {"voice_generated": generated})

    # every scene lasts as long as its voice, plus a short breath
    cut, clips, plan, at = round(CUT * fps), [], [], 0
    for i, (s, v) in enumerate(zip(scenes, voices)):
        last = i == len(scenes) - 1
        slot = max(round((0.22 + len(v) / audio.SR + (1.0 if last else 0.22)) * fps), round(2.0 * fps))
        frames = slot if last else slot + cut
        plan.append((s, at / fps + 0.22, v, at / fps, (at + slot) / fps))
        if s["template"] in ("chart", "count"):
            s["beats"] = [round(b + 0.2, 2) for b in captions.beats(s, v, board.get("language", "en")) or []]
        files = {n: os.path.getmtime(p) for n, p in P.custom_models().items() if n in s["objects"]}
        mark = hashlib.sha1(json.dumps([s["template"], s["objects"], s.get("values"), s.get("value_labels"), s["winner"],
                                        s["camera"], s["effect"], board["theme"], i % 2, frames, engine, q, files] + [s.get("count"), s.get("beats")],
                                       sort_keys=True).encode()).hexdigest()[:10]
        d = os.path.join(build, "frames", "%02d_%s" % (i + 1, mark))
        clips.append(dict(index=i, scene=s, frames=frames, dir=d, blend=os.path.join(build, "scene_%02d.blend" % (i + 1))))
        at += slot
    seconds = at / fps
    font = os.path.join(P.ROOT, "assets", "fonts", "Vazirmatn-ExtraBold.ttf")

    print("2/3  Blender (%s, %s, %.0f seconds of video)" % (engine, quality, seconds))
    keep = {os.path.basename(c["dir"]) for c in clips}
    root = os.path.join(build, "frames")
    for old in os.listdir(root) if os.path.isdir(root) else []:
        if old not in keep and not only:
            shutil.rmtree(os.path.join(root, old), ignore_errors=True)
    todo = []
    for c in clips:
        os.makedirs(c["dir"], exist_ok=True)
        have = [f for f in os.listdir(c["dir"]) if f[0].isdigit()]
        for f in have:  # a file cut off by a crash is empty
            if os.path.getsize(os.path.join(c["dir"], f)) == 0:
                os.remove(os.path.join(c["dir"], f))
                have = []
        if only or len(have) < c["frames"]:
            todo.append(c)
    if todo:
        run_blender(cfg, dict(clips=todo, theme=board["theme"], fps=fps, width=q["width"], height=q["height"],
                              engine=engine, samples=q["samples"][engine == "cycles"], raytracing=q["raytracing"],
                              motion_blur=q["motion_blur"], models=P.custom_models(), font=font,
                              save_blend=cfg.get("save_blend_files", True), only_frames=only), build)
    else:
        print("  nothing changed, using the frames from last time")
    if only:
        return [os.path.join(c["dir"], "still_%03d.jpg" % round(f * 100)) for c in clips for f in only]

    print("3/3  Effects, captions and sound")
    cues = []
    for (s, say, v, a, b) in plan:
        if a:
            cues.append((a - 0.12, "whoosh"))
        cues.append((a + (0.3 if a else 0.12), "pop"))
        if s["template"] == "reveal":
            cues.append((a + min(0.9, (b - a) * 0.28), "shimmer"))
        elif s["template"] == "versus" and s["winner"] >= 0:
            cues.append((a + (b - a + CUT) * 0.5, "pop"))
    audio.mix([(p[1], p[2]) for p in plan], cues, seconds, board["music"], cfg.get("music_volume", 1.0),
              os.path.join(build, "sound.wav"))
    captions.write_ass(os.path.join(build, "captions.ass"), plan, *COLORS[board["theme"]], board.get("brand", ""))
    os.makedirs(os.path.join(build, "fonts"), exist_ok=True)
    shutil.copy(font, os.path.join(build, "fonts"))

    cmd = [P.find_ffmpeg(), "-y", "-v", "error"]
    for c in clips:
        cmd += ["-framerate", str(fps), "-start_number", "1", "-i", os.path.relpath(c["dir"], build).replace("\\", "/") + "/%04d.jpg"]
    cmd += ["-i", "sound.wav"]
    g = ["[%d:v]format=gbrp,settb=1/%d,setpts=N[v%d]" % (i, fps, i) for i in range(len(clips))]
    name = "v0"
    for i in range(1, len(clips)):
        g.append("[%s][v%d]xfade=transition=%s:duration=%.4f:offset=%.4f[x%d]"
                 % (name, i, MOVES[(i - 1) % len(MOVES)], cut / fps, plan[i][3], i))
        name = "x%d" % i
    size = "scale=1080:1920:flags=lanczos," if q["width"] != 1080 else ""
    g.append("[%s]%ssplit[a][b]" % (name, size))
    # glow: the bright parts are blurred and added back
    hot = "'clip((val-205)*3,0,255)'"
    g.append("[b]scale=270:480,lutrgb=r=%s:g=%s:b=%s,gblur=sigma=9,scale=1080:1920:flags=bilinear,format=gbrp[glow]" % (hot, hot, hot))
    g.append("[a][glow]blend=all_mode=screen:all_opacity=0.32,lutrgb=r='clip(val*1.06,0,255)':g='clip(val*1.06,0,255)':b='clip(val*1.06,0,255)',noise=alls=2:allf=t,"
             "ass=captions.ass:fontsdir=fonts,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[out]")
    out = os.path.join(folder, "video_%s.mp4" % quality)
    cmd += ["-filter_complex", ";".join(g), "-map", "[out]", "-map", "%d:a" % len(clips),
            "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000", "-c:v", "libx264", "-crf", "20", "-maxrate", "12M", "-bufsize", "24M", "-preset", "medium",
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", "%.3f" % seconds, os.path.abspath(out)]
    r = subprocess.run(cmd, cwd=build, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise P.Problem("ffmpeg stopped with an error:\n  " + r.stderr[-1200:])
    with open(os.path.join(folder, "post.txt"), "w", encoding="utf-8") as f:
        tags = " ".join("#" + t.lstrip("#").replace(" ", "_") for t in board.get("hashtags", []))
        f.write(board.get("post_text", board.get("title", "")) + "\n\n" + tags + "\n")
    return out
