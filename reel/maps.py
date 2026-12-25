"""Animated maps: a dark documentary map, places that light up, and a route that draws itself.

    "map": {"places": [{"name": "جنوة", "lat": 44.41, "lon": 8.93}, {"name": "سان فرانسيسكو", "lat": 37.77, "lon": -122.42}],
            "route": true}
Land, borders, rivers and lakes are Natural Earth 1:50m (public domain).
"""
import json
import math
import os
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import project as P
from . import text as T

SEA, SEA2 = (7, 17, 25), (13, 33, 46)
LAND, EDGE, COAST = (74, 72, 62), (98, 96, 84), (150, 142, 116)
RIVER, GOLD = (78, 170, 210), (236, 186, 82)


@lru_cache(maxsize=1)
def world():
    with open(os.path.join(P.ROOT, "assets", "geo", "world.json"), encoding="utf-8") as f:
        return json.load(f)


class Map:
    """Renders the base map once; frame(u) draws the moving parts on top."""

    def __init__(self, spec, size, seconds):
        self.W, self.H = size
        self.seconds = seconds
        self.places = [p for p in spec.get("places", []) if "lat" in p and "lon" in p]
        if not self.places:
            raise P.Problem("a map needs at least one place with lat and lon")
        self.route = bool(spec.get("route", len(self.places) > 1)) and len(self.places) > 1
        lats = [p["lat"] for p in self.places]
        lons = [p["lon"] for p in self.places]
        self.lat0, self.lon0 = (min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2
        self.c = math.cos(math.radians(self.lat0))
        span_x = max((max(lons) - min(lons)) * self.c, 1e-6)
        span_y = max(max(lats) - min(lats), 1e-6)
        least = float(spec.get("span", 9 if len(self.places) == 1 else 4))  # degrees shown at least
        # pixels per degree, so that every place fits with room for labels
        self.k = min(self.W * 0.62 / max(span_x, least * 0.56), self.H * (0.42 if self.W > self.H else 0.5) / max(span_y, least))
        self.Z = 1.5  # the base map is bigger than the frame, for the camera to move in
        self.base = self._draw_base()
        self.labels = [np.asarray(T.render(p["name"], "Black", 58, shadow=(0, 0, 0, 230), blur=8, offset=(0, 3), stroke=3,
                                           stroke_fill=(8, 18, 24, 255))) for p in self.places]

    def xy(self, lat, lon, z=1.0):
        """Position on the base map."""
        x = (lon - self.lon0) * self.c * self.k * self.Z + self.W * self.Z / 2
        y = -(lat - self.lat0) * self.k * self.Z + self.H * self.Z / 2 + self.H * self.Z * (0.09 if self.W > self.H else 0.03)
        return x, y

    def _draw_base(self):
        s = 2  # drawn twice as big, then made smaller: smooth edges
        W, H = int(self.W * self.Z), int(self.H * self.Z)
        img = Image.new("RGB", (W * s, H * s), SEA)
        # sea: soft light in the middle
        yy, xx = np.mgrid[0:H, 0:W]
        r = np.sqrt(((xx - W / 2) / W) ** 2 + ((yy - H / 2) / H) ** 2)
        glow = np.clip(1 - r * 1.6, 0, 1)[..., None]
        sea = (np.array(SEA) * (1 - glow) + np.array(SEA2) * glow).astype(np.uint8)
        img = Image.fromarray(sea).resize((W * s, H * s), Image.BILINEAR)
        d = ImageDraw.Draw(img)

        def pts(ring):
            out = []
            for lon, lat in ring:
                x, y = self.xy(lat, lon)
                out.append((x * s, y * s))
            return out

        def visible(ring):
            xs = [p[0] for p in ring]
            ys = [p[1] for p in ring]
            return max(xs) > -50 and min(xs) < W * s + 50 and max(ys) > -50 and min(ys) < H * s + 50

        geo = world()
        # graticule, every 5 degrees: the quiet grid of an atlas
        grid = Image.new("L", img.size, 0)
        g = ImageDraw.Draw(grid)
        for lon in range(-180, 181, 5):
            line = pts([(lon, lat) for lat in range(-85, 86, 5)])
            g.line(line, fill=26, width=s)
        for lat in range(-85, 86, 5):
            line = pts([(lon, lat) for lon in range(-180, 181, 5)])
            g.line(line, fill=26, width=s)
        img.paste((120, 150, 160), mask=grid)
        rings = [r for r in (pts(r) for r in geo["land"]) if len(r) > 2 and visible(r)]
        # a soft dark halo along the coasts first, then the land, then thin borders between countries
        halo = Image.new("L", img.size, 0)
        hd = ImageDraw.Draw(halo)
        for ring in rings:
            hd.line(ring + [ring[0]], fill=255, width=14 * s)
        img.paste((4, 10, 15), mask=halo.filter(ImageFilter.GaussianBlur(10 * s)).point(lambda v: v * 6 // 10))
        for ring in rings:
            d.polygon(ring, fill=LAND)
        for line in (pts(b) for b in geo.get("borders", [])):
            if len(line) > 1 and visible(line):
                d.line(line, fill=EDGE, width=s)
        for ring in rings:
            d.line(ring + [ring[0]], fill=COAST, width=2 * s)
        for ring in (pts(r) for r in geo["lakes"]):
            if len(ring) > 2 and visible(ring):
                d.polygon(ring, fill=SEA2)
        for line in (pts(r) for r in geo["rivers"]):
            if len(line) > 1 and visible(line):
                d.line(line, fill=RIVER, width=3 * s, joint="curve")
        img = img.resize((W, H), Image.LANCZOS)
        # light texture, like paper under glass
        noise = np.random.default_rng(7).normal(0, 3.2, (H, W, 1))
        arr = np.clip(np.asarray(img, np.float32) + noise, 0, 255).astype(np.uint8)
        return arr

    def _curve(self, a, b, n=90):
        (x1, y1), (x2, y2) = a, b
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        dx, dy = x2 - x1, y2 - y1
        bend = 0.22
        cx, cy = mx + dy * bend, my - dx * bend  # bows to one side, like a flight path
        if cy > my:
            cx, cy = mx - dy * bend, my + dx * bend
        t = np.linspace(0, 1, n)[:, None]
        p = (1 - t) ** 2 * np.array([x1, y1]) + 2 * (1 - t) * t * np.array([cx, cy]) + t ** 2 * np.array([x2, y2])
        return p

    def camera(self, u):
        """Affine matrix from the base map to the frame at time u (seconds)."""
        x = min(max(u / max(self.seconds, 0.1), 0), 1)
        e = x * x * (3 - 2 * x)
        zoom = (1 / self.Z) * (1.0 + (0.12 if self.route else 0.28) * e)
        tx, ty = self.xy(self.lat0, self.lon0)
        if not self.route:
            tx, ty = self.xy(self.places[0]["lat"], self.places[0]["lon"])
        return np.float32([[zoom, 0, self.W / 2 - tx * zoom], [0, zoom, self.H / 2 - ty * zoom]])

    def frame(self, u):
        import cv2
        m = self.camera(u)
        out = cv2.warpAffine(self.base, m, (self.W, self.H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        img = Image.fromarray(out)
        d = ImageDraw.Draw(img, "RGBA")
        z = m[0, 0]

        def screen(p):
            return p[0] * z + m[0, 2], p[1] * z + m[1, 2]

        spots = [screen(self.xy(p["lat"], p["lon"])) for p in self.places]
        start, end = 0.12 * self.seconds, 0.72 * self.seconds
        x = min(max((u - start) / max(end - start, 0.1), 0), 1)
        drawn = x * x * (3 - 2 * x)  # share of the route drawn so far
        legs = len(spots) - 1
        reached = [0.0] + [(i + 1) / legs for i in range(legs)] if self.route else [0.0]
        if self.route:
            for i in range(legs):
                part = min(max((drawn - i / legs) * legs, 0), 1)
                if part <= 0:
                    continue
                curve = self._curve(spots[i], spots[i + 1])
                k = max(int(len(curve) * part), 2)
                line = [tuple(p) for p in curve[:k]]
                for w, a in ((22, 28), (12, 60), (6, 255)):  # glow, then the line itself
                    d.line(line, fill=GOLD + (a,), width=w, joint="curve")
                hx, hy = line[-1]
                if part < 1:
                    d.ellipse((hx - 11, hy - 11, hx + 11, hy + 11), fill=(255, 240, 200, 255))
        for i, ((sx, sy), place) in enumerate(zip(spots, self.places)):
            at = start + reached[min(i, len(reached) - 1)] * (end - start) if self.route else 0.25
            if u < at - 0.05:
                continue
            age = u - at
            pop = min(age / 0.3, 1)
            r = 13 * (0.6 + 0.4 * pop)
            ring = (age % 1.6) / 1.6
            d.ellipse((sx - 13 - 46 * ring, sy - 13 - 46 * ring, sx + 13 + 46 * ring, sy + 13 + 46 * ring),
                      outline=GOLD + (int(200 * (1 - ring)),), width=4)
            d.ellipse((sx - r - 6, sy - r - 6, sx + r + 6, sy + r + 6), fill=(0, 0, 0, 90))
            d.ellipse((sx - r, sy - r, sx + r, sy + r), fill=GOLD + (255,))
            label = self.labels[i]
            alpha = min(age / 0.35, 1)
            if alpha < 1:
                label = label.copy()
                label[..., 3] = (label[..., 3] * alpha).astype(np.uint8)
            lh, lw = label.shape[:2]
            lx = int(sx - lw / 2)
            ly = int(sy - lh - 30) if sy > self.H * 0.3 else int(sy + 30)
            lx = min(max(lx, 30), self.W - lw - 30)
            tag = Image.fromarray(label)
            img.paste(tag, (lx, ly), tag)
        return np.asarray(img.convert("RGB"))
