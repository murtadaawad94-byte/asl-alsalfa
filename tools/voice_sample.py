"""A short voice sample, to hear a voice before a whole episode is made with it.

    python tools/voice_sample.py [VOICE ...]      e.g. python tools/voice_sample.py Fenrir Puck

Reads the first scenes of the newest episode with each voice, in the channel's style and pace (the same
pause shortening and speed as a real episode), and writes samples/voice-VOICE.m4a. It needs GEMINI_API_KEY;
on GitHub the workflow "5. Voice sample" runs it.
"""
import glob
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np  # noqa: E402

from reel import audio, gemini  # noqa: E402
from reel import project as P  # noqa: E402

SCENES = 4


def main(voices):
    cfg = P.load_config()
    with open(os.path.join(P.ROOT, "channels", "asl", "channel.json"), encoding="utf-8") as f:
        ch = json.load(f)
    first = int(ch.get("first_episode", 1))  # the first episode in the channel's current style
    newest = sorted(glob.glob(os.path.join(P.ROOT, "channels", "asl", "episodes", "%03d-*.json" % first)))[0]
    with open(newest, encoding="utf-8") as f:
        board = json.load(f)
    style = board.get("voice_style") or ch.get("style", {}).get("voice_style", "")
    lines = [s["narration"] for s in board["scenes"][:SCENES]]
    out = os.path.join(P.ROOT, "samples")
    os.makedirs(out, exist_ok=True)
    for name in voices or [ch.get("voice", "Fenrir")]:
        cfg["voice"] = name
        api = gemini.Gemini(cfg)
        parts = []
        for i, text in enumerate(lines, 1):
            raw = os.path.join(out, "raw-%s-%d.wav" % (name, i))
            print("  %s, line %d of %d" % (name, i, len(lines)), flush=True)
            api.speak(text, "msa", style, raw)
            v = audio.clean_voice(raw)
            v = audio.tighten(v, float(ch.get("pause_max") or 0))
            v = audio.faster(v, float(ch.get("voice_speed") or 1))
            parts += [v, np.zeros(int(audio.SR * 0.25), np.float32)]
            os.remove(raw)
        wav = os.path.join(out, "voice-%s.wav" % name)
        audio.save(wav, np.concatenate(parts))
        m4a = wav[:-4] + ".m4a"
        subprocess.run([P.find_ffmpeg(), "-v", "error", "-y", "-i", wav, "-c:a", "aac", "-b:a", "128k", m4a], check=True)
        os.remove(wav)
        print("Wrote %s (%s, from episode %d)" % (os.path.relpath(m4a, P.ROOT), name, board["number"]))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except P.Problem as e:
        sys.exit("\nProblem: %s" % e)
