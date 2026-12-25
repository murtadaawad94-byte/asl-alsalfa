"""Animated explanations between the photos: clean line icons that draw themselves, in the colours of the
episode's look. Real photos show what exists; these show how and why.

    "anim": {"kind": "steps",    "items": [{"icon": "grain", "text": "رمل"}, {"icon": "flame", "text": "نار"}]}
    "anim": {"kind": "mix",      "items": [{"icon": "grain", "text": "رمل"}, {"icon": "salt", "text": "صودا"},
                                           {"icon": "window", "text": "زجاج"}]}          the last item is the result
    "anim": {"kind": "timeline", "items": [{"year": 1952, "text": "بدأ التجارب"}, {"year": 1959, "text": "أعلنها"}]}
    "anim": {"kind": "compare",  "items": [{"icon": "...", "text": "...", "sub": "..."}, {...}]}
    "anim": {"kind": "count",    "items": [{"icon": "building-store", "count": 100, "text": "أكثر من 100 دكان"}]}
    "anim": {"kind": "focus",    "items": [{"icon": "gauge", "text": "...", "sub": "..."}]}

Icons: Tabler Icons outline set (MIT), assets/icons. Any of its 5750 names can be used; tabler.io/icons shows them.
"""
import io
import json
import math
import os
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import film
from . import project as P
from . import text as T

KINDS = ("steps", "mix", "timeline", "compare", "count", "focus")
DARK = (16, 20, 26)


@lru_cache(maxsize=1)
def icons():
    with open(os.path.join(P.ROOT, "assets", "icons", "tabler-outline.json"), encoding="utf-8") as f:
        return json.load(f)


def known(name):
    return name in icons()


@lru_cache(maxsize=512)
def icon(name, size, color=(255, 255, 255), stroke=1.7):
    import cairosvg
    body = icons().get(name) or icons()["help-circle"]
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 24 24" fill="none" '
           'stroke="#%02x%02x%02x" stroke-width="%s" stroke-linecap="round" stroke-linejoin="round">%s</svg>'
           % (size, size, color[0], color[1], color[2], stroke, body))
    return Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode()))).convert("RGBA")


def back(x):
    """Ease out with a small overshoot, for things that pop into place."""
    x = min(max(x, 0.0), 1.0)
    c = 1.70158
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def label(text, size=50, weight="Bold", colour=(255, 255, 255, 255), most=None):
    return T.render(text, weight, size, fill=colour, most=most, shadow=(0, 0, 0, 200), blur=8, offset=(0, 3))


def times(spec, seconds):
    """When each item appears, in seconds from the start of the scene (the sound uses this too)."""
    items = (spec or {}).get("items") or []
    kind = (spec or {}).get("kind", "steps")
    n = len(items)
    if not n:
        return []
    if kind in ("focus", "count"):
        return [0.25]
    if kind == "mix":  # the ingredients one by one, then the result a little later
        first = [0.2 + i * min(0.55, seconds * 0.35 / max(n - 1, 1)) for i in range(n - 1)]
        return first + [max(first[-1] + 0.9, seconds * 0.55)] if first else [0.3]
    start, end = 0.2, max(seconds * 0.72, 0.8)
    return [start + (end - start) * i / max(n - 1, 1) for i in range(n)]


class Anim:
    """One animated scene. frame(u) draws it at u seconds from the start of the scene."""

    def __init__(self, spec, seconds):
        self.spec, self.seconds = spec, seconds
        self.kind = spec.get("kind", "steps") if spec.get("kind") in KINDS else "steps"
        self.items = spec.get("items") or []
        self.at = times(spec, seconds)
        self.W, self.H, self.wide = film.W, film.H, film.W > film.H
        self.accent = film.GOLD
        # content area, clear of the title at the top and the captions at the bottom
        self.top, self.bottom = (250, 880) if self.wide else (470, 1330)
        self.bg = self._background()
        self.labels = [label(it.get("text", ""), 46 if self.wide else 50, most=360 if self.wide else 560) if it.get("text") else None
                       for it in self.items]
        self.subs = [label(it["sub"], 38, "Medium", self.accent + (255,), most=360 if self.wide else 560) if it.get("sub") else None
                     for it in self.items]

    # -- background: dark, with a slow light in the look's colour and a few drifting specks
    def _background(self):
        W, H = int(self.W * 1.12), int(self.H * 1.12)
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        base = np.array([10, 13, 18], np.float32) * (1 - yy[..., None] / H) + np.array([22, 19, 18], np.float32) * (yy[..., None] / H)
        cx, cy = W * 0.62, H * 0.38
        glow = np.exp(-(((xx - cx) / (W * 0.45)) ** 2 + ((yy - cy) / (H * 0.4)) ** 2))[..., None]
        base = base + np.array(self.accent, np.float32) * 0.16 * glow
        dots = (((xx.astype(int) % 46) < 2) & ((yy.astype(int) % 46) < 2))[..., None] * 10.0  # a faint dot grid
        noise = np.random.default_rng(3).normal(0, 2.4, (H, W, 1))
        return np.clip(base + dots + noise, 0, 255).astype(np.uint8)

    def _base(self, u):
        cv2 = film._cv2()
        x = film.ease(u / max(self.seconds, 0.1))
        h, w = self.bg.shape[:2]
        dx, dy = (w - self.W) * (0.2 + 0.6 * x), (h - self.H) * 0.5
        m = np.float32([[1, 0, -dx], [0, 1, -dy]])
        return Image.fromarray(cv2.warpAffine(self.bg, m, (self.W, self.H), flags=cv2.INTER_LINEAR)).convert("RGBA")

    def _specks(self, img, u):
        d = ImageDraw.Draw(img, "RGBA")
        rng = np.random.default_rng(11)
        for _ in range(36):
            x0, y0, sp, r = rng.random() * self.W, rng.random() * self.H, 8 + rng.random() * 22, 1.5 + rng.random() * 2.5
            y = (y0 - u * sp) % self.H
            a = int(60 + 60 * math.sin(u * 1.3 + x0))
            d.ellipse((x0 - r, y - r, x0 + r, y + r), fill=self.accent + (max(a, 0),))

    # -- a round badge with an icon: the ring draws itself, then the icon pops in
    def badge(self, img, cx, cy, r, name, age, big=False):
        if age <= 0:
            return
        d = ImageDraw.Draw(img, "RGBA")
        ring = min(age / 0.45, 1)
        pop = back((age - 0.12) / 0.45)
        rr = r * (0.55 + 0.45 * min(age / 0.3, 1))
        glow_r = rr + 18 + 6 * math.sin(age * 3)
        d.ellipse((cx - glow_r, cy - glow_r, cx + glow_r, cy + glow_r), fill=self.accent + (int(28 * ring),))
        d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=DARK + (238,))
        if ring > 0:
            d.arc((cx - rr, cy - rr, cx + rr, cy + rr), -90, -90 + 360 * ring, fill=self.accent + (255,), width=7 if big else 6)
        if pop > 0.02:
            size = max(int(r * 1.05 * pop), 4)
            ic = icon(name, size)
            img.alpha_composite(ic, (int(cx - size / 2), int(cy - size / 2)))

    def put(self, img, pic, cx, top, age, align="center"):
        """A label that slides up and fades in."""
        if pic is None or age <= 0:
            return
        p = film.rise(age / 0.45)
        a = np.asarray(pic).copy()
        a[..., 3] = (a[..., 3] * p).astype(np.uint8)
        x = {"center": cx - pic.width / 2, "right": cx - pic.width, "left": cx}[align]
        img.alpha_composite(Image.fromarray(a), (int(x), int(top + 20 * (1 - p))))

    def line(self, img, a, b, p, width=6):
        """A connector that draws itself from a to b, with a bright spark at its head."""
        if p <= 0:
            return
        d = ImageDraw.Draw(img, "RGBA")
        x = a[0] + (b[0] - a[0]) * p
        y = a[1] + (b[1] - a[1]) * p
        d.line((a[0], a[1], x, y), fill=self.accent + (90,), width=width + 10)
        d.line((a[0], a[1], x, y), fill=self.accent + (255,), width=width)
        if p < 1:
            d.ellipse((x - 9, y - 9, x + 9, y + 9), fill=(255, 245, 220, 255))

    # -- the kinds -------------------------------------------------------------------
    def frame(self, u):
        img = self._base(u)
        self._specks(img, u)
        getattr(self, "_" + self.kind)(img, u)
        return np.asarray(img.convert("RGB"))

    def _row(self, n, y=None):
        """Positions for n things in reading order: right to left when wide, top to bottom when tall."""
        if self.wide:
            y = y or (self.top + self.bottom) / 2 - 40
            xs = [self.W - 230 - i * (self.W - 460) / max(n - 1, 1) for i in range(n)] if n > 1 else [self.W / 2]
            return [(x, y) for x in xs]
        x = self.W * 0.74
        ys = [self.top + 70 + i * (self.bottom - self.top - 140) / max(n - 1, 1) for i in range(n)] if n > 1 else [(self.top + self.bottom) / 2]
        return [(x, y) for y in ys]

    def _steps(self, img, u):
        n = len(self.items)
        pos = self._row(n)
        r = (92 if n <= 3 else 76) if self.wide else (88 if n <= 3 else 70)
        for i in range(n - 1):  # connectors first, under the badges
            a, b = pos[i], pos[i + 1]
            gap = r + 14
            if self.wide:
                a2, b2 = (a[0] - gap, a[1]), (b[0] + gap, b[1])
            else:
                a2, b2 = (a[0], a[1] + gap), (b[0], b[1] - gap)
            self.line(img, a2, b2, film.ease((u - self.at[i] - 0.25) / max(self.at[i + 1] - self.at[i] - 0.25, 0.2)))
        for i, (it, (x, y)) in enumerate(zip(self.items, pos)):
            age = u - self.at[i]
            self.badge(img, x, y, r, it.get("icon", "point"), age)
            if self.wide:
                self.put(img, self.labels[i], x, y + r + 26, age - 0.15)
                if self.subs[i]:
                    self.put(img, self.subs[i], x, y + r + 26 + (self.labels[i].height if self.labels[i] else 0) + 6, age - 0.25)
            else:
                lab = self.labels[i]
                h = (lab.height if lab else 0) + (self.subs[i].height + 6 if self.subs[i] else 0)
                self.put(img, lab, x - r - 40, y - h / 2, age - 0.15, "right")
                if self.subs[i]:
                    self.put(img, self.subs[i], x - r - 40, y - h / 2 + (lab.height + 6 if lab else 0), age - 0.25, "right")

    def _mix(self, img, u):
        parts, result = self.items[:-1], self.items[-1]
        n = len(parts)
        r = 78 if self.wide else 74
        y1 = self.top + (120 if self.wide else 150)
        xs = [self.W / 2 + (n - 1) / 2 * (300 if self.wide else 300) - i * (300 if self.wide else 300) for i in range(n)]
        d = ImageDraw.Draw(img, "RGBA")
        for i, (it, x) in enumerate(zip(parts, xs)):
            age = u - self.at[i]
            self.badge(img, x, y1, r, it.get("icon", "point"), age)
            self.put(img, self.labels[i], x, y1 + r + 22, age - 0.15)
            if i < n - 1 and age > 0.3:  # a plus sign between ingredients
                px, a = (x + xs[i + 1]) / 2, int(255 * film.ease((age - 0.3) / 0.3))
                d.line((px - 20, y1, px + 20, y1), fill=self.accent + (a,), width=7)
                d.line((px, y1 - 20, px, y1 + 20), fill=self.accent + (a,), width=7)
        rt = self.at[-1]
        y2 = self.bottom - (200 if self.wide else 260)
        if u > rt - 0.6:  # the ingredients flow down into the result
            for x in xs:
                self.line(img, (x, y1 + r + (90 if self.wide else 100)), (self.W / 2, y2 - 130), film.ease((u - rt + 0.6) / 0.6), 5)
        age = u - rt
        self.badge(img, self.W / 2, y2, r * 1.35, result.get("icon", "point"), age, big=True)
        if age > 0.2:
            pulse = (age - 0.2) % 1.6 / 1.6
            rr = r * 1.35 + 10 + 70 * pulse
            d.ellipse((self.W / 2 - rr, y2 - rr, self.W / 2 + rr, y2 + rr), outline=self.accent + (int(150 * (1 - pulse)),), width=4)
        self.put(img, self.labels[-1], self.W / 2, y2 + r * 1.35 + 24, age - 0.2)

    def _timeline(self, img, u):
        n = len(self.items)
        years = [label(str(it.get("year", "")), 70 if self.wide else 66, "Black", self.accent + (255,)) for it in self.items]
        if self.wide:
            y = (self.top + self.bottom) / 2 - 20
            a, b = (self.W - 150, y), (150, y)
            xs = [self.W - 260 - i * (self.W - 520) / max(n - 1, 1) for i in range(n)] if n > 1 else [self.W / 2]
            pos = [(x, y) for x in xs]
        else:
            x = self.W * 0.78
            a, b = (x, self.top + 10), (x, self.bottom - 10)
            ys = [self.top + 90 + i * (self.bottom - self.top - 180) / max(n - 1, 1) for i in range(n)] if n > 1 else [(self.top + self.bottom) / 2]
            pos = [(x, y) for y in ys]
        self.line(img, a, b, film.ease((u - 0.1) / max(self.at[-1] + 0.4, 0.5)), 5)
        d = ImageDraw.Draw(img, "RGBA")
        for i, (x, y) in enumerate(pos):
            age = u - self.at[i]
            if age <= 0:
                continue
            s = back(age / 0.4)
            d.ellipse((x - 16 * s, y - 16 * s, x + 16 * s, y + 16 * s), fill=self.accent + (255,))
            d.ellipse((x - 7 * s, y - 7 * s, x + 7 * s, y + 7 * s), fill=DARK + (255,))
            if self.wide:
                self.put(img, years[i], x, y - 40 - years[i].height, age - 0.05)
                self.put(img, self.labels[i], x, y + 36, age - 0.18)
            else:
                self.put(img, years[i], x - 46, y - years[i].height + 8, age - 0.05, "right")
                self.put(img, self.labels[i], x - 46, y + 14, age - 0.18, "right")

    def _compare(self, img, u):
        mid = (self.top + self.bottom) / 2 - (70 if self.wide else 60)
        pos = [(self.W * 0.68, mid), (self.W * 0.32, mid)] if self.wide else [(self.W * 0.72, mid), (self.W * 0.28, mid)]
        r = 104 if self.wide else 96
        d = ImageDraw.Draw(img, "RGBA")
        a = int(200 * film.ease((u - 0.3) / 0.5))
        mx = self.W / 2
        d.line((mx, self.top + 40, mx, self.bottom - 40), fill=self.accent + (a // 2,), width=3)
        for i, (it, (x, y)) in enumerate(zip(self.items[:2], pos)):
            age = u - self.at[i]
            self.badge(img, x, y, r, it.get("icon", "point"), age)
            self.put(img, self.labels[i], x, y + r + 26, age - 0.15)
            if self.subs[i]:
                self.put(img, self.subs[i], x, y + r + 26 + (self.labels[i].height if self.labels[i] else 0) + 8, age - 0.25)

    def _count(self, img, u):
        it = self.items[0]
        n = max(1, min(int(it.get("count", 10)), 120))
        cols = 20 if self.wide else 10
        rows = math.ceil(n / cols)
        size = 54 if self.wide else 64
        gap = size * 1.35
        x0 = self.W / 2 + (min(n, cols) - 1) / 2 * gap
        y0 = self.top + 40
        span = max(self.seconds * 0.55, 0.8)
        for k in range(n):
            age = u - 0.25 - span * k / n
            if age <= 0:
                continue
            s = back(age / 0.35)
            sz = max(int(size * s), 2)
            ic = icon(it.get("icon", "point"), sz, film.GOLD if k % 7 == 0 else (235, 235, 235))
            x = x0 - (k % cols) * gap
            y = y0 + (k // cols) * gap
            img.alpha_composite(ic, (int(x - sz / 2), int(y - sz / 2)))
        self.put(img, self.labels[0], self.W / 2, y0 + rows * gap + 20, u - 0.25 - span * 0.6)

    def _focus(self, img, u):
        it = self.items[0]
        cx, cy = self.W / 2, (self.top + self.bottom) / 2 - (40 if self.wide else 80)
        r = 150 if self.wide else 170
        d = ImageDraw.Draw(img, "RGBA")
        for k in range(10):  # small lights circling the badge
            ang = u * 0.8 + k * math.tau / 10
            x, y = cx + math.cos(ang) * (r + 60), cy + math.sin(ang) * (r + 60) * 0.9
            a = int(160 * film.ease((u - 0.4) / 0.6))
            d.ellipse((x - 5, y - 5, x + 5, y + 5), fill=self.accent + (a,))
        self.badge(img, cx, cy, r, it.get("icon", "point"), u - self.at[0], big=True)
        self.put(img, self.labels[0], cx, cy + r + 40, u - self.at[0] - 0.2)
        if self.subs[0]:
            self.put(img, self.subs[0], cx, cy + r + 40 + (self.labels[0].height if self.labels[0] else 0) + 10, u - self.at[0] - 0.35)


def check(spec, where, notes):
    """Notes about an anim that cannot be drawn as written."""
    if not isinstance(spec, dict) or spec.get("kind") not in KINDS:
        notes.append(where + "anim needs a kind: " + ", ".join(KINDS))
        return False
    items = spec.get("items")
    if not isinstance(items, list) or not items:
        notes.append(where + "anim needs items")
        return False
    most = {"steps": 5, "mix": 4, "timeline": 5, "compare": 2, "count": 1, "focus": 1}[spec["kind"]]
    least = {"mix": 2, "compare": 2, "steps": 2, "timeline": 2}.get(spec["kind"], 1)
    if not least <= len(items) <= most:
        notes.append(where + "a %s anim takes %d to %d items" % (spec["kind"], least, most))
    for it in items:
        if not isinstance(it, dict):
            notes.append(where + "each anim item is an object")
            return False
        if spec["kind"] == "timeline":
            if not isinstance(it.get("year"), int):
                notes.append(where + "each timeline item needs a year (a number)")
        elif not known(str(it.get("icon", ""))):
            notes.append(where + "icon '%s' is not in the Tabler outline set" % it.get("icon"))
        if spec["kind"] == "count" and not isinstance(it.get("count"), int):
            notes.append(where + "a count anim needs a count (a number)")
    return True
