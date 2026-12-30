"""An old scholar's desk at night: an open manuscript lit by one candle, dust in the air, books, a window with
moonlight. The pages can show a real picture (for example a page of the Voynich manuscript).

    blender -b -P desk.py -- OUT_DIR SECONDS WIDTH HEIGHT SAMPLES [FPS] [FIRST LAST STEP]
Options (SET_OPTIONS): "pages": two pictures for the open book ("File:..." on Wikimedia Commons).
"""
import math
import os
import random
import sys

import json

import bpy  # noqa: I001 (bpy first: as a Python module it brings bmesh and mathutils)
import bmesh
from mathutils import Matrix

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = argv[0] if len(argv) > 0 else "/tmp/desk/"
SECONDS = float(argv[1]) if len(argv) > 1 else 5.0
WIDTH = int(argv[2]) if len(argv) > 2 else 1080
HEIGHT = int(argv[3]) if len(argv) > 3 else 1920
SAMPLES = int(argv[4]) if len(argv) > 4 else 32
FPS = int(argv[5]) if len(argv) > 5 else 30
FRAMES = max(int(round(SECONDS * FPS)), 1)
FIRST = int(argv[6]) if len(argv) > 6 else 1
LAST = int(argv[7]) if len(argv) > 7 else FRAMES
STEP = int(argv[8]) if len(argv) > 8 else 1

OPT = json.loads(os.environ.get("SET_OPTIONS") or "{}")
PAGES = list(OPT.get("page_paths") or []) + [""] * 2
LEFT, RIGHT = PAGES[0], PAGES[1] or PAGES[0]
rnd = random.Random(3)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
col = scene.collection


def principled(name, color, rough=0.5, image=None, bump=0.0, scale=1.0, sss=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Roughness"].default_value = rough
    if sss:
        bsdf.inputs["Subsurface Weight"].default_value = sss
    tc = nt.nodes.new("ShaderNodeTexCoord")
    if image and os.path.exists(image):
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(image)
        tex.extension = "CLIP"
        nt.links.new(tc.outputs["UV"], tex.inputs["Vector"])
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    if bump:
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 40 * scale
        noise.inputs["Detail"].default_value = 8
        b = nt.nodes.new("ShaderNodeBump")
        b.inputs["Strength"].default_value = bump
        nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
        nt.links.new(noise.outputs["Fac"], b.inputs["Height"])
        nt.links.new(b.outputs["Normal"], bsdf.inputs["Normal"])
        # a little colour variation too, so nothing looks plastic
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = (color[0] * 0.6, color[1] * 0.6, color[2] * 0.6, 1)
        ramp.color_ramp.elements[1].color = (min(color[0] * 1.3, 1), min(color[1] * 1.3, 1), min(color[2] * 1.3, 1), 1)
        noise2 = nt.nodes.new("ShaderNodeTexNoise")
        noise2.inputs["Scale"].default_value = 6 * scale
        noise2.inputs["Detail"].default_value = 4
        nt.links.new(tc.outputs["Object"], noise2.inputs["Vector"])
        nt.links.new(noise2.outputs["Fac"], ramp.inputs["Fac"])
        if not (image and os.path.exists(image)):
            nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    return m


def wood(name, color=(0.16, 0.08, 0.035), rough=0.45):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = rough
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.0, 14.0, 1.0)  # long grain
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "RINGS"
    wave.inputs["Scale"].default_value = 3.0
    wave.inputs["Distortion"].default_value = 9.0
    wave.inputs["Detail"].default_value = 6.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (color[0] * 0.55, color[1] * 0.5, color[2] * 0.5, 1)
    ramp.color_ramp.elements[1].color = (color[0] * 1.25, color[1] * 1.2, color[2] * 1.15, 1)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], wave.inputs["Vector"])
    nt.links.new(wave.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    b = nt.nodes.new("ShaderNodeBump")
    b.inputs["Strength"].default_value = 0.15
    nt.links.new(wave.outputs["Fac"], b.inputs["Height"])
    nt.links.new(b.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def emission(name, color, strength):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.remove(nt.nodes["Principled BSDF"])
    e = nt.nodes.new("ShaderNodeEmission")
    e.inputs["Color"].default_value = (*color, 1)
    e.inputs["Strength"].default_value = strength
    nt.links.new(e.outputs["Emission"], nt.nodes["Material Output"].inputs["Surface"])
    return m, e


def obj(name, bm, mat=None, smooth=True):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    col.objects.link(o)
    if mat:
        me.materials.append(mat)
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    return o


def box(name, sx, sy, sz, loc, mat, rot=(0, 0, 0)):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    bmesh.ops.scale(bm, vec=(sx, sy, sz), verts=bm.verts)
    o = obj(name, bm, mat, smooth=False)
    o.location = loc
    o.rotation_euler = rot
    bev = o.modifiers.new("bevel", "BEVEL")
    bev.width = min(sx, sy, sz) * 0.08
    bev.segments = 2
    return o


# -- render ---------------------------------------------------------------------------
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = SAMPLES
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.04
scene.cycles.use_denoising = True
scene.cycles.max_bounces = 5
scene.cycles.diffuse_bounces = 3
scene.cycles.glossy_bounces = 2
scene.cycles.volume_bounces = 0
scene.cycles.caustics_reflective = False
scene.cycles.caustics_refractive = False
scene.cycles.volume_step_rate = 4.0
scene.cycles.blur_glossy = 1.0
scene.render.resolution_x, scene.render.resolution_y = WIDTH, HEIGHT
scene.render.fps = FPS
scene.frame_start, scene.frame_end, scene.frame_step = FIRST, LAST, STEP
scene.render.image_settings.file_format = "JPEG"
scene.render.image_settings.quality = 93
scene.render.filepath = os.path.join(OUT, "f_")
scene.render.use_persistent_data = True
for vt, look in (("AgX", "AgX - Medium High Contrast"), ("Filmic", "Medium High Contrast")):
    try:
        scene.view_settings.view_transform = vt
        scene.view_settings.look = look
        break
    except Exception:
        continue

world = bpy.data.worlds.new("dark")
scene.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.004, 0.005, 0.008, 1)

# -- the room -------------------------------------------------------------------------------
plaster = principled("plaster", (0.20, 0.17, 0.13), rough=0.95, bump=0.35, scale=0.5)
floor_wood = wood("floor", (0.10, 0.06, 0.03), 0.6)
box("floor", 8, 8, 0.1, (0, 0, -0.05), floor_wood)
box("back_wall", 8, 0.2, 4, (0, 1.6, 2.0), plaster)
box("left_wall", 0.2, 8, 4, (-2.2, 0, 2.0), plaster)
# a window in the left wall: moonlight comes in as a pale beam
window_glow, _ = emission("night_window", (0.35, 0.45, 0.8), 2.0)
win = box("window", 0.05, 0.7, 1.0, (-2.09, 0.4, 2.1), window_glow)
for z in (1.75, 2.1, 2.45):
    box("bar", 0.06, 0.72, 0.03, (-2.06, 0.4, z), wood("bar_wood", (0.05, 0.03, 0.02)))
moon = bpy.data.lights.new("moonbeam", "SPOT")
moon.energy = 900
moon.color = (0.55, 0.65, 1.0)
moon.spot_size = math.radians(28)
moon.spot_blend = 0.3
moon.shadow_soft_size = 0.05
mo = bpy.data.objects.new("moonbeam", moon)
mo.location = (-3.6, 0.6, 3.1)
mo.rotation_euler = (0, math.radians(-62), math.radians(-8))
col.objects.link(mo)

# -- the desk, the book, the candle ------------------------------------------------------------------
desk_wood = wood("desk", (0.17, 0.085, 0.035), 0.38)
box("desk_top", 1.9, 0.95, 0.06, (0, 0.55, 0.78), desk_wood)
for x in (-0.88, 0.88):
    for y in (0.15, 0.95):
        box("leg", 0.07, 0.07, 0.75, (x, y, 0.38), desk_wood)

leather = principled("leather", (0.11, 0.045, 0.02), rough=0.55, bump=0.25, scale=2)
box("cover", 0.57, 0.375, 0.012, (0, 0.5, 0.816), leather)
paper = principled("paper_edge", (0.55, 0.47, 0.33), rough=0.9, bump=0.4, scale=8)
for side in (-1, 1):  # the stack of pages under the open ones
    box("block", 0.255, 0.335, 0.022, (side * 0.135, 0.5, 0.832), paper)


def page(name, side, image):
    """One page of the open book, curving up from the spine."""
    bm = bmesh.new()
    nx, ny = 18, 10
    uv_layer = bm.loops.layers.uv.new("UVMap")
    grid = []
    for i in range(nx + 1):
        t = i / nx
        x = side * 0.26 * t
        z = 0.022 * math.sin(math.pi * t ** 0.7) + 0.006 * (1 - t)
        row = []
        for j in range(ny + 1):
            u = j / ny
            row.append(bm.verts.new((x, -0.17 + 0.34 * u, z)))
        grid.append(row)
    for i in range(nx):
        for j in range(ny):
            f = bm.faces.new((grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]))
            for loop, (a, b) in zip(f.loops, ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))):
                u = a / nx if side > 0 else 1 - a / nx
                loop[uv_layer].uv = (u, b / ny)
    mat = principled(name, (0.62, 0.52, 0.36), rough=0.8, image=image, sss=0.05)
    o = obj(name, bm, mat)
    o.location = (0, 0.5, 0.843)
    return o


page("left_page", -1, LEFT)
page("right_page", 1, RIGHT)

wax = principled("wax", (0.75, 0.65, 0.5), rough=0.35, sss=0.4)
bm = bmesh.new()
bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=0.022, radius2=0.022, depth=0.16)
candle = obj("candle", bm, wax)
candle.location = (0.2, 0.86, 0.89)
flame_mat, flame_node = emission("flame", (1.0, 0.62, 0.22), 60.0)
bm = bmesh.new()
bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=10, radius=1)
bmesh.ops.scale(bm, vec=(0.007, 0.007, 0.02), verts=bm.verts)
flame = obj("flame", bm, flame_mat)
flame.location = (0.2, 0.86, 0.995)
flame.visible_shadow = False
fl = bpy.data.lights.new("candle", "POINT")
fl.energy = 6.0
fl.color = (1.0, 0.55, 0.22)
fl.shadow_soft_size = 0.01
flo = bpy.data.objects.new("candle", fl)
flo.location = (0.2, 0.86, 1.0)
col.objects.link(flo)
try:  # the candle flickers: light and flame together
    fl.keyframe_insert("energy", frame=1)
    for fc in fl.animation_data.action.fcurves:
        m = fc.modifiers.new("NOISE")
        m.scale = 2.5
        m.strength = 2.2
    flame.keyframe_insert("location", frame=1)
    for fc in flame.animation_data.action.fcurves:
        if fc.array_index < 2:
            m = fc.modifiers.new("NOISE")
            m.scale = 3
            m.strength = 0.0015
except Exception as e:
    print("no flicker:", e)

# books piled on the desk and on a shelf behind
cloth = [principled("binding%d" % i, c, rough=0.6, bump=0.2, scale=3) for i, c in enumerate(
    ((0.12, 0.03, 0.02), (0.05, 0.06, 0.03), (0.10, 0.07, 0.03), (0.04, 0.03, 0.05), (0.13, 0.09, 0.05)))]
z = 0.81
for i in range(4):
    h = rnd.uniform(0.04, 0.07)
    box("pile", rnd.uniform(0.22, 0.3), rnd.uniform(0.3, 0.36), h, (-0.62, 0.78, z + h / 2), rnd.choice(cloth),
        rot=(0, 0, rnd.uniform(-0.2, 0.2)))
    z += h
shelf_wood = wood("shelf", (0.12, 0.06, 0.03), 0.5)
for zz in (1.45, 1.95, 2.45):
    box("shelf", 1.6, 0.3, 0.04, (0.4, 1.38, zz), shelf_wood)
    x = -0.35
    while x < 1.15:
        w = rnd.uniform(0.03, 0.07)
        h = rnd.uniform(0.22, 0.34)
        box("book", w, 0.22, h, (x + w / 2, 1.35, zz + 0.02 + h / 2), rnd.choice(cloth),
            rot=(0, rnd.uniform(-0.06, 0.06), 0))
        x += w + 0.004

# -- dust in the air (a thin volume, only around the desk) ----------------------------------------
dust = bpy.data.materials.new("dust")
dust.use_nodes = True
dn = dust.node_tree
dn.nodes.remove(dn.nodes["Principled BSDF"])
vol = dn.nodes.new("ShaderNodeVolumePrincipled")
vol.inputs["Density"].default_value = 0.08
vol.inputs["Anisotropy"].default_value = 0.6
dn.links.new(vol.outputs["Volume"], dn.nodes["Material Output"].inputs["Volume"])
bm = bmesh.new()
bmesh.ops.create_cube(bm, size=1)
air = obj("air", bm, dust, smooth=False)
air.scale = (4.2, 3.2, 3.6)
air.location = (-0.1, 0.2, 1.8)
if os.environ.get("NO_VOLUME"):
    bpy.data.objects.remove(air)

# -- camera: a slow push in toward the pages ------------------------------------------------------------
cd = bpy.data.cameras.new("cam")
cd.lens = 32
cd.sensor_fit = "VERTICAL"
cd.sensor_height = 24
cd.dof.use_dof = True
cd.dof.aperture_fstop = 2.0
cam = bpy.data.objects.new("cam", cd)
col.objects.link(cam)
scene.camera = cam
target = bpy.data.objects.new("target", None)
target.location = (0.06, 0.55, 0.9)
col.objects.link(target)
cd.dof.focus_object = target
tr = cam.constraints.new("TRACK_TO")
tr.target = target
tr.track_axis = "TRACK_NEGATIVE_Z"
tr.up_axis = "UP_Y"
cam.location = (0.2, -0.62, 1.38)
cam.keyframe_insert("location", frame=1)
cam.location = (0.08, -0.22, 1.2)
cam.keyframe_insert("location", frame=FRAMES)
try:
    for fc in cam.animation_data.action.fcurves:
        for k in fc.keyframe_points:
            k.interpolation = "SINE"
            k.easing = "EASE_IN_OUT"
        m = fc.modifiers.new("NOISE")  # a hand-held feeling
        m.scale = 60
        m.strength = 0.004
except Exception as e:
    print("no sway:", e)

# -- glow around the flame ----------------------------------------------------------------------------
scene.use_nodes = True
tree = scene.node_tree
for n in list(tree.nodes):
    tree.nodes.remove(n)
rl = tree.nodes.new("CompositorNodeRLayers")
comp = tree.nodes.new("CompositorNodeComposite")
last = rl.outputs["Image"]
try:
    glare = tree.nodes.new("CompositorNodeGlare")
    for attr, val in (("glare_type", "FOG_GLOW"), ("quality", "HIGH"), ("threshold", 1.0), ("size", 8), ("mix", -0.6)):
        try:
            setattr(glare, attr, val)
        except Exception:
            pass
    tree.links.new(last, glare.inputs[0])
    last = glare.outputs[0]
except Exception as e:
    print("no glare:", e)
tree.links.new(last, comp.inputs["Image"])

print("built: %d objects, frames %d-%d of %d at %dx%d, %d samples" % (len(bpy.data.objects), FIRST, LAST, FRAMES, WIDTH, HEIGHT, SAMPLES))
bpy.ops.render.render(animation=True)
