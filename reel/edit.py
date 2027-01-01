"""Puts everything together: the checked voice, real photos and maps, captions, music and the film."""
import hashlib
import os
import shutil

from . import audio, captions, film, gemini, pictures, thumb, voice
from . import project as P

WHEN = "قصة حقيقية جديدة كل يوم، الساعة 7 مساءً"
WHEN_WIDE = "قصص حقيقية من تاريخنا، كل أسبوع"


def slot(v, last=False):
    """Seconds on screen for a scene with this voice: a breath before, the voice, a breath after."""
    return max(0.22 + len(v) / audio.SR + (1.4 if last else 0.25), 2.0)


def read_aloud(api, text, lang, style, path, cfg, names=()):
    """Standard Arabic is read, checked, and read again until it is right. A wrong reading is never used."""
    if lang != "msa":
        return api.speak(text, lang, style, path)
    takes, best = cfg.get("voice_takes", 4), None
    for n in range(1, takes + 1):
        take = "%s.take%d.wav" % (path[:-4], n)
        api.speak(text, lang, style, take)
        r = api.listen(take, text, names)
        where = r.get("dialect_words") or []
        bad = r["different"] + (["dialect or accent" + (" in: " + "، ".join(where) if where else "")] if r["dialect"] else [])
        print("    reading %d: %s" % (n, "; ".join(bad) or ("words correct" + (", doubtful: " + "، ".join(r["doubtful"]) if r["doubtful"] else ", nothing to correct"))))
        if r.get("name_accent"):
            print("      (only the foreign name %s sounded foreign: that is allowed)" % "، ".join(where))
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


def length(voices):
    """Seconds of video for these voices, the same way make() lays them out."""
    return sum(slot(v, i == len(voices) - 1) for i, v in enumerate(voices))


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


def make(folder, quality="final", cfg=None):
    """Builds the video in the documentary style and returns its path."""
    cfg = cfg or P.load_config()
    folder = os.path.abspath(folder)
    board = P.load_board(folder)
    build = os.path.join(folder, "build")
    os.makedirs(build, exist_ok=True)
    scenes = board["scenes"]
    end_card = bool(scenes[-1].get("end_card"))
    wide = cfg.get("format") == "landscape"  # a YouTube video; otherwise a Reel
    names = list(film.LOOKS)
    look = board.get("look") if board.get("look") in film.LOOKS else names[int(board.get("number", 0)) % len(names)]
    film.setup(1920, 1080, look) if wide else film.setup(1080, 1920, look)
    print("  %s, look: %s" % ("YouTube video 1920x1080" if wide else "Reel 1080x1920", look))
    n = 0
    for s in scenes:
        if s.get("chapter"):
            n += 1
            s["chapter_number"] = n

    print("1/4  Voice")
    voices, generated = get_voices(folder, board, cfg)
    # a quick pace keeps people watching: long pauses get short, and the voice can be read a little faster
    voices = [audio.tighten(v, float(cfg.get("pause_max") or 0)) for v in voices]
    speed = float(cfg.get("voice_speed") or 1)
    if speed > 1.001:
        voices = [audio.faster(v, speed) for v in voices]
        print("  the voice is read %.0f%% faster, for a quicker pace" % ((speed - 1) * 100))
    voices = fit(voices, float(cfg.get("max_seconds") or 0))
    board["voice_generated"] = generated

    plan, slots, at = [], [], 0.0
    for i, (s, v) in enumerate(zip(scenes, voices)):
        d = slot(v, i == len(scenes) - 1)
        plan.append((s, at + 0.22, v, at, at + d))
        slots.append((at, at + d))
        at += d
    seconds = at

    print("2/4  Pictures")
    found = []
    for i, s in enumerate(scenes):
        if s.get("clip") and os.path.exists(s["clip"]):
            print("  scene %d: 3D scene %s" % (i + 1, (s.get("set") or {}).get("name", "")))
            found.append({"clip": s["clip"]})
            continue
        if s.get("map") or s.get("anim") or s.get("end_card") or not s.get("image"):
            found.append(None)
            continue
        got = pictures.fetch(s["image"], os.path.join(build, "pictures"))
        if got:
            print("  scene %d: %s" % (i + 1, got["title"]))
        found.append(got)
    missing = [i + 1 for i, (s, g) in enumerate(zip(scenes, found)) if s.get("image") and not g]
    if len(missing) > len(scenes) // 3:
        raise P.Problem("Pictures could not be downloaded for scenes %s, so the video was not made. "
                        "Wikimedia Commons may be down; the next try usually works." % ", ".join(map(str, missing)))

    print("3/4  Sound and captions")
    cues = []
    for i, (s, say, v, a, b) in enumerate(plan):
        if i:
            cues.append((a - 0.3, "swish"))
        if s.get("anim"):
            from . import anim
            cues += [(a + t, "tap") for t in anim.times(s["anim"], b - a)]
        head = s.get("headline") or ""
        if film.NUMBER.search(head) and len(head.split()) <= 3 and not s.get("end_card"):
            cues.append((a + 0.22, "hit"))
    if end_card:
        cues.append((plan[-1][3] - 1.25, "riser"))
    audio.mix([(p[1], p[2]) for p in plan], cues, seconds, "documentary", cfg.get("music_volume", 1.0),
              os.path.join(build, "sound.wav"), seed=int(board.get("number", 5)))
    ass = os.path.join(build, "captions.ass")
    captions.write_ass(ass, plan, skip_last=end_card, size=(film.W, film.H), y=film.L["caption_y"], accent=film.GOLD)
    fonts = os.path.join(build, "fonts")
    os.makedirs(fonts, exist_ok=True)
    shutil.copy(os.path.join(P.ROOT, "assets", "fonts", "Vazirmatn-ExtraBold.ttf"), fonts)

    print("4/4  Film (%.0f seconds)" % seconds)
    parts = film.build(board, slots, found, board.get("next_tease", ""), WHEN_WIDE if wide else WHEN,
                       "الحلقة القادمة" if wide else "غداً", "اشترك" if wide else "تابعنا")
    out = os.path.join(folder, "video.mp4")
    film.render(parts, slots, seconds, os.path.join(build, "sound.wav"), ass, fonts, out, board.get("brand", ""))

    if wide:  # YouTube shows a thumbnail before anyone clicks: the first photo of the story, with a few big words
        first = next(((g, s) for g, s in zip(found, scenes) if g), None)
        if first:
            focus = ((first[1].get("image") or {}).get("focus") or [0.5, 0.45])
            thumb.make(first[0]["path"], board.get("thumbnail") or board.get("title", ""),
                       os.path.join(folder, "thumbnail.jpg"), focus, film.GOLD, board.get("brand") or "ما وراء السالفة")
    credits = []
    for g in found:
        if g and g["credit"] not in credits:
            credits.append(g["credit"])
    P.save_json(os.path.join(build, "result.json"), {"voice_generated": generated, "seconds": round(seconds, 1),
                                                      "pictures": [g["page"] for g in found if g]})
    with open(os.path.join(folder, "post.txt"), "w", encoding="utf-8") as f:
        tags = " ".join("#" + t.lstrip("#").replace(" ", "_") for t in board.get("hashtags", []))
        text = board.get("post_text", board.get("title", "")) + "\n\n" + tags + "\n"
        if credits:
            text += "\n📷 الصور: " + "؛ ".join(credits)
        if any(s.get("map") for s in scenes):
            text += "\n🗺️ الخرائط: Natural Earth"
        f.write(text.strip() + "\n")
    return out
