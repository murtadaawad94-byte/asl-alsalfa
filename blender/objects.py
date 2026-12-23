"""3D object library. Every object is built from simple shapes in code, so there
is nothing to download and nothing to license.

Add your own: put a .glb, .gltf, .obj, .fbx or .blend file in assets/models and
use its file name (without the extension) as the object name in storyboard.json.
"""
import math
import os

import bmesh
import bpy
from mathutils import Vector

THEMES = {
    # bgs alternate from scene to scene so that every cut is visible
    "saffron": dict(bgs=["#F0A51E", "#F7DDA6"], primary="#0E6073", secondary="#FFF6E6",
                    accent="#E2442F", dark="#1C2A33"),
    "night": dict(bgs=["#14323A", "#1D4A50"], primary="#F4B63F", secondary="#EDF3EC",
                  accent="#FF6B4A", dark="#0B171B"),
    "coral": dict(bgs=["#EF6A57", "#F9C9A8"], primary="#21406B", secondary="#FFF1E3",
                  accent="#FFC93C", dark="#1B2440"),
    "mint": dict(bgs=["#8FD0BA", "#D8EFE0"], primary="#EE5D49", secondary="#FFFFFF",
                 accent="#2B4C7E", dark="#1E2D2F"),
    "sky": dict(bgs=["#5FAEE6", "#CBE6F7"], primary="#FFCB2E", secondary="#FFFFFF",
                accent="#E83F60", dark="#1B2A41"),
    "clinic": dict(bgs=["#7CC4C8", "#E4F3F1"], primary="#1F6F8B", secondary="#FFFFFF",
                   accent="#FF7F6B", dark="#17323D"),
    "playroom": dict(bgs=["#FFC93D", "#8ED4F5"], primary="#E8485C", secondary="#FFFFFF",
                     accent="#3E7BD6", dark="#2A2550"),
}


def linear(hex_color):
    h = hex_color.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return (*out, 1.0)


class Materials:
    def __init__(self, theme):
        self.colors = {k: v for k, v in THEMES[theme].items() if k != "bgs"}
        self.colors.update(gold="#F5B301", steel="#C9D1D6", green="#3FA66B", brown="#8A5A3B",
                           tea="#8A1F02", red="#D93A2B", white="#FFFFFF", black="#15191C")
        self.cache = {}

    def get(self, color, kind="matte", strength=4.0):
        key = (color, kind, strength)
        if key in self.cache:
            return self.cache[key]
        rgba = linear(self.colors.get(color, color))
        mat = bpy.data.materials.new("_".join(map(str, key)))
        mat.use_nodes = True
        node = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")

        def put(name, value):
            if name in node.inputs:
                node.inputs[name].default_value = value

        put("Base Color", rgba)
        put("Roughness", {"matte": 0.55, "gloss": 0.18, "metal": 0.25, "glass": 0.04}.get(kind, 0.5))
        if kind == "metal":
            put("Metallic", 0.85)
        elif kind == "gloss":
            put("Coat Weight", 0.5)
        elif kind == "emit":
            put("Emission Color", rgba)
            put("Emission Strength", strength)
        elif kind == "glass":
            put("Alpha", strength if strength < 1 else 0.28)
            if hasattr(mat, "surface_render_method"):
                mat.surface_render_method = "BLENDED"
        self.cache[key] = mat
        return mat


class Kit:
    """Collects the parts of one object and lets them animate themselves."""

    def __init__(self, mats):
        self.m = mats
        self.parts = []
        self.anims = []  # (blender object, function(t) -> {"loc","rot","scale"})

    # -- helpers ---------------------------------------------------------
    def _add(self, bm, mat, loc, rot, bevel=0.0, segments=4, parent=None, smooth=True):
        mesh = bpy.data.meshes.new("part")
        bm.normal_update()
        bm.to_mesh(mesh)
        bm.free()
        for p in mesh.polygons:
            p.use_smooth = smooth
        mesh.materials.append(mat)
        ob = bpy.data.objects.new("part", mesh)
        bpy.context.scene.collection.objects.link(ob)
        ob.location = loc
        ob.rotation_euler = rot
        if bevel:
            mod = ob.modifiers.new("bevel", "BEVEL")
            mod.width = bevel
            mod.segments = segments
            mod.limit_method = "ANGLE"
            mod.angle_limit = math.radians(45)
            mod.harden_normals = True
        ob.parent = parent
        if parent is None:
            self.parts.append(ob)
        return ob

    def box(self, size, loc, mat, bevel=0.05, rot=(0, 0, 0), parent=None):
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1)
        bmesh.ops.scale(bm, vec=size, verts=bm.verts)
        return self._add(bm, mat, loc, rot, min(bevel, min(size) * 0.49), parent=parent)

    def cone(self, r1, r2, h, loc, mat, bevel=0.03, rot=(0, 0, 0), seg=64, parent=None):
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r1, radius2=r2, depth=h)
        return self._add(bm, mat, loc, rot, bevel, parent=parent)

    def cyl(self, r, h, loc, mat, bevel=0.03, rot=(0, 0, 0), seg=64, parent=None):
        return self.cone(r, r, h, loc, mat, bevel, rot, seg, parent)

    def ball(self, r, loc, mat, scale=(1, 1, 1), parent=None):
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=40, v_segments=24, radius=r)
        bmesh.ops.scale(bm, vec=scale, verts=bm.verts)
        return self._add(bm, mat, loc, (0, 0, 0), parent=parent)

    def ring(self, big, small, loc, mat, rot=(0, 0, 0), arc=1.0, parent=None):
        bm = bmesh.new()
        n, m = 56, 16
        steps = n if arc >= 1 else n + 1
        rows = []
        for i in range(steps):
            a = 2 * math.pi * arc * i / n
            rows.append([bm.verts.new(((big + small * math.cos(b)) * math.cos(a),
                                       (big + small * math.cos(b)) * math.sin(a),
                                       small * math.sin(b)))
                         for b in (2 * math.pi * j / m for j in range(m))])
        for i in range(n):
            a, b = rows[i], rows[(i + 1) % len(rows)]
            for j in range(m):
                bm.faces.new((a[j], b[j], b[(j + 1) % m], a[(j + 1) % m]))
        if arc < 1:
            bm.faces.new(rows[0])
            bm.faces.new(list(reversed(rows[-1])))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        return self._add(bm, mat, loc, rot, parent=parent)

    def prism(self, points, depth, loc, mat, bevel=0.06, rot=(0, 0, 0), parent=None):
        """Flat outline in the XZ plane, pushed out along Y."""
        bm = bmesh.new()
        front = [bm.verts.new((x, -depth / 2, z)) for x, z in points]
        back = [bm.verts.new((x, depth / 2, z)) for x, z in points]
        n = len(points)
        bm.faces.new(front)
        bm.faces.new(list(reversed(back)))
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((front[j], front[i], back[i], back[j]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        return self._add(bm, mat, loc, rot, bevel, 3, parent=parent)

    def lathe(self, profile, loc, mat, seg=64, parent=None):
        """Spin a list of (radius, height) points around the vertical axis."""
        pts = []
        p = [profile[0]] + list(profile) + [profile[-1]]
        for i in range(1, len(p) - 2):
            for s in range(6):
                t = s / 6
                pts.append(tuple(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t
                                        + (3 * b - a - 3 * c + d) * t ** 3)
                                 for a, b, c, d in zip(p[i - 1], p[i], p[i + 1], p[i + 2])))
        pts.append(profile[-1])
        bm = bmesh.new()
        rows = [[bm.verts.new((max(r, 0.0005) * math.cos(a), max(r, 0.0005) * math.sin(a), z))
                 for a in (2 * math.pi * i / seg for i in range(seg))] for r, z in pts]
        for a, b in zip(rows, rows[1:]):
            for i in range(seg):
                j = (i + 1) % seg
                bm.faces.new((a[i], a[j], b[j], b[i]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        return self._add(bm, mat, loc, (0, 0, 0), parent=parent)


FRONT = (math.radians(90), 0, 0)  # turns a cylinder or ring to face the camera


def pop(t, start, dur=0.35):
    """0 to 1 with a small overshoot."""
    x = min(max((t - start) / dur, 0), 1) - 1
    return max(1 + 2.7 * x ** 3 + 1.7 * x ** 2, 0.0001)


# -- objects (they all face the camera, which looks along +Y) ---------------
def phone(k):
    g = k.m.get
    k.box((1.1, .14, 2.1), (0, 0, 1.05), g("dark", "gloss"), .13)
    k.box((.98, .03, 1.96), (0, -.07, 1.05), g("secondary"), .1)
    k.box((.3, .02, .07), (0, -.095, 1.93), g("dark"), .03)
    cols = ["primary", "accent", "gold", "green"]
    for r in range(3):
        for c in range(3):
            k.box((.21, .05, .21), (-.29 + c * .29, -.1, .42 + r * .3), g(cols[(r + c * 2) % 4], "gloss"), .05)
    for i, (x, z) in enumerate([(.1, 1.55), (-.08, 1.25)]):
        b = k.box((.8, .07, .2), (x, -.2, z), g(["accent", "primary"][i], "gloss"), .07)
        k.anims.append((b, lambda t, s=.55 + i * .35: {"scale": pop(t, s)}))


def laptop(k):
    g = k.m.get
    k.box((2.3, 1.5, .1), (0, 0, .05), g("steel", "metal"), .05)
    k.box((2.0, .75, .03), (0, .22, .11), g("dark"), .02)
    k.box((.6, .36, .02), (0, -.45, .105), g("white"), .02)
    tilt = (math.radians(-12), 0, 0)
    k.box((2.3, .08, 1.55), (0, .9, .85), g("steel", "metal"), .05, tilt)
    k.box((2.12, .03, 1.37), (0, .85, .86), g("dark", "gloss"), .03, tilt)
    for i, w in enumerate([1.3, .9, 1.5, .7]):
        bar = k.box((w, .03, .1), (-.95 + w / 2, .80 + (3 - i) * .045 - .06, 1.3 - i * .24),
                    g(["primary", "gold", "accent", "green"][i], "emit", 1.0), .03, tilt)
        k.anims.append((bar, lambda t, s=.5 + i * .18: {"scale": (pop(t, s), 1, 1)}))


def coins(k):
    g = k.m.get
    order = 0
    for x, y, n in [(-.55, .1, 3), (.5, .2, 6), (0, -.5, 4)]:
        for i in range(n):
            c = k.cyl(.46, .13, (x, y, .065 + i * .14), g("gold", "metal"), .03)
            k.ring(.33, .025, (0, 0, .066), g("gold", "metal"), parent=c)
            k.anims.append((c, lambda t, s=.12 + order * .05: {"scale": pop(t, s, .25)}))
            order += 1


def coin(k):
    g = k.m.get
    k.cyl(1, .22, (0, 0, 1), g("gold", "metal"), .05, FRONT)
    k.ring(.8, .05, (0, -.11, 1), g("gold", "metal"), FRONT)
    star_shape(k, .48, (0, -.13, 1), g("gold", "metal"), .08)


def clock(k):
    g = k.m.get
    k.cyl(1, .35, (0, 0, 1.1), g("primary", "gloss"), .08, FRONT)
    k.cyl(.84, .06, (0, -.18, 1.1), g("secondary"), .02, FRONT)
    for i in range(12):
        a = math.radians(i * 30)
        big = i % 3 == 0
        k.box((.06 if big else .035, .03, .16 if big else .09),
              (.68 * math.sin(a), -.22, 1.1 + .68 * math.cos(a)), g("dark"), .01, (0, a, 0))
    for length, width, speed, color in [(.42, .08, .5, "dark"), (.6, .055, 6, "accent")]:
        pivot = k.ball(.07, (0, -.25, 1.1), g(color))
        k.box((width, .04, length), (0, 0, length / 2), g(color, "gloss"), .015, parent=pivot)
        k.anims.append((pivot, lambda t, s=speed: {"rot": (0, t * s, 0)}))
    for x in (-.6, .6):
        k.ball(.26, (x, 0, 2.12), g("accent", "gloss"), (1, .8, .75))
        k.cyl(.08, .4, (x, 0, .12), g("dark"), .03, (0, math.radians(20 if x < 0 else -20), 0))


def bulb(k):
    g = k.m.get
    k.lathe([(.3, .62), (.34, .75), (.52, 1.05), (.72, 1.45), (.7, 1.85), (.45, 2.18), (0, 2.3)],
            (0, 0, 0), g("#FFD95A", "emit", 1.6))
    for i in range(4):
        k.ring(.3 - i * .015, .06, (0, 0, .55 - i * .12), g("steel", "metal"))
    k.cyl(.27, .5, (0, 0, .36), g("steel", "metal"), .05)
    k.cone(.1, .2, .12, (0, 0, .08), g("dark"), .02)
    for i in range(7):
        a = math.radians(-105 + i * 35)
        ray = k.box((.09, .09, .34), (1.12 * math.sin(a), 0, 1.6 + 1.12 * math.cos(a)),
                    g("accent", "gloss"), .04, (0, a, 0))
        k.anims.append((ray, lambda t, s=.5 + i * .06: {"scale": pop(t, s) * (1 + .12 * math.sin(t * 6))}))


def rocket(k):
    g = k.m.get
    k.lathe([(.28, .35), (.46, .7), (.52, 1.2), (.44, 1.75), (.25, 2.15), (0, 2.4)], (0, 0, 0), g("secondary", "gloss"))
    k.lathe([(.36, 1.93), (.27, 2.15), (.14, 2.32), (0, 2.43)], (0, 0, 0), g("accent", "gloss"))
    k.ring(.22, .06, (0, -.48, 1.35), g("dark", "gloss"), FRONT)
    k.ball(.21, (0, -.43, 1.35), g("primary", "gloss"), (1, .5, 1))
    for i in range(3):
        a = math.radians(-90 + i * 120)
        k.prism([(0, 0), (.42, -.35), (.42, .05), (0, .6)], .09,
                (.4 * math.cos(a), .4 * math.sin(a), .5), g("accent", "gloss"), .03, (0, 0, a))
    k.cone(.3, .24, .16, (0, 0, .32), g("dark"), .03)
    for r, h, c, s in [(.24, .8, "#FF7A1A", 3.0), (.14, .5, "#FFE08A", 5.0)]:
        f = k.ball(r, (0, 0, .12), g(c, "emit", s), (1, 1, h / r / 2))
        k.anims.append((f, lambda t, q=r: {"scale": (1, 1, .8 + .25 * math.sin(t * 40 + q * 50) + .1 * math.sin(t * 23))}))


def book(k):
    g = k.m.get
    for side in (-1, 1):
        k.box((1.05, .08, 1.5), (side * .52, .06, .8), g("primary", "gloss"), .04, (0, 0, side * math.radians(14)))
        k.box((.95, .16, 1.36), (side * .5, -.05, .8), g("secondary"), .04, (0, 0, side * math.radians(14)))
        for i in range(5):
            k.box((.62, .01, .05), (side * .5, -.14 + abs(.5) * .0, 1.22 - i * .2), g("dark"), .01,
                  (0, 0, side * math.radians(14)))
    k.box((.14, .03, .7), (.22, -.2, 1.15), g("accent", "gloss"), .01)


def tea(k):
    """Iraqi istikan on its saucer."""
    g = k.m.get
    k.lathe([(0, .03), (.5, .03), (.85, .12), (.98, .2), (.95, .23), (.5, .1), (0, .1)], (0, 0, 0), g("white", "gloss"))
    k.ring(.93, .035, (0, 0, .215), g("gold", "metal"))
    k.lathe([(0, .16), (.36, .17), (.42, .4), (.33, .75), (.35, 1.0), (.43, 1.2), (0, 1.2)], (0, 0, 0), g("tea", "gloss"))
    k.lathe([(0, .11), (.42, .12), (.48, .4), (.39, .75), (.42, 1.05), (.55, 1.5)], (0, 0, 0), g("white", "glass", .05))
    k.ring(.55, .022, (0, 0, 1.5), g("gold", "metal"))
    k.ring(.4, .018, (0, 0, .78), g("gold", "metal"))
    k.box((.75, .07, .04), (.5, -.62, .27), g("steel", "metal"), .02, (0, 0, math.radians(-25)))
    k.ball(.13, (.16, -.76, .28), g("steel", "metal"), (1.3, .9, .35))
    for i in range(3):
        s = k.ball(.05 + i * .02, (0, 0, 1.6), g("white", "glass"))
        k.anims.append((s, lambda t, o=i / 3: (lambda q: {
            "loc": (.14 * math.sin(q * 7 + o * 6), 0, 1.5 + q * 1.0),
            "scale": max(math.sin(q * math.pi), .001)})((t * .45 + o) % 1)))


def house(k):
    g = k.m.get
    k.box((1.7, 1.3, 1.2), (0, 0, .6), g("secondary"), .04)
    k.prism([(-1.08, 0), (1.08, 0), (0, .95)], 1.55, (0, 0, 1.18), g("accent", "gloss"), .05)
    k.box((.4, .08, .72), (-.3, -.66, .38), g("primary", "gloss"), .04)
    k.ball(.04, (-.17, -.73, .4), g("gold", "metal"))
    k.box((.46, .08, .42), (.42, -.64, .7), g("dark"), .03)
    k.box((.38, .06, .34), (.42, -.67, .7), g("#FFDF8E", "emit", 1.5), .02)
    k.box((.26, .26, .6), (.55, .2, 1.85), g("dark"), .03)


def heart(k):
    g = k.m.get
    pts = []
    for i in range(72):
        a = 2 * math.pi * i / 72
        pts.append((.0625 * 16 * math.sin(a) ** 3,
                    .0625 * (13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)) + 1.05))
    h = k.prism(pts, .6, (0, 0, 0), g("red", "gloss"), .2)
    h.modifiers["bevel"].segments = 8
    k.anims.append((h, lambda t: {"scale": 1 + .07 * max(math.sin(t * 7.5), 0) ** 3}))


def star_shape(k, r, loc, mat, depth, bevel=.04, rot=(0, 0, 0), parent=None):
    pts = [((r if i % 2 == 0 else r * .5) * math.sin(math.pi * i / 5),
            (r if i % 2 == 0 else r * .5) * math.cos(math.pi * i / 5)) for i in range(10)]
    return k.prism(pts, depth, loc, mat, bevel, rot, parent)


def star(k):
    star_shape(k, 1.1, (0, 0, 1.05), k.m.get("gold", "gloss"), .45, .12)


def gear(k):
    g = k.m.get
    for r, n, loc, color, way in [(.72, 10, (-.28, 0, 1.45), "primary", 1), (.46, 8, (.68, -.02, .62), "accent", -1.45)]:
        body = k.cyl(r, .34, loc, g(color, "gloss"), .05, FRONT)
        for i in range(n):
            a = 2 * math.pi * i / n
            k.box((.24, .24, .32), (r * 1.1 * math.cos(a), r * 1.1 * math.sin(a), 0), g(color, "gloss"), .05, (0, 0, a), parent=body)
        k.cyl(r * .42, .38, (0, 0, 0), g("secondary"), .03, parent=body)
        k.anims.append((body, lambda t, w=way, o=n: {"rot": (math.radians(90), t * w * 1.2 + (.2 if o == 8 else 0), 0)}))


def camera(k):
    g = k.m.get
    k.box((2, .7, 1.25), (0, 0, .65), g("dark", "gloss"), .12)
    k.box((2.02, .72, .4), (0, 0, .62), g("primary", "gloss"), .03)
    k.box((.7, .55, .3), (0, 0, 1.36), g("dark", "gloss"), .08)
    k.cyl(.52, .5, (0, -.45, .65), g("steel", "metal"), .05, FRONT)
    k.cyl(.42, .12, (0, -.7, .65), g("black", "gloss"), .03, FRONT)
    k.ball(.3, (0, -.68, .65), g("accent", "gloss"), (1, .35, 1))
    k.cyl(.13, .12, (.7, 0, 1.32), g("accent", "gloss"), .03)


def lock(k):
    g = k.m.get
    k.box((1.5, .6, 1.2), (0, 0, .6), g("gold", "gloss"), .14)
    s = k.ring(.46, .12, (0, 0, 1.45), g("steel", "metal"), FRONT, arc=.5)
    for x in (-.46, .46):
        k.cyl(.12, .4, (x, -.2, 0), g("steel", "metal"), .0, FRONT, parent=s)
    k.anims.append((s, lambda t: {"loc": (0, 0, 1.45 + .28 * (1 - pop(t, .7, .25))), "rot": FRONT}))
    k.cyl(.15, .06, (0, -.31, .7), g("dark"), .01, FRONT)
    k.box((.11, .06, .34), (0, -.31, .5), g("dark"), .02)


def trophy(k):
    g = k.m.get
    k.lathe([(0, .75), (.12, .75), (.14, .95), (.45, 1.2), (.62, 1.6), (.66, 2.1), (.58, 2.1), (.5, 1.6), (0, 1.3)], (0, 0, 0), g("gold", "metal"))
    for x in (-1, 1):
        k.ring(.3, .065, (x * .68, 0, 1.68), g("gold", "metal"), FRONT)
    k.cone(.36, .13, .3, (0, 0, .62), g("gold", "metal"), .03)
    k.box((.95, .75, .48), (0, 0, .24), g("dark", "gloss"), .05)
    star_shape(k, .26, (0, -.62, 1.72), g("accent", "gloss"), .1, .02)


def battery(k):
    g = k.m.get
    k.box((1.1, .6, 2), (0, 0, 1), g("dark", "gloss"), .14)
    k.box((.45, .35, .16), (0, 0, 2.08), g("steel", "metal"), .04)
    k.box((.88, .1, 1.76), (0, -.28, 1), g("secondary"), .07)
    for i in range(4):
        c = k.box((.74, .1, .34), (0, -.34, .37 + i * .42), g(["red", "gold", "green", "green"][i], "gloss"), .05)
        k.anims.append((c, lambda t, s=.35 + i * .22: {"scale": pop(t, s, .25)}))


def chat(k):
    g = k.m.get
    for x, z, w, color, start, d in [(-.25, 1.6, 1.6, "primary", .1, 1), (.25, .62, 1.6, "accent", .5, -1)]:
        b = k.box((w, .34, .78), (x, 0, z), g(color, "gloss"), .16)
        k.prism([(-.16, .1), (.2, .1), (-.2 * d, -.26)], .26, (-d * .5, 0, -.42), g(color, "gloss"), .03, parent=b)
        for i in range(3):
            dot = k.ball(.1, (-.38 + i * .38, -.2, 0), g("white", "gloss"), parent=b)
            k.anims.append((dot, lambda t, o=i: {"loc": (-.38 + o * .38, -.2, .07 * max(math.sin(t * 6 - o * .9), 0))}))
        k.anims.append((b, lambda t, s=start: {"scale": pop(t, s)}))


def magnifier(k):
    g = k.m.get
    k.ring(.68, .12, (-.2, 0, 1.5), g("primary", "gloss"), FRONT)
    k.cyl(.64, .06, (-.2, 0, 1.5), g("white", "glass"), .02, FRONT)
    k.cyl(.13, 1.1, (.66, 0, .55), g("dark", "gloss"), .06, (0, math.radians(-40), 0))
    star_shape(k, .34, (-.2, .05, 1.5), g("gold", "gloss"), .12, .03)


def gift(k):
    g = k.m.get
    k.box((1.5, 1.5, 1.15), (0, 0, .58), g("primary", "gloss"), .05)
    k.box((1.64, 1.64, .32), (0, 0, 1.25), g("primary", "gloss"), .05)
    k.box((.32, 1.68, 1.44), (0, 0, .72), g("accent", "gloss"), .02)
    k.box((1.68, .32, 1.44), (0, 0, .72), g("accent", "gloss"), .02)
    for x in (-1, 1):
        k.ring(.26, .09, (x * .3, 0, 1.6), g("accent", "gloss"), (math.radians(90), math.radians(x * 25), 0))
    k.ball(.14, (0, 0, 1.5), g("accent", "gloss"))


def plant(k):
    g = k.m.get
    k.cone(.42, .6, .75, (0, 0, .38), g("accent"), .05)
    k.cyl(.64, .16, (0, 0, .78), g("accent"), .05)
    k.cyl(.53, .05, (0, 0, .86), g("brown"), .01)
    k.cyl(.055, 1.0, (0, 0, 1.3), g("green"), .02)
    for i, (z, side) in enumerate([(1.1, 1), (1.35, -1), (1.6, 1), (1.8, -1)]):
        leaf = k.ball(.001, (0, 0, z), g("green"))
        k.ball(.4, (side * .4, 0, .16), g("green", "gloss"), (1, .22, .45), parent=leaf).rotation_euler = (0, -side * .5, 0)
        k.anims.append((leaf, lambda t, s=.3 + i * .2, d=side: {"scale": pop(t, s), "rot": (0, .06 * d * math.sin(t * 2.4), 0)}))


def robot(k):
    g = k.m.get
    k.box((1.0, .7, .8), (0, 0, .62), g("primary", "gloss"), .16)
    k.box((.5, .08, .34), (0, -.35, .66), g("secondary"), .06)
    k.ball(.08, (0, -.4, .66), g("accent", "emit", 2.0))
    head = k.box((1.3, .85, .95), (0, 0, 1.6), g("secondary", "gloss"), .24)
    k.box((1.02, .1, .6), (0, -.4, 0), g("dark", "gloss"), .12, parent=head)
    for x in (-.25, .25):
        e = k.ball(.12, (x, -.46, .02), g("#7DE8FF", "emit", 3.0), (1, .4, 1), parent=head)
        k.anims.append((e, lambda t: {"scale": (1, 1, .12 if (t % 2.3) > 2.18 else 1)}))
    k.cyl(.04, .3, (0, 0, .58), g("steel", "metal"), .01, parent=head)
    k.ball(.12, (0, 0, .78), g("accent", "gloss"), parent=head)
    k.anims.append((head, lambda t: {"rot": (0, .07 * math.sin(t * 2.1), .22 * math.sin(t * 1.3))}))
    for x in (-1, 1):
        arm = k.ball(.17, (x * .62, 0, .9), g("accent", "gloss"))
        k.cyl(.11, .5, (0, 0, -.28), g("steel", "metal"), .04, parent=arm)
        k.ball(.17, (0, 0, -.55), g("accent", "gloss"), parent=arm)
        k.anims.append((arm, (lambda t: {"rot": (0, -2.4 + .4 * math.sin(t * 9), 0)}) if x > 0
                        else (lambda t: {"rot": (.2 * math.sin(t * 2), .25, 0)})))
        k.box((.34, .5, .24), (x * .27, -.05, .12), g("dark"), .08)


def mic(k):
    g = k.m.get
    k.ball(.5, (0, 0, 1.75), g("steel", "metal"), (1, 1, 1.15))
    for z in (1.5, 1.75, 2.0):
        k.ring(.5 if z == 1.75 else .46, .03, (0, 0, z), g("dark"))
    k.cone(.34, .46, .55, (0, 0, 1.15), g("accent", "gloss"), .06)
    k.cyl(.07, .75, (0, 0, .5), g("dark", "gloss"), .02)
    k.cyl(.6, .14, (0, 0, .07), g("dark", "gloss"), .05)


def car(k):
    g = k.m.get
    k.box((2.3, 1.05, .5), (0, 0, .55), g("accent", "gloss"), .16)
    k.prism([(-.75, 0), (.8, 0), (.48, .5), (-.45, .5)], .9, (-.05, 0, .78), g("accent", "gloss"), .07)
    k.prism([(-.55, .06), (.62, .06), (.4, .4), (-.36, .4)], .94, (-.05, 0, .78), g("dark", "gloss"), .03)
    k.ball(.1, (1.13, -.33, .6), g("#FFE9A8", "emit", 3.0), (.5, 1, 1))
    for x in (-.68, .68):
        for y in (-.48, .48):
            w = k.cyl(.3, .22, (x, y, .3), g("black"), .05, FRONT)
            k.cyl(.15, .24, (0, 0, 0), g("steel", "metal"), .02, parent=w)
            k.box((.05, .25, .25), (0, 0, 0), g("dark"), .01, parent=w)
            k.anims.append((w, lambda t: {"rot": (math.radians(90), t * 7, 0)}))


def bag(k):
    g = k.m.get
    k.prism([(-.7, 0), (.7, 0), (.82, 1.5), (-.82, 1.5)], .7, (0, 0, 0), g("primary", "gloss"), .05)
    for y in (-.2, .2):
        k.ring(.34, .045, (0, y, 1.48), g("dark"), FRONT, arc=.5)
    k.ball(.3, (0, -.33, .75), g("secondary", "gloss"), (1, .2, 1))
    star_shape(k, .18, (0, -.41, .75), g("accent", "gloss"), .05, .01)


def pizza(k):
    g = k.m.get
    k.prism([(-.85, 1.9), (.85, 1.9), (0, 0)], .16, (0, 0, 0), g("#F6C445"), .05)
    k.cyl(.15, 1.8, (0, 0, 1.95), g("#C98238"), .07, (0, math.radians(90), 0))
    for x, z in [(-.3, 1.5), (.3, 1.35), (0, .95), (.05, 1.68)]:
        k.cyl(.17, .08, (x, -.09, z), g("red", "gloss"), .02, FRONT)
    for x, z in [(-.05, 1.28), (.2, 1.05), (-.5, 1.72)]:
        k.box((.16, .06, .07), (x, -.1, z), g("green"), .02, (0, .7, 0))


def globe(k):
    g = k.m.get
    s = k.ball(.8, (0, 0, 1.35), g("primary", "gloss"))
    for lat, lon, r in [(25, -90, .34), (-20, -60, .3), (40, 10, .4), (0, 90, .36), (-35, 150, .28), (55, -140, .3), (10, 200, .3)]:
        a, b = math.radians(lat), math.radians(lon)
        p = Vector((math.cos(a) * math.cos(b), math.cos(a) * math.sin(b), math.sin(a)))
        land = k.ball(r, p * .74, g("green"), (1, .7, .33), parent=s)
        land.rotation_euler = p.to_track_quat("Z", "Y").to_euler()
    k.anims.append((s, lambda t: {"rot": (0, 0, t * .9)}))
    k.ring(.98, .05, (0, 0, 1.35), g("gold", "metal"), (math.radians(90), 0, math.radians(90) * 0), arc=1)
    k.cyl(.07, .3, (0, 0, .25), g("gold", "metal"), .01)
    k.cyl(.5, .13, (0, 0, .07), g("dark", "gloss"), .05)


# -- clinic ------------------------------------------------------------------
def tooth(k):
    g = k.m.get
    pts = [(-.72, 1.75), (-.45, 2.0), (-.15, 1.93), (0, 1.85), (.15, 1.93), (.45, 2.0), (.72, 1.75), (.78, 1.35), (.68, .95),
           (.58, .5), (.42, .05), (.28, .02), (.18, .4), (.1, .75), (0, .85), (-.1, .75), (-.18, .4), (-.28, .02), (-.42, .05),
           (-.58, .5), (-.68, .95), (-.78, 1.35)]
    t = k.prism(pts, .85, (0, 0, 0), g("white", "gloss"), .2)
    t.modifiers["bevel"].segments = 8
    for x in (-.24, .24):
        k.ball(.075, (x, -.43, 1.45), g("dark", "gloss"), (1, .4, 1.25))
        k.ball(.09, (x * 1.75, -.425, 1.28), g("accent"), (1.2, .15, .7))
    k.ring(.15, .03, (0, -.43, 1.32), g("dark"), (math.radians(90), math.radians(180), 0), arc=.5)


def toothbrush(k):
    g = k.m.get
    k.box((.24, .18, 2.3), (0, 0, 1.15), g("primary", "gloss"), .09)
    k.box((.3, .16, .75), (0, 0, 2.0), g("primary", "gloss"), .08)
    for i in range(5):
        k.box((.24, .28, .1), (0, -.2, 1.74 + i * .13), g("secondary" if i % 2 else "accent"), .02)
    k.box((.14, .04, .8), (0, -.09, .6), g("secondary"), .02)


def stethoscope(k):
    g = k.m.get
    k.ring(.62, .06, (0, 0, 1.35), g("primary", "gloss"), (math.radians(90), math.radians(180), 0), arc=.5)
    for x in (-.62, .62):
        k.cyl(.045, .75, (x, 0, 1.7), g("steel", "metal"), .01)
        k.ball(.09, (x * .95, 0, 2.1), g("dark", "gloss"))
    k.cyl(.06, .35, (0, 0, .62), g("primary", "gloss"), .01)
    k.cyl(.36, .16, (0, -.02, .34), g("steel", "metal"), .05, FRONT)
    k.cyl(.27, .06, (0, -.12, .34), g("accent", "gloss"), .02, FRONT)


def pills(k):
    g = k.m.get
    k.cyl(.55, 1.25, (-.25, .15, .63), g("accent", "gloss"), .08)
    k.cyl(.57, .55, (-.25, .15, .62), g("white"), .02)
    k.cyl(.6, .3, (-.25, .15, 1.4), g("white", "gloss"), .05)
    for x, y, a in [(.65, -.35, .5), (.2, -.75, -.4)]:
        for s, c in ((-1, "primary"), (1, "white")):
            b = k.ball(.17, (x + s * .13 * math.cos(a), y + s * .13 * math.sin(a), .17), g(c, "gloss"), (1.35, 1, 1))
            b.rotation_euler = (0, 0, a)


def thermometer(k):
    g = k.m.get
    k.cyl(.2, 1.8, (0, 0, 1.35), g("white", "gloss"), .15)
    k.ball(.36, (0, 0, .36), g("red", "gloss"))
    bar = k.box((.12, .05, 1.1), (0, -.19, 1.05), g("red", "gloss"), .02)
    k.anims.append((bar, lambda t: (lambda h: {"scale": (1, 1, h), "loc": (0, -.19, .5 + .55 * h)})(.25 + .75 * pop(t, .5, 1.0))))
    for i in range(6):
        k.box((.12, .03, .03), (.12, -.17, .8 + i * .22), g("dark"), .005)


def medkit(k):
    """First-aid case with a green cross (the red cross is a protected emblem)."""
    g = k.m.get
    k.box((2.0, .8, 1.4), (0, 0, .7), g("white", "gloss"), .14)
    k.box((2.03, .83, .1), (0, 0, 1.0), g("green", "gloss"), .02)
    k.ring(.34, .07, (0, 0, 1.4), g("dark", "gloss"), FRONT, arc=.5)
    k.box((.24, .08, .72), (0, -.43, .6), g("green", "gloss"), .03)
    k.box((.72, .08, .24), (0, -.43, .6), g("green", "gloss"), .03)


def clipboard(k):
    g = k.m.get
    k.box((1.5, .1, 2.0), (0, 0, 1.0), g("brown", "gloss"), .05)
    k.box((1.28, .03, 1.68), (0, -.06, .93), g("white"), .02)
    k.box((.6, .14, .22), (0, -.06, 1.93), g("steel", "metal"), .05)
    for i in range(4):
        k.box((.62, .02, .06), (.18, -.085, 1.45 - i * .36), g("steel"), .01)
        c = k.box((.17, .05, .17), (-.42, -.09, 1.45 - i * .36), g("green", "gloss"), .04)
        k.anims.append((c, lambda t, s=.5 + i * .35: {"scale": pop(t, s)}))


def water(k):
    g = k.m.get
    k.lathe([(0, .08), (.46, .08), (.52, .7), (.56, 1.15), (0, 1.15)], (0, 0, 0), g("#58B7F0", "gloss"))
    k.lathe([(0, .0), (.52, .0), (.58, .7), (.66, 1.7)], (0, 0, 0), g("white", "glass", .16))
    k.ring(.66, .025, (0, 0, 1.7), g("white", "gloss"))
    for i in range(3):
        d = k.ball(.12, (0, 0, 2), g("#58B7F0", "gloss"), (1, 1, 1.35))
        k.anims.append((d, lambda t, o=i / 3: (lambda q: {"loc": (.1 * math.sin(o * 20), 0, 2.5 - 1.3 * q * q),
                                                          "scale": max(min(q * 5, (1 - q) * 8, 1), .001)})((t * .8 + o) % 1)))


def calendar(k):
    g = k.m.get
    k.box((1.8, .3, 1.75), (0, 0, .88), g("white", "gloss"), .07)
    k.box((1.82, .32, .45), (0, 0, 1.55), g("accent", "gloss"), .07)
    for x in (-.5, .5):
        k.ring(.12, .035, (x, 0, 1.8), g("steel", "metal"), (0, math.radians(90), 0))
    for r in range(3):
        for c in range(4):
            k.box((.24, .04, .22), (-.57 + c * .38, -.16, 1.08 - r * .34), g("primary" if (r, c) == (1, 2) else "#DDE6E8"), .03)


# -- learning ------------------------------------------------------------------
def apple(k):
    g = k.m.get
    k.lathe([(0, .16), (.3, .02), (.62, .2), (.86, .75), (.78, 1.3), (.42, 1.52), (.12, 1.4), (0, 1.3)], (0, 0, 0), g("red", "gloss"))
    k.cyl(.045, .45, (.04, 0, 1.6), g("brown"), .01, (0, .25, 0))
    k.ball(.28, (.34, 0, 1.75), g("green", "gloss"), (1, .25, .5)).rotation_euler = (0, -.45, 0)


def ball(k):
    g = k.m.get
    b = k.ball(.9, (0, 0, .9), g("white", "gloss"))
    for i in range(6):
        a = i * math.pi / 3
        p = Vector((math.cos(a), math.sin(a), 0))
        s = k.ball(.46, p * .55, g(["red", "gold", "primary"][i % 3], "gloss"), (.98, .62, 1.72), parent=b)
        s.rotation_euler = (0, 0, a + math.pi / 2)
    k.anims.append((b, lambda t: {"loc": (0, 0, .9 + .5 * abs(math.sin(t * 3.2))), "rot": (0, .25, t * 1.5)}))


def _eyes(k, y, z, gap, r, parent=None):
    g = k.m.get
    for x in (-gap, gap):
        e = k.ball(r, (x, y, z), g("black", "gloss"), (1, .6, 1.15), parent=parent)
        k.ball(r * .32, (r * .3, -r * .55, r * .4), g("white", "gloss"), parent=e)


def cat(k):
    g = k.m.get
    fur = g("#F39A3D")
    k.ball(.62, (0, .12, .62), fur, (1, .9, 1))
    k.ball(.36, (0, -.3, .55), g("secondary"), (1, .55, 1.15))
    head = k.ball(.62, (0, -.1, 1.55), fur, (1.1, .9, .92))
    for x in (-.4, .4):
        k.cone(.23, .02, .45, (x, 0, .56), fur, .02, (0, x * .6, 0), parent=head)
        k.cone(.12, .01, .28, (x, -.1, .55), g("#F7B9B0"), .01, (0, x * .6, 0), parent=head)
        k.ball(.19, (x * .75, -.5, -1.42), fur, (1, 1.3, .7), parent=head)
        for dz in (-.06, .05):
            k.box((.4, .015, .015), (x * 1.35, -.45, -.12 + dz), g("dark"), 0, (0, dz * 2 * (1 if x > 0 else -1), 0), parent=head)
    _eyes(k, -.5, .08, .23, .1, head)
    k.ball(.06, (0, -.57, -.1), g("#E56B6F", "gloss"), (1.3, .8, .8), parent=head)
    k.anims.append((head, lambda t: {"rot": (0, .1 * math.sin(t * 1.9), .15 * math.sin(t * 1.2))}))
    tail = k.ball(.1, (.5, .45, .4), fur)
    k.cyl(.1, .8, (0, 0, .4), fur, .09, parent=tail)
    k.anims.append((tail, lambda t: {"rot": (0, .5 + .3 * math.sin(t * 3), 0)}))


def duck(k):
    g = k.m.get
    y = g("#FFD23F", "gloss")
    k.ball(.75, (.1, 0, .62), y, (1.2, .9, .82))
    k.cone(.3, .03, .5, (1.0, 0, .85), y, .02, (0, .9, 0))
    head = k.ball(.46, (-.5, 0, 1.48), y)
    k.ball(.22, (-.48, 0, -.04), g("#F47C20", "gloss"), (1.25, 1, .38), parent=head)
    for s in (-1, 1):
        e = k.ball(.085, (-.26, s * .34, .14), g("black", "gloss"), parent=head)
        k.ball(.03, (-.04, s * .06, .04), g("white", "gloss"), parent=e)
        wing = k.ball(.42, (.2, s * .62, .68), g("#F7BE1E", "gloss"), (1.15, .3, .7))
        k.anims.append((wing, lambda t, s=s: {"rot": (s * (.15 + .25 * max(math.sin(t * 7), 0)), 0, 0)}))
    k.anims.append((head, lambda t: {"rot": (0, .12 * math.sin(t * 3), 0)}))


def fish(k):
    g = k.m.get
    body = k.ball(.75, (0, 0, 1.0), g("primary", "gloss"), (1.25, .5, .85))
    for x in (-.2, .22):
        k.ring(.42, .07, (x, 0, 0), g("secondary", "gloss"), (0, math.radians(90), 0), parent=body).scale = (1.4, .86, 1)
    tail = k.ball(.02, (.85, 0, 0), g("accent"), parent=body)
    k.prism([(0, 0), (.6, .5), (.45, 0), (.6, -.5)], .14, (0, 0, 0), g("accent", "gloss"), .05, parent=tail)
    k.prism([(-.35, 0), (.3, 0), (.2, .4)], .1, (0, 0, .55), g("accent", "gloss"), .03, parent=body)
    for s in (-1, 1):
        e = k.ball(.14, (-.6, s * .27, .12), g("white", "gloss"), parent=body)
        k.ball(.075, (-.05, s * .08, 0), g("black", "gloss"), parent=e)
    k.anims += [(tail, lambda t: {"rot": (0, 0, .5 * math.sin(t * 8))}), (body, lambda t: {"loc": (0, 0, 1 + .1 * math.sin(t * 2.4))})]


def sun(k):
    g = k.m.get
    body = k.ball(.7, (0, 0, 1.2), g("#FFC21A", "emit", .9), (1, .6, 1))
    _eyes(k, -.4, .12, .23, .085, body)
    k.ring(.2, .035, (0, -.42, -.02), g("black"), (math.radians(90), math.radians(180), 0), arc=.5, parent=body)
    rays = k.ball(.05, (0, .1, 1.2), g("#FF9F1C"))
    for i in range(12):
        a = math.radians(i * 30)
        k.cone(.14, .02, .36, (1.0 * math.sin(a), 0, 1.0 * math.cos(a)), g("#FF9F1C", "gloss"), .02, (0, a, 0), parent=rays)
    k.anims.append((rays, lambda t: {"rot": (0, t * .5, 0)}))


def moon(k):
    g = k.m.get
    pts = [(math.cos(a), math.sin(a) + 1.1) for a in (math.radians(55 + i * 250 / 40) for i in range(41))]
    pts += [(.42 + .78 * math.cos(a), .78 * math.sin(a) + 1.1) for a in (math.radians(283 - i * 206 / 30) for i in range(31))]
    k.prism(pts, .4, (0, 0, 0), g("#FFE08A", "gloss"), .1)
    s = star_shape(k, .26, (.55, 0, 1.15), g("gold", "gloss"), .14)
    k.anims.append((s, lambda t: {"rot": (0, t * 1.2, 0)}))


def tree(k):
    g = k.m.get
    k.cone(.22, .15, .9, (0, 0, .45), g("brown"), .03)
    for x, y, z, r in [(0, 0, 1.6, .7), (-.5, .05, 1.25, .48), (.5, .05, 1.3, .5), (0, -.3, 1.2, .48)]:
        k.ball(r, (x, y, z), g("green"))
    for x, z in [(-.35, 1.75), (.3, 1.55), (-.05, 1.2), (.55, 1.2)]:
        k.ball(.1, (x, -.68, z), g("red", "gloss"))


def crayon(k):
    g = k.m.get
    for i, c in enumerate(("red", "primary", "green")):
        x, tilt = (i - 1) * .5, (i - 1) * .18
        base = k.cyl(.19, 1.5, (x, 0, .78), g(c, "gloss"), .03, (0, tilt, 0))
        k.cone(.17, .05, .4, (0, 0, .95), g(c), .02, parent=base)
        k.cyl(.196, .9, (0, 0, -.05), g("secondary"), .01, parent=base)


# -- history and making ----------------------------------------------------------
CLAY, SAND, STONE, WOOD = "#C98F5A", "#E3B778", "#D9A566", "#C58B4E"


def _bricks(k, w, h, at, mat, rows=5):
    """Thin courses on a front face, so that large walls do not look like plastic."""
    for i in range(1, rows):
        k.box((w, .012, .018), (at[0], at[1], at[2] + h * i / rows), mat, 0)


def tablet(k):
    g = k.m.get
    k.box((1.5, .42, 1.95), (0, 0, 1.0), g(CLAY), .18)
    rng = __import__("random").Random(4)
    for r in range(6):
        k.box((1.2, .012, .015), (0, -.212, .36 + r * .26), g("#8A5B32"), 0)
        x = -.52
        while x < .5:
            turn = rng.choice((0, 1.57, .8))
            k.prism([(-.05, .05), (.05, .05), (0, -.1)], .05, (x, -.2, .5 + r * .26), g("#7A4E2A"), .004, (0, turn, 0))
            x += rng.uniform(.13, .22)


def arch(k):
    """The arch of Ctesiphon (Taq Kasra)."""
    g = k.m.get
    n = 28
    inner = [(.62 * math.cos(a) * (1 + .0 * a), 1.62 * math.sin(a) ** .85) for a in (math.pi * i / n for i in range(n + 1))]
    pts = [(.62, 0), (.95, 0), (.95, 2.0), (-.95, 2.0), (-.95, 0), (-.62, 0)] + [p for p in reversed(inner[1:-1])]
    k.prism(pts, 1.0, (0, .1, 0), g(STONE), .015)
    k.prism([(.95, 0), (2.0, 0), (2.0, 1.55), (1.9, 1.78), (.95, 1.9)], .34, (0, -.23, 0), g(STONE), .015)
    for r in range(3):
        for c in range(4):
            x = 1.1 + c * .23
            k.box((.13, .06, .3), (x, -.4, .28 + r * .48), g("#8F6234"), .05)
        k.box((1.02, .05, .035), (1.47, -.41, .53 + r * .48), g("#E9C48C"), .01)
    for x in (-.785, .785):
        _bricks(k, .3, 1.9, (x, -.405, 0), g("#B98348"), 8)
    k.box((4.0, 1.3, .06), (.35, 0, -.02), g(SAND), .02)


def malwiya(k):
    """The spiral minaret of Samarra."""
    g = k.m.get
    k.box((1.7, 1.7, .22), (0, 0, .11), g(STONE), .03)
    turns, steps, h0, height = 5, 200, .22, 2.0
    for t in range(5):
        r0, r1 = .78 - t * .135, .72 - t * .135
        k.cone(r0 - .1, r1 - .13, height / 5 + .02, (0, 0, h0 + height / 5 * (t + .5)), g("#CF9A58"), .0)
    bm = bmesh.new()
    prev = None
    for i in range(steps + 1):
        q = i / steps
        a, r, z = -math.pi / 2 - q * turns * 2 * math.pi, .78 - .62 * q, h0 + q * height
        c, sn = math.cos(a), math.sin(a)
        row = [bm.verts.new((c * rr, sn * rr, zz)) for rr, zz in
               ((r - .16, max(z - height / turns * .98, h0)), (r, max(z - height / turns * .92, h0)), (r, z), (r - .16, z))]
        if prev:
            for j in range(4):
                bm.faces.new((prev[j], prev[(j + 1) % 4], row[(j + 1) % 4], row[j]))
        prev = row
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    k._add(bm, g(STONE), (0, 0, 0), (0, 0, 0), smooth=False)
    k.cyl(.17, .5, (0, 0, h0 + height - .02), g("#CF9A58"), .03)


def ziggurat(k):
    g = k.m.get
    for i, (w, h, z) in enumerate([(2.4, .6, 0), (1.75, .45, .6), (1.1, .4, 1.05)]):
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, segments=4, radius1=w / 1.414, radius2=w / 1.414 * .93, depth=h)
        k._add(bm, g([STONE, "#CF9A58", "#E3B778"][i]), (0, 0, z + h / 2), (0, 0, math.radians(45)), .02, smooth=False)
    for i in range(9):
        k.box((.42, .13, .07 * (9 - i)), (0, -1.24 - .13 * (i - 1), .035 * (9 - i)), g("#E9C48C"), .008)
    k.box((.3, .1, .3), (0, -.5, 1.2), g("#6B4423"), .02)


def gate(k):
    g = k.m.get
    n = 18
    pts = [(.36, 0), (.8, 0), (.8, 1.75), (-.8, 1.75), (-.8, 0), (-.36, 0)]
    pts += [(-.36 * math.cos(a), .75 + .55 * math.sin(a)) for a in (math.pi * i / n for i in range(n + 1))]
    k.prism(pts, .5, (0, 0, 0), g(STONE), .02)
    for x in (-1, 1):
        k.cyl(.27, 1.9, (x * .9, 0, .95), g("#CF9A58"), .03)
        k.ball(.27, (x * .9, 0, 1.9), g("primary", "gloss"), (1, 1, .8))
    for i in range(4):
        k.box((.2, .5, .18), (-.54 + i * .36, 0, 1.84), g(STONE), .02)
    for x in (-1, 1):
        k.box((.35, .06, 1.1), (x * .18, .1, .55), g("#7A4E2A"), .02)


def roundcity(k):
    """The Round City of Baghdad."""
    g = k.m.get
    k.cyl(1.5, .1, (0, 0, .05), g(SAND), .03, seg=96)
    for r, h in ((1.42, .34), (1.05, .28)):
        bm = bmesh.new()
        n, rows = 96, []
        for i in range(n):
            a = 2 * math.pi * i / n
            rows.append([bm.verts.new((rr * math.cos(a), rr * math.sin(a), z)) for rr, z in ((r, .1), (r, .1 + h), (r - .09, .1 + h), (r - .09, .1))])
        for i in range(n):
            for j in range(4):
                bm.faces.new((rows[i][j], rows[i][(j + 1) % 4], rows[(i + 1) % n][(j + 1) % 4], rows[(i + 1) % n][j]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        k._add(bm, g(STONE), (0, 0, 0), (0, 0, 0), smooth=False)
    for i in range(4):
        a = math.radians(-135 + i * 90 + 25)
        c, s = math.cos(a), math.sin(a)
        k.box((.3, .3, .6), (c * 1.38, s * 1.38, .38), g("#CF9A58"), .03, (0, 0, a))
        k.ball(.15, (c * 1.38, s * 1.38, .68), g("primary", "gloss"))
        k.box((.95, .12, .03), (c * .75, s * .75, .11), g("#F0D9AE"), .0, (0, 0, a))
    for i in range(28):
        a, r = i * 2.4, 1.2
        if min(abs(((a - math.radians(-110 + j * 90)) + math.pi) % (2 * math.pi) - math.pi) for j in range(4)) > .22:
            k.box((.13, .13, .12 + .05 * (i % 3)), (r * math.cos(a), r * math.sin(a), .16), g("#F0D9AE"), .01, (0, 0, a))
    k.box((.62, .62, .34), (0, 0, .27), g("secondary"), .03)
    k.ball(.27, (0, 0, .46), g("green", "gloss"))
    k.cone(.03, .005, .2, (0, 0, .8), g("gold", "metal"), 0)
    k.box((.3, .3, .24), (.48, .18, .22), g("secondary"), .03)


def pencil(k):
    g = k.m.get
    tilt = (0, math.radians(24), 0)
    body = k.cyl(.17, 1.7, (0, 0, 1.15), g("#F4B400", "gloss"), .01, tilt, 6)
    k.cone(.05, .17, .42, (0, 0, -1.06), g("#E8C08A"), .0, (0, 0, 0), 6, parent=body)
    k.cone(.004, .055, .14, (0, 0, -1.21), g("black"), 0, (0, 0, 0), 24, parent=body)
    k.cyl(.175, .2, (0, 0, .94), g("steel", "metal"), .01, parent=body)
    k.cyl(.165, .22, (0, 0, 1.13), g("#F28B9A"), .06, parent=body)
    line = k.box((1.3, .05, .015), (.2, -.1, .01), g("black"), 0)
    k.anims.append((line, lambda t: {"scale": (max(min((t - .6) / 1.0, 1), .001), 1, 1)}))


def plank(k):
    """Wooden slat with grooves and graphite cores: how pencils start."""
    g = k.m.get
    k.box((2.3, 1.3, .2), (0, 0, .1), g(WOOD), .02)
    for i in range(5):
        k.box((2.32, .12, .03), (0, -.48 + i * .24, .2), g("#8A5A30"), .01)
        c = k.cyl(.05, 2.3, (0, -.48 + i * .24, .24), g("black"), .0, (0, math.radians(90), 0), 20)
        k.anims.append((c, lambda t, s=.5 + i * .2, y=-.48 + i * .24: (lambda q: {"loc": (0, y, .24 + (1 - q) * .9), "scale": max(min(q * 3, 1), .001)})(
            min(max((t - s) / .45, 0), 1))))
    k.box((2.3, 1.3, .2), (.1, .5, 1.5), g("#D39C5E"), .02, (math.radians(52), 0, 0))


def jeans(k):
    g = k.m.get
    blue, dark = g("#2F5D93"), g("#244A77")
    for s in (-1, 1):
        k.prism([(s * .02, 1.3), (s * .68, 1.5), (s * .62, 0), (s * .16, 0)], .34, (0, 0, 0), blue, .07)
        k.prism([(s * .16, 0), (s * .62, 0), (s * .63, .13), (s * .15, .13)], .38, (0, 0, 0), dark, .03)
        k.ring(.24, .013, (s * .38, -.185, 1.88), g("#E9A23B"), (math.radians(90), math.radians(180), 0), arc=.5)
        for dx, dz in ((.16, .22), (.6, .22), (.38, .01)):
            k.ball(.04, (s * dx, -.2, 1.63 + dz), g("#D9832F", "metal"), (1, .6, 1))
    k.prism([(-.68, 1.3), (.68, 1.3), (.62, 1.95), (-.62, 1.95)], .36, (0, 0, 0), blue, .06)
    k.box((1.3, .4, .15), (0, 0, 1.95), dark, .03)
    k.cyl(.06, .06, (0, -.22, 1.95), g("gold", "metal"), .01, FRONT)
    k.box((.02, .03, .5), (.04, -.2, 1.6), g("#E9A23B"), 0)


def crown(k):
    g = k.m.get
    k.ring(.8, .08, (0, 0, .1), g("gold", "metal"))
    n = 8
    for i in range(n):
        a = 2 * math.pi * i / n + .2
        k.prism([(-.32, 0), (.32, 0), (.3, .42), (0, 1.0), (-.3, .42)], .07, (.78 * math.cos(a), .78 * math.sin(a), .1),
                g("gold", "metal"), .02, (0, 0, a + math.pi / 2))
        k.ball(.09, (.8 * math.cos(a), .8 * math.sin(a), 1.16), g(["accent", "primary"][i % 2], "gloss"))
    k.cyl(.72, .5, (0, 0, .35), g("#8C1D2F"), .1)


def brick(k):
    g = k.m.get
    for x, y, z, a in [(-.62, 0, .2, .06), (.62, .05, .2, -.05), (0, 0, .62, .02)]:
        k.box((1.15, .62, .38), (x, y, z), g("#C7753F"), .035, (0, 0, a))


def fire(k):
    g = k.m.get
    for i, (r, h, c, e) in enumerate([(.62, 1.9, "#F2591D", 1.6), (.44, 1.35, "#FF9A1F", 2.2), (.25, .8, "#FFE28A", 3.2)]):
        f = k.lathe([(0, 0), (r * .8, h * .1), (r, h * .3), (r * .62, h * .62), (r * .2, h * .88), (0, h)], (0, -.4 * i, .18), g(c, "emit", e))
        k.anims.append((f, lambda t, q=i: {"scale": (1 + .05 * math.sin(t * 11 + q), 1, 1 + .1 * math.sin(t * 9 + q * 2))}))
    for a in (.5, -.5):
        k.cyl(.12, 1.7, (0, 0, .13), g("#6B4423"), .04, (math.radians(90), 0, a + math.radians(90)))


def sand(k):
    g = k.m.get
    k.lathe([(1.15, 0), (1.0, .12), (.7, .45), (.35, .85), (.1, 1.05), (0, 1.08)], (0, 0, 0), g("#EBC27F"))
    for i in range(16):
        a = i * 2.4
        k.ball(.05, (1.2 * math.cos(a) * (1 + .1 * (i % 3)), 1.2 * math.sin(a), .03), g("#D9AC66"))
    fall = k.cyl(.035, 1.1, (0, 0, 1.6), g("#EBC27F"), .0)
    k.anims.append((fall, lambda t: {"scale": (1 + .3 * math.sin(t * 20), 1, 1)}))


def window(k):
    g = k.m.get
    for x in (-.8, 0, .8):
        k.box((.12, .16, 2.0), (x, 0, 1.0), g("white", "gloss"), .03)
    for z in (.06, 1.0, 1.94):
        k.box((1.6, .13, .1), (0, 0, z), g("white", "gloss"), .02)
    k.box((1.5, .03, 1.85), (0, 0, 1.0), g("#BFE6F5", "glass", .35), .005)
    for x in (-.55, .25):
        k.box((.06, .012, .7), (x, -.04, 1.35), g("white", "emit", .9), 0, (0, math.radians(28), 0))
    k.box((1.95, .4, .1), (0, -.08, -.02), g("white", "gloss"), .03)


def orange(k):
    """A whole orange with its leaf, and half of one turned to show its segments."""
    g = k.m.get
    peel = "#F28C1E"
    k.ball(.78, (-.5, .15, .76), g(peel, "gloss"), (1, 1, .95))
    k.cyl(.045, .16, (-.5, .15, 1.53), g("brown"), .01)
    k.ball(.3, (-.24, .15, 1.6), g("green", "gloss"), (1, .25, .45)).rotation_euler = (0, -.5, 0)
    x, z = .72, .6
    k.cyl(.6, .3, (x, -.2, z), g(peel, "gloss"), .05, FRONT)
    k.cyl(.53, .02, (x, -.36, z), g("#FFB547", "gloss"), 0, FRONT)
    for i in range(5):
        k.box((1.04, .02, .022), (x, -.375, z), g("#FFF1D6"), 0, (0, math.pi * i / 5, 0))
    k.ball(.07, (x, -.38, z), g("#FFF1D6"), (1, .4, 1))


def coffee(k):
    g = k.m.get
    k.lathe([(0, .03), (.45, .03), (.8, .1), (.95, .17), (.45, .08), (0, .08)], (0, 0, 0), g("white", "gloss"))
    k.lathe([(0, .1), (.28, .1), (.42, .3), (.52, .62), (.55, .9), (.5, .9), (.46, .62), (.3, .3), (0, .24)], (0, 0, 0), g("white", "gloss"))
    k.cyl(.49, .02, (0, 0, .82), g("#4A2413", "gloss"), .0)
    k.ring(.19, .055, (.66, 0, .56), g("white", "gloss"), FRONT)
    k.ring(.54, .02, (0, 0, .9), g("gold", "metal"))
    for x, y in ((-.62, -.5), (.1, -.82), (.6, -.6)):
        b = k.ball(.11, (x, y, .2), g("#5B2E16", "gloss"), (1.3, 1, .75))
        k.box((.22, .02, .02), (0, 0, .08), g("#2E150A"), 0, parent=b)
    for i in range(3):
        s = k.ball(.06 + i * .02, (0, 0, 1), g("white", "glass"))
        k.anims.append((s, lambda t, o=i / 3: (lambda q: {"loc": (.12 * math.sin(q * 7 + o * 6), 0, .95 + q * .9),
                                                          "scale": max(math.sin(q * math.pi), .001)})((t * .45 + o) % 1)))


def ship(k):
    g = k.m.get
    hull = empty()
    k.parts.append(hull)
    k.prism([(-1.25, .75), (1.2, .85), (.8, .1), (-.85, .1)], .7, (0, 0, 0), g("#8A5230"), .08, parent=hull)
    k.box((2.2, .74, .07), (0, 0, .66), g("gold"), .02, parent=hull)
    k.cyl(.05, 1.8, (-.05, 0, 1.6), g("#6B4423"), .01, parent=hull)
    k.prism([(.02, 0), (1.05, .12), (.02, 1.5)], .05, (0, 0, .95), g("secondary"), .015, parent=hull)
    k.prism([(-.12, .1), (-.85, .15), (-.12, 1.2)], .05, (0, 0, .95), g("accent"), .015, parent=hull)
    k.anims.append((hull, lambda t: {"rot": (0, .06 * math.sin(t * 1.8), 0), "loc": (0, 0, .05 * math.sin(t * 2.3))}))
    for i in range(3):
        w = k.ring(.5 + i * .0, .09, (-.95 + i * .95, -.3, -.12), g("#3F9BD8", "gloss"), FRONT, arc=.5)
        k.anims.append((w, lambda t, x=-.95 + i * .95, q=i: {"loc": (x + .12 * math.sin(t * 1.6 + q), -.3, -.12)}))


def symbol(k, text):
    """A 3D letter or number, used for "letter:X" and "number:7"."""
    c = bpy.data.curves.new("symbol", "FONT")
    c.body, c.align_x, c.size, c.extrude, c.bevel_depth, c.bevel_resolution = text, "CENTER", 2.4, .22, .05, 3
    try:
        c.font = bpy.data.fonts.load(FONT_PATH, check_existing=True)
    except RuntimeError:
        pass
    colors = ["primary", "accent", "green"]
    c.materials.append(k.m.get(colors[sum(map(ord, text)) % 3], "gloss"))
    ob = bpy.data.objects.new("symbol", c)
    ob.rotation_euler = FRONT
    bpy.context.scene.collection.objects.link(ob)
    k.parts.append(ob)


FONT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "fonts", "Vazirmatn-ExtraBold.ttf")


OBJECTS = {f.__name__: f for f in (
    phone, laptop, coins, coin, clock, bulb, rocket, book, tea, house, heart, star, gear, camera, lock,
    trophy, battery, chat, magnifier, gift, plant, robot, mic, car, bag, pizza, globe,
    tooth, toothbrush, stethoscope, pills, thermometer, medkit, clipboard, water, calendar,
    apple, ball, cat, duck, fish, sun, moon, tree, crayon,
    tablet, arch, malwiya, ziggurat, gate, roundcity, pencil, plank, jeans, crown, brick, fire, sand, window, coffee, orange, ship)}


def _import_model(path):
    before = set(bpy.data.objects)
    ext = os.path.splitext(path)[1].lower()
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=path)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext == ".blend":
        with bpy.data.libraries.load(path) as (src, dst):
            dst.objects = src.objects
        for ob in dst.objects:
            if ob and ob.type not in ("CAMERA", "LIGHT"):
                bpy.context.scene.collection.objects.link(ob)
    new = [o for o in bpy.data.objects if o not in before and o.type not in ("CAMERA", "LIGHT")]
    return [o for o in new if o.parent is None or o.parent not in new]


def empty(parent=None):
    ob = bpy.data.objects.new("root", None)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = parent
    return ob


def build(name, mats, size=2.2, models=None):
    """Returns (root, animations). The root sits on the floor, centred, `size` units big."""
    kit = Kit(mats)
    custom = (models or {}).get(name)
    if custom:
        kit.parts = _import_model(custom)
    elif name.startswith(("letter:", "number:")):
        symbol(kit, name.split(":", 1)[1])
    else:
        OBJECTS[name](kit)
    bpy.context.view_layer.update()
    lo, hi = Vector((1e9,) * 3), Vector((-1e9,) * 3)

    def visit(ob):
        if ob.type in ("MESH", "FONT"):
            for c in ob.bound_box:
                p = ob.matrix_world @ Vector(c)
                for i in range(3):
                    lo[i], hi[i] = min(lo[i], p[i]), max(hi[i], p[i])
        for ch in ob.children:
            visit(ch)

    for p in kit.parts:
        visit(p)
    root, norm = empty(), None
    norm = empty(root)
    s = size / max(max(hi - lo), 1e-6)
    norm.scale = (s, s, s)
    norm.location = (-(lo.x + hi.x) / 2 * s, -(lo.y + hi.y) / 2 * s, -lo.z * s)
    for p in kit.parts:
        p.parent = norm
    return root, kit.anims, (hi - lo) * s


def copy_tree(root):
    """Cheap copy that shares the meshes."""
    def dup(ob, parent):
        new = ob.copy()
        bpy.context.scene.collection.objects.link(new)
        new.parent = parent
        for ch in ob.children:
            dup(ch, new)
        return new
    return dup(root, None)
