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


def tighten(a, longest=0.3):
    """Shortens every silent gap inside the voice to at most `longest` seconds, so the story keeps moving.
    Short breaths stay as they are; a long dramatic pause becomes a short one."""
    if not longest:
        return a
    keep, at = [], 0
    for start, end in pauses(a, longest + 0.05):
        cut_from = int((start + longest / 2) * SR)
        cut_to = int((end - longest / 2) * SR)
        if cut_to > cut_from:
            keep.append(a[at:cut_from])
            at = cut_to
    if not keep:
        return a
    keep.append(a[at:])
    f = int(SR * 0.006)  # a tiny fade at every joint, so no click is heard
    for part in keep:
        if len(part) > 2 * f:
            part[:f] *= np.linspace(0, 1, f)
            part[-f:] *= np.linspace(1, 0, f)
    return np.concatenate(keep)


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


def reverb(x, seconds=2.6, wet=0.32, seed=11):
    """A large, soft room: the signal folded with a fading cloud of noise, a little different left and right."""
    rng = np.random.default_rng(seed)
    n = int(SR * seconds)
    t = np.arange(n) / SR
    out = np.zeros((len(x), 2), np.float32)
    mono = x if x.ndim == 1 else x.mean(1)
    size = 1 << int(np.ceil(np.log2(len(mono) + n)))
    spec = np.fft.rfft(mono, size)
    for ch in range(2):
        ir = rng.normal(0, 1, n) * np.exp(-t * 6.9 / seconds)
        ir = band(ir, 180, 7000)
        ir /= np.sqrt((ir ** 2).sum())
        out[:, ch] = np.fft.irfft(spec * np.fft.rfft(ir, size), size)[:len(mono)]
    dry = x if x.ndim == 2 else np.stack([x, x], 1)
    return dry * (1 - wet) + out * wet * 2.2


PROGRESSIONS = [
    [(50, 57, 62, 65), (46, 58, 62, 65), (43, 55, 62, 67), (45, 57, 61, 64)],  # D minor, Hijaz colour on A
    [(45, 57, 60, 64), (41, 57, 60, 65), (48, 55, 60, 64), (40, 56, 59, 64)],  # A minor, Hijaz colour on E
    [(48, 55, 60, 63), (44, 56, 60, 63), (41, 53, 60, 65), (43, 55, 59, 62)],  # C minor, darker
]


def documentary_music(seconds, seed=5):
    """Slow, warm and serious: a minor progression with an Iraqi colour (the C sharp of maqam Hijaz on A),
    a low drone, soft strings and a few piano notes in a big room."""
    rng = np.random.default_rng(seed)
    n = int(SR * (seconds + 4))
    out = np.zeros(n, np.float32)
    beat = 60 / (62 + seed % 3 * 4)
    chords = PROGRESSIONS[seed % len(PROGRESSIONS)]
    root = chords[0][0] - 12

    def add(sound, at, gain):
        i = max(int(at * SR), 0)  # a note nudged a hair before the start must not wrap around
        part = sound[:max(n - i, 0)]
        out[i:i + len(part)] += part * gain

    def strings(note, dur):
        t = np.arange(int(SR * dur)) / SR
        s = np.zeros_like(t)
        for h in range(1, 7):
            for d in (0.996, 1.0, 1.004):
                s += np.sin(2 * np.pi * hz(note) * h * d * t + rng.random() * 6.28) / h ** 1.6
        swell = np.minimum(t / 1.8, 1) * np.minimum((dur - t) / 2.2, 1)
        return s * swell * (1 + 0.06 * np.sin(2 * np.pi * 0.21 * t))

    def piano(note):
        t = np.arange(int(SR * 3.2)) / SR
        f = hz(note)
        s = sum(np.sin(2 * np.pi * f * h * t) * np.exp(-t * (1.4 + h * 0.9)) / h ** 1.3 for h in (1, 2, 3, 4))
        return s * np.minimum(t / 0.004, 1)

    t = np.arange(n) / SR
    drone = (np.sin(2 * np.pi * hz(root) * t) + 0.4 * np.sin(2 * np.pi * hz(root + 12) * t)) * (0.75 + 0.25 * np.sin(2 * np.pi * t / 17))
    out += drone.astype(np.float32) * 0.22
    at, k = 0.0, 0
    bar = beat * 8
    while at < seconds + 1:
        chord = chords[k % 4]
        for j, note in enumerate(chord):
            add(strings(note, bar + 2.4), at, 0.05 if j else 0.07)
        for e in range(8):
            if rng.random() < (0.55 if k else 0.25):
                note = chord[1 + (e + k) % 3] + 12 * (1 + (e % 3 == 0))
                add(piano(note), at + e * beat + rng.normal(0, 0.012), 0.11)
        at, k = at + bar, k + 1
    out = band(out, 45, 9000)
    return reverb(out[:int(SR * seconds)], 3.2, 0.38)


def hit():
    """A deep, soft boom under a big number."""
    t = np.arange(int(SR * 1.8)) / SR
    boom = np.sin(2 * np.pi * (38 * t + 30 * (1 - np.exp(-t * 9)) / 9)) * np.exp(-t * 3.2)
    thump = band(np.random.default_rng(3).normal(0, 1, len(t)), 60, 400) * np.exp(-t * 18) * 0.5
    return (boom + thump) * np.minimum(t / 0.003, 1)


def tap():
    """A soft, low tap when something appears in an animation."""
    t = np.arange(int(SR * 0.5)) / SR
    body = np.sin(2 * np.pi * 150 * t) * np.exp(-t * 22)
    click = band(np.random.default_rng(8).normal(0, 1, len(t)), 1500, 6000) * np.exp(-t * 90) * 0.35
    return (body + click) * np.minimum(t / 0.002, 1)


def riser(dur=1.4):
    t = np.linspace(0, 1, int(SR * dur))
    noise = np.random.default_rng(4).normal(0, 1, len(t))
    s = band(noise, 900, 9000) * t ** 2.2 * 0.6
    s += np.sin(2 * np.pi * np.cumsum(220 + 660 * t ** 2) / SR) * t ** 3 * 0.25
    return s / np.abs(s).max()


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


def mix(voices, cues, seconds, mood, volume, path, seed=5):
    """voices: [(start, samples)], cues: [(start, name)]"""
    n = int(SR * seconds)
    voice, fx = np.zeros(n, np.float32), np.zeros(n, np.float32)

    def lay(track, s, at, gain=1.0):
        i = max(int(at * SR), 0)
        part = s[:max(n - i, 0)]
        track[i:i + len(part)] += (part * gain).astype(np.float32)

    for at, s in voices:
        lay(voice, s, at)
    bank = {"whoosh": (whoosh(), .13), "pop": (pop(), .12), "shimmer": (shimmer(), .11),
            "swish": (whoosh(0.7), .06), "hit": (hit(), .2), "riser": (riser(), .07), "tap": (tap(), .09)}
    for at, name in cues:
        lay(fx, bank[name][0], at, bank[name][1])
    own = [p for p in glob.glob(os.path.join(P.ROOT, "assets", "music", "music.*"))
           if p.lower().endswith((".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac"))]
    if own:
        song = load(own[0], 2)
        song = np.tile(song, (n // len(song) + 1, 1))[:n]
        song = song * (0.11 / max(np.sqrt((song ** 2).mean()), 1e-4))
    else:
        song = documentary_music(seconds, seed) if mood == "documentary" else make_music(seconds, mood)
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
