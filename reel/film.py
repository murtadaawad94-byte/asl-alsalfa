"""The documentary look: real photos with slow camera moves, animated maps, clean titles (photo credits go in the post text),
a progress line and an end card. Frames are drawn here and sent straight to ffmpeg."""
import os
import re
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from . import anim, maps
from . import project as P
from . import text as T

W, H, FPS = 1080, 1920, 30
FADE = 0.5  # crossfade between scenes, seconds
Image.MAX_IMAGE_PIXELS = 400_000_000  # some museum scans are huge; they come from Wikimedia, not from strangers

# Looks, so that the episodes do not all look the same: the colour of titles and lines, the title style and the
# colour of the photos. An episode can name one ("look"); otherwise they take turns.
LOOKS = {
    "gold": dict(accent=(236, 186, 82), title="bar", tint=(1.03, 1.0, 0.955), sat=0.9),
    "ember": dict(accent=(234, 104, 76), title="box", tint=(1.02, 0.99, 0.97), sat=0.82),
    "teal": dict(accent=(96, 200, 204), title="line", tint=(0.97, 1.0, 1.03), sat=0.86),
}
LOOK, GOLD, L = LOOKS["gold"], LOOKS["gold"]["accent"], {}


def ease(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def rise(x):
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def _cv2():
    import cv2
    return cv2


def setup(width=1080, height=1920, look="gold"):
    """Frame size and look for the next video: 1080x1920 for Reels, 1920x1080 for YouTube videos."""
    global W, H, LOOK, GOLD, L, _TOP, _BOT
    W, H = width, height
    LOOK = LOOKS.get(look, LOOKS["gold"])
    GOLD = LOOK["accent"]
    maps.GOLD = GOLD
    wide = W > H
    L = dict(wide=wide, title_top=96 if wide else 250, title_right=W - (120 if wide else 80),
             title_width=1150 if wide else 880, big_y=90 if wide else 250,
             card_cy=H * 0.535 if wide else 935, card_box=(1150, 680) if wide else (930, 960),
             caption_y=968 if wide else 1470, top=360 if wide else 600, bottom=420 if wide else 720,
             end=dict(line=260, brand=290, when=470, tomorrow=575, tease=645, button=905) if wide else
             dict(line=520, brand=560, when=760, tomorrow=960, tease=1040, button=1330),
             tease_width=1400 if wide else 900, chapter_y=H * 0.4)
    _TOP = np.round(256 * (1 - 0.7 * (1 - np.linspace(0, 1, L["top"])) ** 1.6)).astype(np.uint16)[:, None, None]
    _BOT = np.round(256 * (1 - 0.74 * np.linspace(0, 1, L["bottom"]) ** 1.35)).astype(np.uint16)[:, None, None]


# -- pictures ------------------------------------------------------------------
def grade(img):
    """One look for every photo: even contrast, slightly warm, a little less colour. Old photos stay old."""
    a = np.asarray(img, np.float32) / 255
    lum = a.mean(2)
    lo, hi = np.percentile(lum[::4, ::4], (0.6, 99.6))
    a = np.clip((a - lo) / max(hi - lo, 0.25), 0, 1)
    a = (a * a * (3 - 2 * a)) * 0.3 + a * 0.7
    g = a.mean(2, keepdims=True)
    a = g + (a - g) * LOOK["sat"]
    a = a * np.array(LOOK["tint"], np.float32)
    return (np.clip(a, 0, 1) * 255).astype(np.uint8)


def load(path, need_h):
    img = ImageOps.exif_transpose(Image.open(path))
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGBA", img.size, (24, 24, 24, 255))
        bg.alpha_composite(img)
        img = bg
    img = img.convert("RGB")
    if img.height != need_h:
        img = img.resize((max(int(img.width * need_h / img.height), 2), need_h), Image.LANCZOS)
    return img


def blurred_cover(img, dark=0.42):
    """The photo itself, blurred and darker, filling the whole frame."""
    small = img.copy()
    small.thumbnail((360, 640))
    s = max(W * 1.15 / small.width, H * 1.15 / small.height)
    small = small.resize((int(small.width * s / 4) + 1, int(small.height * s / 4) + 1), Image.BILINEAR)
    small = small.filter(ImageFilter.GaussianBlur(9)).resize((int(small.width * 4), int(small.height * 4)), Image.BILINEAR)
    a = np.asarray(small, np.float32) * dark
    return a.astype(np.uint8)


def fit_view(img_w, img_h, f, cx, cy):
    hw, hh = W / 2 / f, H / 2 / f
    cx = min(max(cx, hw), img_w - hw) if img_w > 2 * hw else img_w / 2
    cy = min(max(cy, hh), img_h - hh) if img_h > 2 * hh else img_h / 2
    return cx, cy


class Scene:
    """One scene: its picture and its title (photo credits go in the post text, not on screen). u is seconds since the scene's slot began."""

    def __init__(self, spec, seconds, index):
        self.spec, self.seconds, self.index = spec, seconds, index
        # chapters are for long YouTube videos; a Reel is too short for them
        self.chapter = Chapter(spec["chapter"], spec.get("chapter_number", 1)) if spec.get("chapter") and W > H else None
        head = spec.get("headline") if not self.chapter else ""
        self.headline = Headline(head, seconds) if head else None
        self.flash = 0  # a sound cue for big numbers

    def picture(self, u):
        raise NotImplementedError

    def frame(self, u):
        img = np.array(self.picture(u), copy=True)
        scrim(img)
        if self.chapter:
            self.chapter.draw(img, u)
        if self.headline:
            self.headline.draw(img, u)
        return img


class Photo(Scene):
    def __init__(self, spec, seconds, index, path, credit):
        super().__init__(spec, seconds, index)
        pic = spec.get("image") if isinstance(spec.get("image"), dict) else {}
        probe = Image.open(path)
        w, h = ImageOps.exif_transpose(probe).size
        mode = pic.get("mode", "auto")
        if mode not in ("fill", "frame"):
            mode = "frame" if h < 1050 or w / h > 2.6 or (W > H and w / h < 1.1) else "fill"
        if W > H and mode == "fill" and w / h < 0.9:
            mode = "frame"  # a tall picture in a wide frame would lose most of itself
        self.mode = mode
        fx, fy = (pic.get("focus") or [0.5, 0.45])[:2]
        self.move = pic.get("move") or ("left", "right", "in", "left", "out", "right")[index % 6]
        if mode == "fill":
            self.keep = 1.22  # stored a little bigger than needed, for the camera to move in
            img = load(path, int(max(H, W * h / w) * self.keep) + 2)
            self.src = grade(img)
            self.sh, self.sw = self.src.shape[:2]
            self.focus = (fx * self.sw, fy * self.sh)
        else:
            img = load(path, min(h, 1500))
            self.bg = blurred_cover(img)
            g = Image.fromarray(grade(img))
            g.thumbnail(L["card_box"], Image.LANCZOS)
            self.card = card(g)
        self.cover = blurred_cover(img) if mode == "fill" else self.bg  # for the end card

    def picture(self, u):
        cv2 = _cv2()
        x = ease((u + FADE / 2) / (self.seconds + FADE))
        if self.mode == "fill":
            base = max(W / self.sw, H / self.sh) * self.keep  # zoom 1.0 = the view just covers the frame
            z = {"in": 1.0 + 0.13 * x, "out": 1.13 - 0.13 * x}.get(self.move, 1.02 + 0.05 * x)
            f = z * base / self.keep
            cx, cy = self.focus
            if self.move in ("left", "right"):
                slack = max(self.sw - W / f, 0)
                swing = min(slack * 0.42, self.sw * 0.3)
                d = (x - 0.5) * swing * (1 if self.move == "right" else -1)
                cx += d
            cx, cy = fit_view(self.sw, self.sh, f, cx, cy)
            m = np.float32([[f, 0, W / 2 - cx * f], [0, f, H / 2 - cy * f]])
            return cv2.warpAffine(self.src, m, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        # frame: the whole picture on a card, over a blurred copy of itself
        bh, bw = self.bg.shape[:2]
        zb = 1.0 + 0.05 * x
        m = np.float32([[zb, 0, W / 2 - bw / 2 * zb], [0, zb, H / 2 - bh / 2 * zb]])
        out = cv2.warpAffine(self.bg, m, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        zc = 0.97 + 0.06 * x
        ch, cw = self.card.shape[:2]
        cy = L["card_cy"]
        y0, y1 = int(max(cy - ch / 2 * zc - 2, 0)), int(min(cy + ch / 2 * zc + 2, H))
        x0, x1 = int(max(W / 2 - cw / 2 * zc - 2, 0)), int(min(W / 2 + cw / 2 * zc + 2, W))
        mc = np.float32([[zc, 0, W / 2 - cw / 2 * zc - x0], [0, zc, cy - ch / 2 * zc - y0]])
        layer = cv2.warpAffine(self.card, mc, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
        paste(out, layer, x0, y0)
        return out


class MapScene(Scene):
    def __init__(self, spec, seconds, index):
        super().__init__(spec, seconds, index)
        self.map = maps.Map(spec["map"], (W, H), seconds)
        self.cover = blurred_cover(Image.fromarray(self.map.base))

    def picture(self, u):
        return self.map.frame(max(u, 0))


class AnimScene(Scene):
    """An animated explanation: icons, steps, a timeline or a count, drawn in the colours of the look."""

    def __init__(self, spec, seconds, index):
        super().__init__(spec, seconds, index)
        self.anim = anim.Anim(spec["anim"], seconds)
        self.cover = blurred_cover(Image.fromarray(self.anim.bg))

    def picture(self, u):
        return self.anim.frame(max(u, 0))


class Clip(Scene):
    """A 3D scene rendered beforehand (see reel/sets): a video clip played under the title, a little faster or
    slower so that it fills the scene, then held on its last frame."""

    def __init__(self, spec, seconds, index, path):
        super().__init__(spec, seconds, index)
        import imageio_ffmpeg
        self.path = path
        frames, length = imageio_ffmpeg.count_frames_and_secs(path)
        self.count = max(frames, 1)
        self.rate = min(max(length / max(seconds + FADE, 0.5), 0.8), 1.25)  # clip seconds per scene second
        self.fps = self.count / max(length, 0.01)
        self.reader, self.at, self.last = None, -1, None
        first = self._frame(0)
        self.cover = blurred_cover(Image.fromarray(first))

    def _open(self):
        import imageio_ffmpeg
        self.reader = imageio_ffmpeg.read_frames(self.path, pix_fmt="rgb24", output_params=["-vf", "scale=%d:%d" % (W, H)])
        meta = next(self.reader)  # the first item is information about the video
        self.at = -1
        return meta

    def _frame(self, k):
        k = min(max(int(k), 0), self.count - 1)
        if self.reader is None or k < self.at:
            self._open()
        while self.at < k:
            try:
                raw = next(self.reader)
            except StopIteration:
                break
            self.at += 1
            self.last = np.frombuffer(raw, dtype=np.uint8).reshape(H, W, 3)
        return self.last

    def picture(self, u):
        return self._frame((max(u, 0) + FADE / 2) * self.rate * self.fps)


class Plain(Scene):
    """When no picture could be found: a dark, quiet background, so the video still goes out."""

    def __init__(self, spec, seconds, index, cover=None):
        super().__init__(spec, seconds, index)
        if cover is None:
            yy = np.linspace(0, 1, H)[:, None, None]
            cover = (np.array([14, 26, 34]) * (1 - yy) + np.array([30, 22, 18]) * yy).astype(np.uint8)
            cover = np.repeat(cover, W, axis=1)
        self.cover = cover

    def picture(self, u):
        cv2 = _cv2()
        x = ease((u + FADE / 2) / (self.seconds + FADE))
        ch, cw = self.cover.shape[:2]
        z = max(W / cw, H / ch) * (1.02 + 0.05 * x)
        m = np.float32([[z, 0, W / 2 - cw / 2 * z], [0, z, H / 2 - ch / 2 * z]])
        return cv2.warpAffine(self.cover, m, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


class End(Plain):
    """The last scene: the name of the channel, the time of the daily story, tomorrow's story and a follow button."""

    def __init__(self, spec, seconds, index, cover, brand, tease, when, next_word="غداً", follow="تابعنا"):
        super().__init__(dict(spec, headline="", chapter=""), seconds, index, cover)
        e = L["end"]
        self.parts = [
            (np.asarray(T.render(brand, "Black", 124, shadow=(0, 0, 0, 200), blur=14)), e["brand"]),
            (np.asarray(T.render(when, "Medium", 50, fill=(255, 255, 255, 225), shadow=(0, 0, 0, 200))), e["when"]),
            (np.asarray(T.render(next_word, "Bold", 54, fill=GOLD + (255,), shadow=(0, 0, 0, 200))), e["tomorrow"]),
            (np.asarray(T.render(tease, "Black", 74, most=L["tease_width"], shadow=(0, 0, 0, 220), blur=12)), e["tease"]),
        ]
        self.button = button(follow)

    def frame(self, u):
        img = np.array(self.picture(u), copy=True)
        dim = 0.3 * ease((u + FADE / 2) / 0.6)
        img = (img * (1 - dim)).astype(np.uint8)
        line_w = int(160 * rise((u - 0.1) / 0.5))
        if line_w > 2:
            y = L["end"]["line"]
            img[y:y + 6, W // 2 - line_w // 2:W // 2 + line_w // 2] = GOLD
        for k, (part, y) in enumerate(self.parts):
            p = rise((u - 0.15 - 0.18 * k) / 0.5)
            if p > 0:
                paste(img, part, (W - part.shape[1]) // 2, int(y + 36 * (1 - p)), p)
        p = rise((u - 0.95) / 0.45)
        if p > 0:
            beat = 1 + 0.045 * np.sin(max(u - 1.4, 0) * 5.0) * (u > 1.4)
            b = self.button
            if abs(beat - 1) > 0.002:
                cv2 = _cv2()
                b = cv2.resize(b, (int(b.shape[1] * beat), int(b.shape[0] * beat)), interpolation=cv2.INTER_LINEAR)
            paste(img, b, (W - b.shape[1]) // 2, int(L["end"]["button"] - b.shape[0] / 2 + 30 * (1 - p)), p)
        return img


# -- titles ----------------------------------------------------------------------
NUMBER = re.compile(r"(\d{3,4})")


class Headline:
    """The title of a scene. A year or a big number gets its own large style and counts up."""

    def __init__(self, text, seconds):
        self.text, self.seconds = text.strip(), seconds
        m = NUMBER.search(self.text)
        self.big = bool(m) and len(self.text.split()) <= 3
        if self.big:
            self.number = int(m.group(1))
            self.rest = (self.text[:m.start()] + self.text[m.end():]).strip(" -،,")
            self.start = self.number - 60 if 1000 <= self.number <= 2100 else 0
            self.rest_img = np.asarray(T.render(self.rest, "Black", 70, shadow=(0, 0, 0, 210), blur=10)) if self.rest else None
            self.cache = {}
        else:
            style = LOOK["title"]
            ink = T.render(self.text, "Black", 80, most=L["title_width"], align="center" if style == "line" else "right",
                           shadow=(0, 0, 0, 210), blur=12)
            if style == "box":  # the title on a dark panel with a coloured edge
                panel = Image.new("RGBA", (ink.width + 70, ink.height + 36), (0, 0, 0, 0))
                d = ImageDraw.Draw(panel)
                d.rounded_rectangle((0, 0, panel.width - 1, panel.height - 1), radius=16, fill=(12, 14, 18, 178))
                d.rectangle((panel.width - 12, 0, panel.width - 1, panel.height - 1), fill=GOLD + (255,))
                panel.alpha_composite(ink, (26, 18))
                ink = panel
            elif style == "line":  # centred, with a short coloured line under it
                under = Image.new("RGBA", (ink.width, ink.height + 26), (0, 0, 0, 0))
                under.alpha_composite(ink, (0, 0))
                ImageDraw.Draw(under).rectangle((ink.width // 2 - 70, ink.height + 12, ink.width // 2 + 70, ink.height + 18),
                                                fill=GOLD + (255,))
                ink = under
            self.style = style
            self.img = np.asarray(ink)
        self.hit_at = 0.25

    def digits(self, n):
        if n not in self.cache:
            self.cache[n] = np.asarray(T.render(str(n), "Black", 230, fill=GOLD + (255,), shadow=(0, 0, 0, 220), blur=16, offset=(0, 8)))
        return self.cache[n]

    def draw(self, img, u):
        show = ease((u - 0.12) / 0.35) * (1 - ease((u - (self.seconds - 0.3)) / 0.25))
        if show <= 0:
            return
        if self.big:
            c = rise((u - 0.2) / 1.0)
            n = int(round(self.start + (self.number - self.start) * c))
            d = self.digits(n)
            y = int(L["big_y"] + 30 * (1 - rise((u - 0.12) / 0.4)))
            paste(img, d, (W - d.shape[1]) // 2, y, show)
            if self.rest_img is not None:
                paste(img, self.rest_img, (W - self.rest_img.shape[1]) // 2, y + d.shape[0] - 6, show)
            return
        p = rise((u - 0.18) / 0.45)
        right, top = L["title_right"], L["title_top"]
        if self.style == "line":
            paste(img, self.img, (W - self.img.shape[1]) // 2, int(top - 6 + 24 * (1 - p)), show * p)
            return
        if self.style == "bar":
            bar_h = int(self.img.shape[0] * rise((u - 0.08) / 0.3))
            if bar_h > 2:
                img[top:top + bar_h, right + 12:right + 22] = (img[top:top + bar_h, right + 12:right + 22] * (1 - show) + np.array(GOLD) * show).astype(np.uint8)
        paste(img, self.img, int(right - self.img.shape[1] + 40 * (1 - p)), top - 6, show * p)


ORDINALS = "الأول الثاني الثالث الرابع الخامس السادس السابع الثامن التاسع العاشر".split()


class Chapter:
    """The title of a new part of a long video, big in the middle of the picture for a few seconds."""

    def __init__(self, text, number):
        label = "الفصل " + (ORDINALS[number - 1] if 1 <= number <= len(ORDINALS) else str(number))
        self.label = np.asarray(T.render(label, "Bold", 46, fill=GOLD + (255,), shadow=(0, 0, 0, 220), blur=8))
        self.title = np.asarray(T.render(text, "Black", 104, most=int(W * 0.8), shadow=(0, 0, 0, 230), blur=16))
        self.until = 3.4

    def draw(self, img, u):
        show = ease((u - 0.05) / 0.4) * (1 - ease((u - self.until) / 0.5))
        if show <= 0:
            return
        img[:] = (img * (1 - 0.45 * show)).astype(np.uint8)
        y = int(L["chapter_y"])
        p = rise((u - 0.1) / 0.6)
        paste(img, self.label, (W - self.label.shape[1]) // 2, y - self.label.shape[0] - 26, show)
        line = int(220 * p)
        if line > 2:
            img[y - 12:y - 7, W // 2 - line // 2:W // 2 + line // 2] = GOLD
        paste(img, self.title, (W - self.title.shape[1]) // 2, int(y + 10 + 30 * (1 - p)), show * p)


def card(pic):
    """The picture with a thin light frame and a soft shadow."""
    edge = 4
    framed = ImageOps.expand(pic, border=edge, fill=(232, 218, 190))
    pad = 60
    canvas = Image.new("RGBA", (framed.width + 2 * pad, framed.height + 2 * pad), (0, 0, 0, 0))
    shadow = Image.new("L", canvas.size, 0)
    ImageDraw.Draw(shadow).rectangle((pad, pad + 14, pad + framed.width, pad + framed.height + 14), fill=200)
    shadow = shadow.filter(ImageFilter.GaussianBlur(24))
    dark = Image.new("RGBA", canvas.size, (0, 0, 0, 255))
    dark.putalpha(shadow)
    canvas.alpha_composite(dark)
    canvas.paste(framed, (pad, pad))
    return np.asarray(canvas)


def button(label):
    t = T.render(label, "Black", 62, fill=(20, 22, 26, 255), shadow=None)
    w, h = t.width + 120, t.height + 56
    b = Image.new("RGBA", (w + 40, h + 40), (0, 0, 0, 0))
    glow = Image.new("L", b.size, 0)
    ImageDraw.Draw(glow).rounded_rectangle((20, 26, 20 + w, 26 + h), radius=h // 2, fill=150)
    shade = Image.new("RGBA", b.size, (0, 0, 0, 255))
    shade.putalpha(glow.filter(ImageFilter.GaussianBlur(12)))
    b.alpha_composite(shade)
    ImageDraw.Draw(b).rounded_rectangle((20, 20, 20 + w, 20 + h), radius=h // 2, fill=GOLD + (255,))
    b.alpha_composite(t, (20 + (w - t.width) // 2, 20 + (h - t.height) // 2))
    return np.asarray(b)


# -- drawing helpers -------------------------------------------------------------
_TOP = _BOT = None


def scrim(img):
    """Darker at the top and the bottom, so titles and captions are easy to read on any photo."""
    t, b = L["top"], L["bottom"]
    img[:t] = (img[:t].astype(np.uint16) * _TOP >> 8).astype(np.uint8)
    img[H - b:] = (img[H - b:].astype(np.uint16) * _BOT >> 8).astype(np.uint8)


def paste(img, rgba, x, y, alpha=1.0):
    if alpha <= 0.003:
        return
    h, w = rgba.shape[:2]
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, W), min(y + h, H)
    if x1 <= x0 or y1 <= y0:
        return
    part = rgba[y0 - y:y1 - y, x0 - x:x1 - x]
    a = part[..., 3:4].astype(np.float32) * (alpha / 255)
    region = img[y0:y1, x0:x1]
    region[:] = (region * (1 - a) + part[..., :3] * a).astype(np.uint8)


class Overlay:
    """What stays on screen the whole time: the channel's name and a thin progress line."""

    def __init__(self, brand, seconds, end_from):
        self.seconds, self.end_from = seconds, end_from
        name = T.render(brand, "Bold", 40, fill=(255, 255, 255, 235), shadow=(0, 0, 0, 200), blur=6, offset=(0, 2))
        mark = Image.new("RGBA", (name.width + 34, max(name.height, 30)), (0, 0, 0, 0))
        mark.alpha_composite(name, (0, (mark.height - name.height) // 2))
        cy = mark.height // 2
        ImageDraw.Draw(mark).polygon([(name.width + 22, cy - 9), (name.width + 31, cy), (name.width + 22, cy + 9), (name.width + 13, cy)], fill=GOLD + (255,))
        self.mark = np.asarray(mark)

    def draw(self, img, t):
        fade = 1 - ease((t - self.end_from) / 0.5)
        x = 46 if W > H else W - 46 - self.mark.shape[1]  # wide: the titles take the top right
        paste(img, self.mark, x, 46 if W > H else 64, fade)
        done = int(W * min(t / self.seconds, 1))
        img[0:6] = (img[0:6] * 0.6 + 40).astype(np.uint8)
        if done:
            img[0:6, W - done:] = GOLD  # fills from right to left, the way Arabic reads


# -- putting it together ---------------------------------------------------------
def build(board, slots, found, tease, when, next_word="غداً", follow="تابعنا"):
    """slots: [(start, end)] per scene. found: per scene {"path", "credit"} or None."""
    scenes, last_cover, hero = [], None, None
    count = len(board["scenes"])
    for i, (s, (a, b), got) in enumerate(zip(board["scenes"], slots, found)):
        seconds = b - a
        if i == count - 1 and s.get("end_card"):
            scenes.append(End(s, seconds, i, hero if hero is not None else last_cover, board.get("brand", ""), tease, when,
                              next_word, follow))
            continue
        try:
            if got and got.get("clip"):
                scene = Clip(s, seconds, i, got["clip"])
            elif s.get("anim"):
                scene = AnimScene(s, seconds, i)
            elif s.get("map"):
                scene = MapScene(s, seconds, i)
            elif got:
                scene = Photo(s, seconds, i, got["path"], got.get("credit"))
            else:
                scene = Plain(s, seconds, i, last_cover)
        except (P.Problem, OSError, ValueError) as e:
            print("    scene %d: %s, using a plain background" % (i + 1, e))
            scene = Plain(s, seconds, i, last_cover)
        last_cover = scene.cover
        if hero is None and isinstance(scene, Photo):
            hero = scene.cover  # the first photo of the story is the background of the end card
        scenes.append(scene)
    return scenes


def render(scenes, slots, seconds, sound, captions, fonts_dir, out, brand):
    T.check()
    cv2 = _cv2()
    cv2.setNumThreads(2)
    overlay = Overlay(brand, seconds, slots[-1][0] if isinstance(scenes[-1], End) else seconds + 1)
    build_dir = os.path.dirname(os.path.abspath(captions))
    # no film grain: it looks nice but makes the file several times bigger, and the video must stay well under
    # 100 MB (GitHub refuses bigger files, and Instagram fetches the video from GitHub)
    vf = ("[0:v]scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,vignette=angle=PI/4.6,"
          "ass=%s:fontsdir=%s[out]"
          % (os.path.basename(captions), os.path.relpath(fonts_dir, build_dir).replace("\\", "/")))
    # a Reel must stay under 95 MB however long it is: the bit rate is capped to fit (85 MB, with the sound)
    rate = "%.1fM" % (min(6.0, 85 * 8 / max(seconds, 1) - 0.25) if H > W else 8.0)
    cmd = [P.find_ffmpeg(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
           "-r", str(FPS), "-i", "-", "-i", os.path.abspath(sound), "-filter_complex", vf, "-map", "[out]", "-map", "1:a",
           "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000",
           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-maxrate", rate, "-bufsize", "16M",
           "-profile:v", "high",
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", "%.3f" % seconds, os.path.abspath(out)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, cwd=build_dir, stderr=subprocess.PIPE)
    total = int(round(seconds * FPS))
    try:
        for n in range(total):
            t = n / FPS
            live = [i for i, (a, b) in enumerate(slots)
                    if (a - FADE / 2 if i else -1) <= t < (b + FADE / 2 if i < len(slots) - 1 else seconds + 1)]
            if len(live) == 1:
                i = live[0]
                frame = scenes[i].frame(t - slots[i][0])
            else:
                i, j = live[0], live[-1]
                k = ease((t - (slots[j][0] - FADE / 2)) / FADE)
                frame = cv2.addWeighted(scenes[i].frame(t - slots[i][0]), 1 - k, scenes[j].frame(t - slots[j][0]), k, 0)
            overlay.draw(frame, t)
            p.stdin.write(frame.tobytes())
            if n % (FPS * 10) == 0:
                print("    %d of %d seconds" % (t, seconds), flush=True)
        p.stdin.close()
    except BrokenPipeError:
        pass
    err = p.stderr.read().decode(errors="replace")
    if p.wait():
        raise P.Problem("ffmpeg stopped with an error:\n  " + err[-1200:])
    size = os.path.getsize(out) / 1e6
    print("    %.0f MB" % size)
    if size > 95 and H > W:  # the Reel goes through GitHub to Instagram; a YouTube video goes straight to YouTube
        raise P.Problem("The video is %.0f MB, too big for GitHub and Instagram (95 MB at most)." % size)
    return out


setup()
