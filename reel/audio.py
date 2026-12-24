"""Voice clean-up, music, sound effects and the final mix. The music and effects
are generated here from scratch, so there are no copyright claims to worry about.
To use your own track, save it as assets/music/music.mp3 (or .wav, .m4a)."""
import glob
import os
import subprocess
import wave

import numpy as np

from . import project as P

SR = 48000


def load(path, channels=1):
    """Reads any audio file as floats."""
    r = subprocess.run([P.find_ffmpeg(), "-v", "error", "-i", path, "-f", "s16le", "-ac", str(channels),
                        "-ar", str(SR), "-"], capture_output=True)
    if r.returncode or not r.stdout:
        raise P.Problem("Could not read the audio file %s\n  %s" % (path, r.stderr.decode(errors="replace")[:300]))
    a = np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768
    return a.reshape(-1, 2) if channels == 2 else a


def faster(a, factor):
    """The same speech, `factor` times faster, at the same pitch."""
    if factor <= 1.001:
        return a
    raw = (np.clip(a, -1, 1) * 32767).astype(np.int16).tobytes()
    r = subprocess.run([P.find_ffmpeg(), "-v", "error", "-f", "s16le", "-ac", "1", "-ar", str(SR), "-i", "-",
                        "-filter:a", "atempo=%.4f" % factor, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                       input=raw, capture_output=True)
    if r.returncode or not r.stdout:
        raise P.Problem("Could not speed up the voice\n  %s" % r.stderr.decode(errors="replace")[:300])
    return np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768


def save(path, a):
    a = np.clip(a, -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(1 if a.ndim == 1 else 2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((a * 32767).astype(np.int16).tobytes())


def loudness(a, win=0.02):
    """Volume curve, one value per `win` seconds."""
    n = int(SR * win)
    m = len(a) // n
    return np.sqrt((a[:m * n].reshape(m, n) ** 2).mean(1) + 1e-12)


def clean_voice(path):
    """Cuts the silence at both ends and sets an even volume."""
    a = load(path)
    env = loudness(a)
    loud = np.where(env > max(env.max() * 0.04, 1e-4))[0]
    if not len(loud):
        raise P.Problem("This voice file is silent: " + path)
    n = int(SR * 0.02)
    a = a[max(loud[0] - 2, 0) * n:(loud[-1] + 5) * n]
    env = loudness(a)
    level = np.sqrt((env[env > env.max() * 0.1] ** 2).mean())
    a = a * min(0.14 / level, 12)
    a = np.tanh(a * 1.1) / 1.1
    f = int(SR * 0.008)
    a[:f] *= np.linspace(0, 1, f)
    a[-f:] *= np.linspace(1, 0, f)
    return a


def pauses(a, shortest=0.1):
    """Silent gaps inside the voice, as (start, end) in seconds."""
    env = loudness(a, 0.01)
    quiet = env < env.max() * 0.06
    gaps, start = [], None
    for i, q in enumerate(np.append(quiet, False)):
        if q and start is None:
            start = i
        elif not q and start is not None:
            if (i - start) * 0.01 >= shortest and start > 5 and i < len(quiet) - 5:
                gaps.append((start * 0.01, i * 0.01))
            start = None
    return gaps


# -- generated music and effects ---------------------------------------------
def band(a, lo, hi):
    f = np.fft.rfftfreq(len(a), 1 / SR)
    s = np.fft.rfft(a)
    s *= 1 / (1 + (lo / np.maximum(f, 1)) ** 4) / (1 + (f / hi) ** 4)
    return np.fft.irfft(s, len(a))


def hz(note):
    return 440 * 2 ** ((note - 69) / 12)


MOODS = {
    "calm": dict(bpm=82, chords=[(53, 57, 60, 64), (57, 60, 64, 67), (50, 57, 60, 65), (48, 55, 59, 64)], kick=(0, 2), hats=False),
    "upbeat": dict(bpm=112, chords=[(48, 55, 60, 64), (55, 59, 62, 67), (57, 60, 64, 69), (53, 57, 60, 65)], kick=(0, 1, 2, 3), hats=True),
    "tense": dict(bpm=96, chords=[(45, 57, 60, 64), (41, 57, 60, 65), (50, 57, 62, 65), (40, 56, 59, 64)], kick=(0, 2), hats=True),
}


def make_music(seconds, mood, seed=3):
    m, rng = MOODS[mood], np.random.default_rng(seed)
    beat = 60 / m["bpm"]
    out = np.zeros((int(SR * (seconds + 3)), 2), np.float32)

    def add(sound, at, gain=1.0, pan=0.0):
        i = int(at * SR)
        part = sound[:max(len(out) - i, 0)]
        if len(part):
            out[i:i + len(part), 0] += part * gain * (1 - max(pan, 0))
            out[i:i + len(part), 1] += part * gain * (1 + min(pan, 0))

    def pad(note, dur):
        t = np.arange(int(SR * dur)) / SR
        s = sum(np.sin(2 * np.pi * hz(note) * h * d * t) / h ** 1.8 for h in (1, 2, 3) for d in (0.997, 1.003))
        return s * np.minimum(t / 0.5, 1) * np.minimum((dur - t) / 0.6, 1)

    def pluck(note):
        t = np.arange(int(SR * 0.7)) / SR
        f = hz(note)
        return (np.sin(2 * np.pi * f * t) * np.exp(-t * 7) + 0.35 * np.sin(2 * np.pi * f * 3.98 * t) * np.exp(-t * 22)) * np.minimum(t / 0.003, 1)

    t = np.arange(int(SR * 0.28)) / SR
    kick = np.sin(2 * np.pi * (46 * t + 2.2 * (1 - np.exp(-t * 38)))) * np.exp(-t * 13)
    t = np.arange(int(SR * 0.06)) / SR
    hat = band(rng.normal(0, 1, len(t)), 6500, 15000) * np.exp(-t * 75)
    bar, time = 0, 0.0
    while time < seconds + 1:
        chord = m["chords"][bar % 4]
        for j, note in enumerate(chord):
            add(pad(note, beat * 4 + 0.5), time, 0.05, (j - 1.5) * 0.25)
        add(pad(chord[0] - 12, beat * 4), time, 0.085)
        for e in range(8):
            if rng.random() < 0.72 or e == 0:
                add(pluck(chord[(e * 3 + bar) % 4] + 12 * (1 + (e % 3 == 2))), time + e * beat / 2, 0.085, 0.35 * (-1) ** e)
        if bar:
            for b in m["kick"]:
                add(kick, time + b * beat, 0.3)
            if m["hats"]:
                for b in range(4):
                    add(hat, time + (b + 0.5) * beat, 0.08, 0.15)
        time, bar = time + beat * 4, bar + 1
    return out[:int(SR * seconds)]


def whoosh(dur=0.55):
    n = int(SR * dur)
    noise, t = np.random.default_rng(1).normal(0, 1, n), np.linspace(0, 1, n)
    low, mid, high = band(noise, 200, 700), band(noise, 700, 2200), band(noise, 2200, 7000)
    s = low * (1 - t) + mid * np.sin(np.pi * t) + high * t * 0.7
    return s / np.abs(s).max() * np.sin(np.pi * t ** 1.4) ** 2


def pop():
    t = np.arange(int(SR * 0.11)) / SR
    return np.sin(2 * np.pi * (380 * t + 2600 * t * t)) * np.exp(-t * 34) * np.minimum(t / 0.002, 1)


def shimmer():
    out = np.zeros(int(SR * 1.3))
    for i, note in enumerate((84, 88, 91, 96, 100)):
        t = np.arange(len(out) - int(i * 0.055 * SR)) / SR
        out[len(out) - len(t):] += np.sin(2 * np.pi * hz(note) * t) * np.exp(-t * 5) * 0.4
    return out


def mix(voices, cues, seconds, mood, volume, path):
    """voices: [(start, samples)], cues: [(start, name)]"""
    n = int(SR * seconds)
    voice, fx = np.zeros(n, np.float32), np.zeros(n, np.float32)

    def lay(track, s, at, gain=1.0):
        i = max(int(at * SR), 0)
        part = s[:max(n - i, 0)]
        track[i:i + len(part)] += (part * gain).astype(np.float32)

    for at, s in voices:
        lay(voice, s, at)
    bank = {"whoosh": (whoosh(), .13), "pop": (pop(), .12), "shimmer": (shimmer(), .11)}
    for at, name in cues:
        lay(fx, bank[name][0], at, bank[name][1])
    own = [p for p in glob.glob(os.path.join(P.ROOT, "assets", "music", "music.*"))
           if p.lower().endswith((".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac"))]
    if own:
        song = load(own[0], 2)
        song = np.tile(song, (n // len(song) + 1, 1))[:n]
        song = song * (0.11 / max(np.sqrt((song ** 2).mean()), 1e-4))
    else:
        song = make_music(seconds, mood)
        song = song * (0.11 / np.sqrt((song ** 2).mean()))
    # music steps back while someone is speaking
    env = (loudness(voice, 0.02) > 0.012).astype(np.float32)
    k = np.ones(15) / 15
    env = np.convolve(np.convolve(env, np.ones(9), "same") > 0, k, "same")
    duck = np.interp(np.arange(n), np.arange(len(env)) * SR * 0.02, 1 - 0.68 * env)
    fade = np.minimum(1, np.minimum(np.arange(n) / (SR * 0.15), (n - np.arange(n)) / (SR * 0.9)))
    bed = song * (duck * fade * volume)[:, None]
    out = bed + (voice + fx)[:, None]
    peak = np.abs(out).max()
    save(path, out / peak * 0.95 if peak > 0.95 else out)
