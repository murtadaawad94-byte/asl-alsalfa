"""Scene layouts, camera moves and effects.

Each template fills a Stage with objects and gives every moving thing a small
function of time. The functions are baked to ordinary keyframes, so a saved
.blend file opens in Blender as a normal, editable animation.
"""
import math
import random

import bpy
from mathutils import Vector

import objects as lib
from objects import empty, linear, pop


def ease(x):
    x = min(max(x, 0), 1)
    return x * x * (3 - 2 * x)


def out(x):
    x = min(max(x, 0), 1)
    return 1 - (1 - x) ** 3


class Stage:
    def __init__(self, spec, theme, index, seconds, models, font):
        self.spec, self.seconds, self.models, self.font = spec, seconds, models, font
        self.theme = lib.THEMES[theme]
        self.mats = lib.Materials(theme)
        self.bg = self.theme["bgs"][index % 2]
        self.other_bg = self.theme["bgs"][(index + 1) % 2]
        self.rng = random.Random(index * 97 + 5)
        self.tracks = []
        self.look, self.dist = Vector((0, 0, 1.35)), 9.0
        self.follow = None  # optional function(t) -> extra camera offset
        self._set()

    # -- building blocks -------------------------------------------------
    def _set(self):
        scene = bpy.context.scene
        # one seamless sheet: floor that curves up into a wall
        prof = [(-16, 0), (5, 0)]
        prof += [(5 + 5 * math.sin(a), 5 - 5 * math.cos(a)) for a in (math.radians(i * 7.5) for i in range(1, 13))]
        prof += [(10, 30)]
        mesh = bpy.data.meshes.new("backdrop")
        verts = [(x, y, z) for y, z in prof for x in (-40, 40)]
        mesh.from_pydata(verts, [], [(i * 2, i * 2 + 1, i * 2 + 3, i * 2 + 2) for i in range(len(prof) - 1)])
        for p in mesh.polygons:
            p.use_smooth = True
        mesh.materials.append(self.mats.get(self.bg))
        scene.collection.objects.link(bpy.data.objects.new("backdrop", mesh))

        world = bpy.data.worlds.new("world")
        scene.world = world
        world.use_nodes = True
        node = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
        sky = [0.55 * c + 0.45 for c in linear(self.bg)[:3]]
        dark = sum(linear(self.bg)[:3]) < 0.4
        node.inputs["Color"].default_value = (*sky, 1)
        node.inputs["Strength"].default_value = 0.5 if dark else 0.62
        self.dark = dark
        self.light("key", (-4.2, -5.5, 7.5), 620 if not dark else 800, 2.6, "#FFF1DC")
        self.light("rim", (4.5, 3.6, 5.5), 420 if not dark else 750, 2.0, "#FFFFFF" if not dark else self.theme["accent"])
        self.light("fill", (5, -6, 2.5), 110, 5, "#DDEBFF")

    def light(self, name, loc, power, size, color):
        data = bpy.data.lights.new(name, "AREA")
        data.energy, data.size, data.color = power, size, linear(color)[:3]
        ob = bpy.data.objects.new(name, data)
        ob.location = loc
        ob.rotation_euler = (Vector((0, 0, 1.2)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        bpy.context.scene.collection.objects.link(ob)

    def track(self, ob, fn):
        self.tracks.append((ob, fn))

    def kit(self):
        """A kit whose parts stay in place, for set pieces."""
        return lib.Kit(self.mats)

    def put(self, name, size, at, start=0.1, sway=0.4, drop=1.2, spin=0.0, phase=0.0):
        root, anims, dims = lib.build(name, self.mats, size, self.models)
        holder = empty()
        root.parent = holder
        for ob, fn in anims:
            self.track(ob, lambda t, f=fn: f(max(t - start, 0)))
        x, y, z = at

        def move(t):
            q = out((t - start) / .45)
            return {"loc": (x, y, z + drop * (1 - q) * (1 if t > start else 1)),
                    "rot": (0, 0, spin * t + sway * math.sin((t - start) * 1.1 + phase) + (1 - q) * 1.6),
                    "scale": pop(t, start, .5)}
        self.track(holder, move)
        return holder, dims

    def disc(self, z=1.75, r=1.95, y=3.0):
        """Big flat circle behind the subject."""
        k = self.kit()
        d = k.cyl(r, .12, (0, y, z), self.mats.get(self.other_bg), .04, lib.FRONT, seg=96)
        self.track(d, lambda t: {"scale": pop(t, -.1, .5)})

    def pedestal(self, x, y, r, h, color, start=0.0, seg=72):
        k = self.kit()
        p = k.cyl(r, h, (x, y, h / 2), self.mats.get(color, "gloss"), .06, seg=seg)
        self.track(p, lambda t: {"loc": (x, y, h / 2 - h * 1.1 * (1 - pop(t, start, .45)))})
        return p

    def drifters(self, n=7):
        """Small shapes floating around the subject for depth."""
        k = self.kit()
        for i in range(n):
            a = i / n * 2 * math.pi + .5
            base = Vector((1.75 * math.cos(a) + self.rng.uniform(-.1, .1), 1.2 + self.rng.uniform(-.6, 1.2),
                           1.9 + 2.0 * math.sin(a) * .9))
            base.z = max(base.z, .5)
            m = self.mats.get(["accent", "secondary", "primary"][i % 3], "gloss")
            if i % 3 == 0:
                ob = k.ring(.15, .055, base, m)
            elif i % 3 == 1:
                ob = k.ball(.13, base, m)
            else:
                ob = k.box((.22, .22, .22), base, m, .04)
            self.track(ob, lambda t, b=base.copy(), q=i: {
                "loc": (b.x, b.y, b.z + .13 * math.sin(t * 1.5 + q * 1.7)),
                "rot": (t * .8 + q, t * .6, q), "scale": pop(t, .25 + q * .05)})

    def text(self, body, loc, size, color, start):
        c = bpy.data.curves.new("label", "FONT")
        c.body = str(body)
        try:
            c.font = bpy.data.fonts.load(self.font, check_existing=True)
        except RuntimeError:
            pass
        c.align_x, c.size, c.extrude, c.bevel_depth = "CENTER", size, .05, .008
        c.materials.append(self.mats.get(color, "gloss"))
        ob = bpy.data.objects.new("label", c)
        ob.location = loc
        ob.rotation_euler = lib.FRONT
        bpy.context.scene.collection.objects.link(ob)
        self.track(ob, lambda t: {"scale": pop(t, start)})
        return ob

    # -- finishing -------------------------------------------------------
    def camera(self, move):
        scene = bpy.context.scene
        data = bpy.data.cameras.new("camera")
        data.lens, data.sensor_width = 50, 36
        data.shift_y = -0.07  # leaves room for captions under the subject
        cam = bpy.data.objects.new("camera", data)
        scene.collection.objects.link(cam)
        scene.camera = cam
        total = self.seconds

        def fly(t):
            p = ease(t / total) * .6 + (t / total) * .4
            az, height, zoom = 0.0, 1.3, 1.0
            if move == "push_in":
                zoom = 1.14 - .2 * p
            elif move == "pull_out":
                zoom, height = .84 + .24 * p, 1.1
            elif move == "orbit":
                az = math.radians(-26 + 50 * p)
            elif move == "crane_up":
                height, zoom = .1 + 2.4 * p, 1.02
            else:  # drift
                az, zoom = math.radians(-7 + 14 * p), 1.04 - .07 * p
            settle = 1 - out(t / .5)
            zoom += .16 * settle
            look = self.look + (Vector(self.follow(t)) if self.follow else Vector((0, 0, 0)))
            d = self.dist * zoom
            pos = look + Vector((d * math.sin(az), -d * math.cos(az), height))
            return {"loc": pos, "rot": (look - pos).to_track_quat("-Z", "Y").to_euler()}
        self.track(cam, fly)
        return cam

    def effect(self, name):
        if name != "none":
            EFFECTS[name](self)

    def bake(self, frames, fps):
        for ob, fn in self.tracks:
            rows = [fn(f / fps) for f in range(frames)]
            for key, path in (("loc", "location"), ("rot", "rotation_euler"), ("scale", "scale")):
                if key not in rows[0]:
                    continue
                vals = [tuple(r[key]) if hasattr(r[key], "__len__") else (r[key],) * 3 for r in rows]
                setattr(ob, path, vals[0])
                if all(max(abs(a - b) for a, b in zip(v, vals[0])) < 1e-5 for v in vals):
                    continue
                for f, v in enumerate(vals):
                    setattr(ob, path, v)
                    ob.keyframe_insert(path, frame=f + 1)


# -- templates ---------------------------------------------------------------
def hero(s):
    """One object on a pedestal."""
    s.disc()
    s.pedestal(0, 0, 1.15, .4, "primary" if not s.dark else "secondary")
    s.put(s.spec["objects"][0], 2.35, (0, 0, .42), .08)
    s.drifters()
    s.look, s.dist = Vector((0, 0, 1.5)), 8.5


def versus(s):
    """Two objects side by side. If `winner` is set, it grows and the other one sinks."""
    win, turn = s.spec.get("winner", -1), s.seconds * .5
    for i, (x, color) in enumerate([(-.9, "primary"), (.9, "accent")]):
        ped = s.pedestal(x, 0, .78, .5, color, i * .18)
        holder, _ = s.put(s.spec["objects"][i], 1.45, (x, 0, .52), .12 + i * .25, sway=.3, phase=i)
        if win in (0, 1):
            old_ped, old_obj = s.tracks[-1][1], s.tracks[-1][1]
            rise = .75 if i == win else -.42
            up = lambda t, r=rise: r * pop(t, turn, .5) if t > turn else 0
            base = next(fn for ob, fn in s.tracks if ob is ped)
            s.tracks = [(ob, fn) for ob, fn in s.tracks if ob is not ped and ob is not holder]
            ped.scale.z = 1
            s.track(ped, lambda t, b=base, u=up: {"loc": tuple(Vector(b(t)["loc"]) + Vector((0, 0, u(t) / 2))),
                                                  "scale": (1, 1, max(1 + u(t) / .5, .05))})
            grow = .16 if i == win else -.2

            def moved(t, b=old_obj, u=up, g=grow):
                v = b(t)
                q = min(max(u(t) / (.75 if g > 0 else -.42), 0), 1.1) if t > turn else 0
                return {"loc": (v["loc"][0], v["loc"][1], v["loc"][2] + u(t)), "rot": v["rot"], "scale": v["scale"] * (1 + g * q)}
            s.track(holder, moved)
    s.look, s.dist = Vector((0, 0, 1.45)), 10.2


def swarm(s):
    """One big object with many small copies falling around it."""
    name = s.spec["objects"][0]
    small = s.spec["objects"][1] if len(s.spec["objects"]) > 1 else name
    s.disc()
    s.put(name, 2.4, (0, 0, .02), .05)
    src, _, _ = lib.build(small, s.mats, .62, s.models)
    for i in range(22):
        ob = src if i == 0 else lib.copy_tree(src)
        a = s.rng.uniform(0, 2 * math.pi)
        r = s.rng.uniform(1.25, 2.6)
        x, y = r * math.cos(a), abs(r * math.sin(a)) * 1.1 - .5
        if y < 0 and abs(x) < 1.2:
            x = math.copysign(1.35, x)
        speed, off, w = s.rng.uniform(1.1, 2.0), s.rng.uniform(0, 7), s.rng.uniform(-2.5, 2.5)
        s.track(ob, lambda t, x=x, y=y, v=speed, o=off, w=w: {
            "loc": (x, y, 5.6 - ((t * v + o) % 7)), "rot": (t * w * .7, t * w * .4, t * w + o)})
    s.look, s.dist = Vector((0, 0, 1.35)), 8.7


def chart(s):
    """Bars that grow one after another, with the value on top."""
    vals = s.spec["values"]
    labels = s.spec.get("value_labels") or [str(v) for v in vals]
    n, top = len(vals), max(max(vals), 1e-6)
    width = min(.92, 3.0 / n)
    gap = width * 1.16
    step = s.seconds * .75 / n
    beats = s.spec.get("beats") or [.2 + i * step for i in range(n)]  # when the voice says each number
    best = vals.index(max(vals))
    k = s.kit()
    for i, v in enumerate(vals):
        h = .3 + 2.1 * v / top
        x = (i - (n - 1) / 2) * gap
        color = "accent" if i == best else "primary" if not s.dark else "secondary"
        start = beats[i]
        bar = k.box((width, width, h), (x, 0, h / 2), s.mats.get(color, "gloss"), .07)
        s.track(bar, lambda t, x=x, h=h, b=start: (lambda q: {"loc": (x, 0, h / 2 * q), "scale": (1, 1, q)})(pop(t, b, .5)))
        ink = "dark" if not s.dark else "secondary"
        s.text(labels[i], (x, 0, h + .3), min(.5, width * 1.75 / max(len(labels[i]), 2)), ink, start + .3)
    if s.spec["objects"]:
        s.put(s.spec["objects"][0], .95, (-.75, -1.5, 0), min(beats[-1] + .6, s.seconds - .8), sway=.5)
    s.look, s.dist = Vector((0, 0, 1.6)), 9.6


def steps(s):
    """A ball hops up a staircase; each step has its own object."""
    objs = s.spec["objects"]
    n = len(objs)
    hop = (s.seconds - .5) / n
    pos = [Vector(((-.45 if i % 2 == 0 else .45), i * 1.0, i * 1.15)) for i in range(n)]
    for i, p in enumerate(pos):
        h = p.z + .4
        k = s.kit()
        b = k.box((2.3, 1.05, h), (p.x, p.y, h / 2), s.mats.get(["primary", "accent", "secondary"][i % 3], "gloss"), .08)
        s.track(b, lambda t, p=p, h=h, a=i * .1: {"loc": (p.x, p.y, h / 2 - (h + .2) * (1 - pop(t, a, .45)))})
        side = .48 if i % 2 == 0 else -.48
        s.put(objs[i], 1.1, (p.x + side, p.y, h), .15 + i * hop + (.3 if i else 0), sway=.35, drop=.6)
    k = s.kit()
    ball = k.ball(.26, (0, 0, 0), s.mats.get("gold", "gloss"))
    spot = [Vector((p.x - (.6 if i % 2 == 0 else -.6), p.y - .15, p.z + .4 + .26)) for i, p in enumerate(pos)]

    def roll(t):
        i = min(int(t / hop), n - 1)
        q = min((t - i * hop) / .42, 1)
        a = spot[i - 1] if i else spot[0] + Vector((-1.2, -1.2, 2))
        p = a.lerp(spot[i], ease(q))
        arc = 4 * q * (1 - q) * .75
        idle = 0 if q < 1 else .12 * abs(math.sin((t - i * hop - .42) * 5))
        sq = 1 - .25 * max(0, 1 - abs(q - 1) * 9) if q < 1 else 1
        return {"loc": p + Vector((0, 0, arc + idle)), "scale": (1 + (1 - sq) * .5, 1 + (1 - sq) * .5, sq)}
    s.track(ball, roll)

    def follow(t):
        i = min(int(t / hop), n - 1)
        q = ease((t - i * hop) / .7)
        a, b = pos[max(i - 1, 0)], pos[i]
        return a.lerp(b, q) * 1.0
    s.follow = follow
    s.look, s.dist = Vector((0, 0, 1.05)), 8.8


def count(s):
    """The same object appears once, twice, three times... with the number on top. For counting lessons."""
    n = min(max(int(s.spec.get("count") or 3), 1), 10)
    beats = s.spec.get("beats") or [.3 + i * (s.seconds - 1.2) / n for i in range(n)]
    cols = 1 if n == 1 else 2 if n in (2, 4) else 3
    rows = math.ceil(n / cols)
    size = min(1.15, 3.0 / cols, 2.7 / rows)
    gap = size * 1.12
    for i in range(n):
        r, c = divmod(i, cols)
        wide = min(cols, n - r * cols)
        x, z = (c - (wide - 1) / 2) * gap, (rows - 1 - r) * gap * 1.04 + .06
        y = (rows - 1 - r) * .5
        if z > .1:
            shelf = s.kit().box((wide * gap + .25 if c == 0 else .01, .9, .07), (0, y, z - .05), s.mats.get("secondary", "gloss"), .03)
            s.track(shelf, lambda t: {"scale": pop(t, 0, .4)})
        s.put(s.spec["objects"][0], size, (x, y, z), beats[i], sway=.25, drop=.5, phase=i)
    for i in range(n):
        end = beats[i + 1] if i + 1 < n else 1e9
        num = s.text(str(i + 1), (0, .2, rows * gap * 1.04 + .25), .95, "accent", beats[i])
        s.tracks.pop()
        s.track(num, lambda t, a=beats[i], b=end: {"scale": pop(t, a, .3) if t < b else .0001})
    s.look, s.dist = Vector((0, 0, 1.5)), 9.2


def reveal(s):
    """A box opens and the object rises out of it."""
    s.disc(2.0)
    m, k, open_at = s.mats, s.kit(), min(.9, s.seconds * .28)
    base = empty()
    wall, band = m.get("primary" if not s.dark else "secondary", "gloss"), m.get("accent", "gloss")
    for x, y, sx, sy in [(0, -.72, 1.6, .1), (0, .72, 1.6, .1), (-.75, 0, .1, 1.5), (.75, 0, .1, 1.5)]:
        k.box((sx, sy, 1.1), (x, y, .56), wall, .03, parent=base)
    k.box((1.5, 1.5, .1), (0, 0, .06), wall, .02, parent=base)
    k.box((.32, .06, 1.12), (0, -.77, .56), band, .02, parent=base)
    s.track(base, lambda t: {"rot": (0, 0, .28 + (.05 * math.sin(t * 38) * ease(t / open_at) if t < open_at else 0)),
                             "scale": (pop(t, -.1, .4),) * 2 + (pop(t, -.1, .4) * (1 - .12 * ease(t / open_at) if t < open_at else 1),)})
    lid = empty()
    k.box((1.74, 1.74, .26), (0, 0, 0), wall, .04, parent=lid)
    k.box((.32, 1.78, .28), (0, 0, 0), band, .02, parent=lid)
    for x in (-1, 1):
        k.ring(.24, .08, (x * .26, 0, .3), band, (math.radians(90), math.radians(x * 25), 0), parent=lid)

    def fly(t):
        q = max(t - open_at, 0)
        shake = .05 * math.sin(t * 38) * ease(t / open_at) if t < open_at else 0
        return {"loc": (1.6 * q, .9 * q, 1.2 + 5.4 * q - 4.2 * q * q if q < 1.9 else -3), "rot": (q * 3.2, q * 2.2, .28 + shake),
                "scale": pop(t, -.1, .4)}
    s.track(lid, fly)
    root, anims, _ = lib.build(s.spec["objects"][0], m, 1.95, s.models)
    holder = empty()
    root.parent = holder
    for ob, fn in anims:
        s.track(ob, lambda t, f=fn: f(max(t - open_at, 0)))
    s.track(holder, lambda t: {"loc": (0, 0, .2 + 1.15 * pop(t, open_at + .05, .6) + .06 * math.sin(t * 2)),
                               "rot": (0, 0, .4 * math.sin((t - open_at) * 1.2) + 3.5 * (1 - out((t - open_at) / .8))),
                               "scale": max(out((t - open_at) / .45), .0001)})
    s.burst_at = open_at
    s.look, s.dist = Vector((0, 0, 1.65)), 9.0


TEMPLATES = {f.__name__: f for f in (hero, versus, swarm, chart, steps, reveal, count)}


# -- effects -----------------------------------------------------------------
def confetti(s):
    k = s.kit()
    t0 = getattr(s, "burst_at", .25)
    mesh = {}
    origin = Vector((0, .2, 1.3)) + (s.look - Vector((0, 0, 1.5)))
    for i in range(110):
        c = ["accent", "primary", "secondary", "gold", "green"][i % 5]
        if c not in mesh:
            mesh[c] = k.box((.11, .07, .012), (0, 0, -9), s.mats.get(c, "gloss"), 0)
            ob = mesh[c]
        else:
            ob = mesh[c].copy()
            bpy.context.scene.collection.objects.link(ob)
        a, up = s.rng.uniform(0, 2 * math.pi), s.rng.uniform(3.4, 7.2)
        out_v = s.rng.uniform(.4, 2.0)
        v = Vector((out_v * math.cos(a), out_v * math.sin(a), up))
        w = [s.rng.uniform(-9, 9) for _ in range(3)]

        def fall(t, v=v, w=w, p=s.rng.uniform(0, 6)):
            q = t - t0
            if q <= 0:
                return {"loc": (0, 0, -9), "rot": (0, 0, 0)}
            drag = (1 - math.exp(-1.6 * q)) / 1.6
            z = origin.z + v.z * drag - .85 * q * q / (1 + .35 * q)
            x, y = origin.x + v.x * drag * 1.5 + .12 * math.sin(q * 4 + p), origin.y + v.y * drag * 1.5
            return {"loc": (x, y, max(z, .02)), "rot": tuple(n * q + p for n in w) if z > .02 else (0, 0, p)}
        s.track(ob, fall)


def sparkles(s):
    k = s.kit()
    first = None
    for i in range(26):
        if first is None:
            first = ob = lib.star_shape(k, .12, (0, 0, 0), s.mats.get("#FFF2B8", "emit", 3.5), .04, 0)
        else:
            ob = first.copy()
            bpy.context.scene.collection.objects.link(ob)
        a, r = s.rng.uniform(0, 2 * math.pi), s.rng.uniform(1.2, 2.1)
        p = Vector((r * math.cos(a), s.rng.uniform(1.0, 2.6), s.rng.uniform(.4, 4.4)))
        s.track(ob, lambda t, p=p, o=s.rng.uniform(0, 2), q=s.rng.uniform(1.1, 1.9): {
            "loc": (p.x, p.y, p.z + .25 * ((t + o) % q) / q) if not s.follow else tuple(p + Vector(s.follow(t)) + Vector((0, 0, .2 * ((t + o) % q)))),
            "rot": (0, t + o, 0), "scale": max(math.sin(math.pi * ((t + o) % q) / q) ** 2, .0001)})


def rings(s):
    k = s.kit()
    for i in range(3):
        r = k.ring(1, .035, (0, 0, .05), s.mats.get("secondary", "gloss"))
        s.track(r, lambda t, o=i * .35: (lambda q: {"scale": (.6 + 2.6 * out(q),) * 2 + (max(1 - q, .0001),)})(
            min(max((t - .3 - o) / 1.1, 0), 1)))


def bubbles(s):
    k = s.kit()
    for i in range(18):
        a, r = s.rng.uniform(0, 2 * math.pi), s.rng.uniform(1.25, 2.3)
        size, v, o = s.rng.uniform(.06, .2), s.rng.uniform(.35, .8), s.rng.uniform(0, 5)
        b = k.ball(size, (0, 0, 0), s.mats.get(["secondary", "accent", "primary"][i % 3], "gloss"))
        s.track(b, lambda t, x=r * math.cos(a), y=abs(r * math.sin(a)) - .4, v=v, o=o: {
            "loc": (x + .1 * math.sin(t * 2 + o), y, (t * v + o) % 5),
            "scale": max(math.sin(math.pi * ((t * v + o) % 5) / 5), .0001)})


EFFECTS = {f.__name__: f for f in (confetti, sparkles, rings, bubbles)}
CAMERAS = ("push_in", "pull_out", "orbit", "crane_up", "drift")
