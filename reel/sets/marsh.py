"""A night in the Iraqi marshes, built from nothing in Blender: water with real waves, thousands of reeds,
a reed guest house (mudhif) glowing far away, palms, the moon, low mist, and two eyes that open in the reeds.

    blender -b -P marsh.py -- OUT_DIR SECONDS WIDTH HEIGHT SAMPLES [FPS] [FIRST LAST STEP]
Options (SET_OPTIONS): "eyes": false for no eyes in the reeds.
"""
import math
import os
import random
import sys

import json

import bpy  # noqa: I001 (bpy first: as a Python module it brings bmesh and mathutils)
import bmesh
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = argv[0] if len(argv) > 0 else "/tmp/marsh/"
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
rnd = random.Random(7)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
col = scene.collection


# -- helpers ---------------------------------------------------------------------
def material(name, color=(0.5, 0.5, 0.5), rough=0.5, emit=None, strength=0.0, translucent=0.0, ior=1.45, vary=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    out = nt.nodes["Material Output"]
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["IOR"].default_value = ior
    if vary:
        # every copy of an object gets a slightly different colour, like real plants
        info = nt.nodes.new("ShaderNodeObjectInfo")
        hsv = nt.nodes.new("ShaderNodeHueSaturation")
        hsv.inputs["Color"].default_value = (*color, 1)
        mapr = nt.nodes.new("ShaderNodeMapRange")
        mapr.inputs["To Min"].default_value = 1 - vary
        mapr.inputs["To Max"].default_value = 1 + vary
        nt.links.new(info.outputs["Random"], mapr.inputs["Value"])
        nt.links.new(mapr.outputs["Result"], hsv.inputs["Value"])
        nt.links.new(hsv.outputs["Color"], bsdf.inputs["Base Color"])
    if emit is not None:
        bsdf.inputs["Emission Color"].default_value = (*emit, 1)
        bsdf.inputs["Emission Strength"].default_value = strength
    if translucent:
        tr = nt.nodes.new("ShaderNodeBsdfTranslucent")
        tr.inputs["Color"].default_value = (color[0] * 1.4, color[1] * 1.3, color[2], 1)
        mix = nt.nodes.new("ShaderNodeMixShader")
        mix.inputs["Fac"].default_value = translucent
        nt.links.new(bsdf.outputs["BSDF"], mix.inputs[1])
        nt.links.new(tr.outputs["BSDF"], mix.inputs[2])
        nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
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


def mesh_object(name, bm, mat=None):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    if mat:
        me.materials.append(mat)
    for p in me.polygons:
        p.use_smooth = True
    return ob


def plane(name, sx, sy, loc, mat=None):
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
    bmesh.ops.scale(bm, vec=(sx, sy, 1), verts=bm.verts)
    ob = mesh_object(name, bm, mat)
    ob.location = loc
    return ob


# -- render settings -----------------------------------------------------------
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = SAMPLES
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.04
scene.cycles.use_denoising = True
try:
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
except Exception:
    pass
scene.cycles.max_bounces = 4
scene.cycles.diffuse_bounces = 2
scene.cycles.glossy_bounces = 2
scene.cycles.transmission_bounces = 2
scene.cycles.volume_bounces = 0
scene.cycles.caustics_reflective = False
scene.cycles.caustics_refractive = False
scene.cycles.volume_step_rate = 3.0
scene.cycles.blur_glossy = 1.0
if os.environ.get("ENGINE", "").upper().startswith("EEVEE"):
    scene.render.engine = "BLENDER_EEVEE_NEXT"
    ee = scene.eevee
    for attr, val in (("taa_render_samples", SAMPLES), ("use_raytracing", True), ("ray_tracing_method", "SCREEN"),
                      ("use_shadows", True), ("shadow_ray_count", 2), ("shadow_step_count", 8),
                      ("volumetric_tile_size", "4"), ("volumetric_samples", 64), ("use_volumetric_shadows", True),
                      ("fast_gi_method", "GLOBAL_ILLUMINATION"), ("use_fast_gi", True)):
        try:
            setattr(ee, attr, val)
        except Exception as e:
            print("eevee:", attr, e)
    try:
        ee.ray_tracing_options.resolution_scale = "1"
    except Exception:
        pass
scene.render.resolution_x, scene.render.resolution_y = WIDTH, HEIGHT
scene.render.resolution_percentage = 100
scene.render.fps = FPS
scene.frame_start, scene.frame_end = FIRST, LAST
scene.frame_step = STEP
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
scene.view_settings.exposure = 0.0

# -- sky: deep blue, stars, mist -------------------------------------------------
world = bpy.data.worlds.new("night")
scene.world = world
world.use_nodes = True
wn = world.node_tree
bg = wn.nodes["Background"]
tc = wn.nodes.new("ShaderNodeTexCoord")
sep = wn.nodes.new("ShaderNodeSeparateXYZ")
ramp = wn.nodes.new("ShaderNodeValToRGB")
ramp.color_ramp.elements[0].position = 0.0
ramp.color_ramp.elements[0].color = (0.045, 0.060, 0.100, 1)
ramp.color_ramp.elements[1].position = 0.35
ramp.color_ramp.elements[1].color = (0.003, 0.004, 0.011, 1)
wn.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
wn.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
vor = wn.nodes.new("ShaderNodeTexVoronoi")
vor.inputs["Scale"].default_value = 420
vor.feature = "F1"
star = wn.nodes.new("ShaderNodeMapRange")
star.inputs["From Min"].default_value = 0.0
star.inputs["From Max"].default_value = 0.035
star.inputs["To Min"].default_value = 0.6
star.inputs["To Max"].default_value = 0.0
wn.links.new(tc.outputs["Generated"], vor.inputs["Vector"])
wn.links.new(vor.outputs["Distance"], star.inputs["Value"])
mask = wn.nodes.new("ShaderNodeMapRange")  # no stars near the horizon
mask.inputs["From Min"].default_value = 0.02
mask.inputs["From Max"].default_value = 0.25
wn.links.new(sep.outputs["Z"], mask.inputs["Value"])
mul = wn.nodes.new("ShaderNodeMath")
mul.operation = "MULTIPLY"
wn.links.new(star.outputs["Result"], mul.inputs[0])
wn.links.new(mask.outputs["Result"], mul.inputs[1])
add = wn.nodes.new("ShaderNodeMix")
add.data_type = "RGBA"
add.blend_type = "ADD"
add.inputs["Factor"].default_value = 1.0
wn.links.new(ramp.outputs["Color"], add.inputs[6])
wn.links.new(mul.outputs["Value"], add.inputs[7])
wn.links.new(add.outputs[2], bg.inputs["Color"])
bg.inputs["Strength"].default_value = 1.0
world.mist_settings.start = 10
world.mist_settings.depth = 110
world.mist_settings.falloff = "QUADRATIC"

# -- water with small real waves ---------------------------------------------------
water_mat = material("water", (0.006, 0.009, 0.008), rough=0.04, ior=1.33)
water = plane("water", 2, 2, (0, 40, 0), water_mat)
oc = water.modifiers.new("ocean", "OCEAN")
oc.geometry_mode = "GENERATE"
oc.resolution = 9
try:
    oc.viewport_resolution = 3
except Exception:
    pass
oc.spatial_size = 50
oc.repeat_x, oc.repeat_y = 6, 6
oc.wave_scale = 0.9
oc.choppiness = 1.0
oc.wind_velocity = 4.0
oc.use_normals = True
oc.time = 1.0
oc.keyframe_insert("time", frame=1)
oc.time = 1.0 + SECONDS * 0.9
oc.keyframe_insert("time", frame=FRAMES)
water.location = (0, 60, 0)
flat = plane("flat_water", 600, 600, (0, 100, -0.03), water_mat)  # still water beyond the waves

# -- mud banks under the reeds -------------------------------------------------
mud = material("mud", (0.012, 0.010, 0.007), rough=0.9)
bm = bmesh.new()  # a low island of mud, with an uneven edge
bmesh.ops.create_circle(bm, cap_ends=True, segments=40, radius=1)
for v in bm.verts:
    a = math.atan2(v.co.y, v.co.x)
    r = 1 + 0.12 * math.sin(3 * a) + 0.07 * math.sin(7 * a + 1)
    v.co.x *= 16 * r
    v.co.y *= 9 * r
island = mesh_object("island", bm, mud)
island.location = (0, 60, 0.03)

# -- reeds ---------------------------------------------------------------------------
reed_mat = material("reed", (0.30, 0.22, 0.10), rough=0.55, translucent=0.35, vary=0.35)
plume_mat = material("plume", (0.22, 0.15, 0.08), rough=0.8, translucent=0.5, vary=0.3)


def reed_mesh(height, bend, plume):
    bm = bmesh.new()
    segs = 7
    ring = []
    for i in range(segs + 1):
        t = i / segs
        r = 0.014 * (1 - 0.85 * t) + 0.0015
        z = height * t
        x = bend * t * t
        cur = [bm.verts.new((x + r * math.cos(a), r * math.sin(a), z))
               for a in [k * 2 * math.pi / 5 for k in range(5)]]
        if ring:
            for k in range(5):
                bm.faces.new((ring[k], ring[(k + 1) % 5], cur[(k + 1) % 5], cur[k]))
        ring = cur
    # two long leaves
    for side in (1, -1):
        base = height * rnd.uniform(0.25, 0.5)
        pts = []
        for i in range(6):
            t = i / 5
            pts.append((side * (0.05 + 0.45 * t), 0.0, base + 0.5 * t - 0.35 * t * t))
        vs = []
        for i, p in enumerate(pts):
            w = 0.018 * (1 - i / 6)
            vs.append((bm.verts.new((p[0], -w, p[2])), bm.verts.new((p[0], w, p[2]))))
        for i in range(len(vs) - 1):
            bm.faces.new((vs[i][0], vs[i + 1][0], vs[i + 1][1], vs[i][1]))
    me = bpy.data.meshes.new("reed")
    bm.to_mesh(me)
    bm.free()
    me.materials.append(reed_mat)
    if plume:
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=8, v_segments=6, radius=1)
        bmesh.ops.scale(bm, vec=(0.028, 0.02, 0.2), verts=bm.verts)
        bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=__import__("mathutils").Matrix.Rotation(0.55, 3, "Y"))
        bmesh.ops.translate(bm, vec=(bend + 0.09, 0, height + 0.1), verts=bm.verts)
        pm = bpy.data.meshes.new("plume")
        bm.to_mesh(pm)
        bm.free()
        pm.materials.append(plume_mat)
        tmp1 = bpy.data.objects.new("t1", me)
        tmp2 = bpy.data.objects.new("t2", pm)
        col.objects.link(tmp1)
        col.objects.link(tmp2)
        bpy.ops.object.select_all(action="DESELECT")
        tmp1.select_set(True)
        tmp2.select_set(True)
        bpy.context.view_layer.objects.active = tmp1
        bpy.ops.object.join()
        me = tmp1.data
        col.objects.unlink(tmp1)
    for p in me.polygons:
        p.use_smooth = True
    return me


variants = [reed_mesh(rnd.uniform(2.2, 3.4), rnd.uniform(0.05, 0.45), i % 2 == 0) for i in range(8)]
reeds = bpy.data.collections.new("reeds")
col.children.link(reeds)


def scatter(n, x0, x1, y0, y1, smin=0.8, smax=1.25, edge=None):
    for _ in range(n):
        x, y = rnd.uniform(x0, x1), rnd.uniform(y0, y1)
        if edge and abs(x) < edge(y):
            continue
        if (x - 1.95) ** 2 + (y - 18.4) ** 2 < 0.5:  # a small gap for the eyes
            continue
        ob = bpy.data.objects.new("r", rnd.choice(variants))
        ob.location = (x, y, 0.05)
        s = rnd.uniform(smin, smax)
        ob.scale = (s, s, s * rnd.uniform(0.85, 1.15))
        ob.rotation_euler = (rnd.uniform(-0.12, 0.12), rnd.uniform(-0.12, 0.12), rnd.uniform(0, 2 * math.pi))
        reeds.objects.link(ob)


channel = lambda y: 1.8 + 0.3 * math.sin(y * 0.4) + (0 if y < 9 else min((y - 9) * 0.9, 16))  # noqa: E731
scatter(15000, -14, 14, -8, 12, edge=channel)
scatter(9000, -42, 42, 12, 48, 1.0, 1.4, edge=channel)
scatter(5000, -45, 45, 48, 110, 1.0, 1.6, edge=lambda y: 17.0 if y < 50 else (9.0 if y < 64 else 0))
scatter(2500, -60, 60, 110, 150, 1.4, 2.0)

# -- the mudhif: a reed guest house glowing far away -----------------------------------
straw = material("straw", (0.09, 0.065, 0.035), rough=0.9)
bm = bmesh.new()
bmesh.ops.create_cone(bm, cap_ends=True, segments=48, radius1=3.6, radius2=3.6, depth=12)
bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=__import__("mathutils").Matrix.Rotation(math.pi / 2, 3, "Y"))
geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
bmesh.ops.bisect_plane(bm, geom=geom, plane_co=(0, 0, 0), plane_no=(0, 0, 1), clear_inner=True)
mudhif = mesh_object("mudhif", bm, straw)
mudhif.scale = (1.0, 1.0, 1.25)
mudhif.location = (0, 58, 0.03)
mudhif.rotation_euler = (0, 0, math.radians(-32))
glow_mat, glow_node = emission("glow", (1.0, 0.52, 0.22), 9.0)


def on_mudhif(ob, x, y, z):
    """Places a part of the mudhif in its own frame, so it turns with the house."""
    ob.parent = mudhif
    ob.location = (x, y, z / 1.25)


door = plane("door", 1.1, 1.0, (0, 0, 0), glow_mat)
door.rotation_euler = (math.pi / 2, 0, 0)
door.scale = (1.0, 1.5, 1.0)
on_mudhif(door, 0.0, -3.53, 0.95)
for i in range(-5, 6):  # light coming through the reed lattice along the wall
    if i == 0:
        continue
    w = plane("lat", 0.14, 0.2, (0, 0, 0), glow_mat)
    w.rotation_euler = (math.pi / 2, 0, 0)
    on_mudhif(w, i * 0.95, -3.43, 1.55)
inside = bpy.data.lights.new("inside", "POINT")
inside.energy = 2500
inside.color = (1.0, 0.55, 0.25)
inside.shadow_soft_size = 0.5
li = bpy.data.objects.new("inside", inside)
col.objects.link(li)
on_mudhif(li, 0, 0, 1.6)
spill = bpy.data.lights.new("spill", "SPOT")
spill.energy = 3000
spill.color = (1.0, 0.5, 0.2)
spill.spot_size = 1.3
spill.spot_blend = 0.7
sl = bpy.data.objects.new("spill", spill)
col.objects.link(sl)
on_mudhif(sl, 0, -3.9, 1.0)
sl.rotation_euler = (math.radians(80), 0, math.radians(180))

# -- palms on the island ---------------------------------------------------------------
dark = material("palm", (0.015, 0.012, 0.008), rough=0.9)


def palm(x, y, h, lean):
    bm = bmesh.new()
    segs = 10
    prev = None
    for i in range(segs + 1):
        t = i / segs
        cx, cz = lean * t * t * h, h * t
        r = 0.32 - 0.1 * t
        cur = [bm.verts.new((cx + r * math.cos(a), r * math.sin(a), cz)) for a in [k * math.pi / 3 for k in range(6)]]
        if prev:
            for k in range(6):
                bm.faces.new((prev[k], prev[(k + 1) % 6], cur[(k + 1) % 6], cur[k]))
        prev = cur
    top = Vector((lean * h, 0, h))
    for k in range(22):
        ang = k * 2 * math.pi / 22 + rnd.uniform(-0.12, 0.12)
        droop = rnd.uniform(0.45, 1.5)
        length = rnd.uniform(3.8, 5.4)
        d = Vector((math.cos(ang), math.sin(ang), 0))
        side = Vector((-d.y, d.x, 0))
        rows = []
        for i in range(9):
            t = i / 8
            p = top + d * (length * t) + Vector((0, 0, 1.4 * t - droop * 3.0 * t * t))
            w = 0.55 * math.sin(math.pi * min(t * 1.15, 1.0)) + 0.03
            rows.append((bm.verts.new(p - side * w), bm.verts.new(p), bm.verts.new(p + side * w)))
        for i in range(8):
            a, b = rows[i], rows[i + 1]
            bm.faces.new((a[0], b[0], b[1], a[1]))
            bm.faces.new((a[1], b[1], b[2], a[2]))
    ob = mesh_object("palm", bm, dark)
    ob.location = (x, y, 0.07)
    ob.rotation_euler = (0, 0, rnd.uniform(0, 2 * math.pi))


for (x, y, h, lean) in ((-8, 64, 12.5, 0.12), (-13, 70, 14, -0.08), (7, 66, 11.5, -0.1), (12, 72, 15, 0.07),
                        (18, 69, 12, 0.1), (-19, 74, 13.5, 0.05), (3, 76, 16, 0.02), (-4, 80, 14, -0.05)):
    palm(x, y, h, lean)

# -- the moon and its light ------------------------------------------------------------------
moon_mat, _ = emission("moon", (0.85, 0.9, 1.0), 14.0)
bm = bmesh.new()
bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=16, radius=7)
moon = mesh_object("moon", bm, moon_mat)
moon.location = (-34, 330, 72)
moon.visible_shadow = False
sun = bpy.data.lights.new("moonlight", "SUN")
sun.energy = 1.4
sun.color = (0.62, 0.74, 1.0)
sun.angle = math.radians(0.6)
so = bpy.data.objects.new("moonlight", sun)
so.rotation_euler = (math.radians(-77), 0, math.radians(6))  # from behind, low: reeds get a silver rim
col.objects.link(so)
fill = bpy.data.lights.new("fill", "SUN")
fill.energy = 0.3
fill.color = (0.4, 0.5, 0.8)
fo = bpy.data.objects.new("fill", fill)
fo.rotation_euler = (math.radians(70), 0, math.radians(15))
col.objects.link(fo)

# -- low mist over the water ----------------------------------------------------------------
fog = bpy.data.materials.new("mist")
fog.use_nodes = True
fn = fog.node_tree
fn.nodes.remove(fn.nodes["Principled BSDF"])
vol = fn.nodes.new("ShaderNodeVolumePrincipled")
vol.inputs["Color"].default_value = (0.75, 0.82, 0.95, 1)
vol.inputs["Density"].default_value = 0.01
vol.inputs["Anisotropy"].default_value = 0.45
grad = fn.nodes.new("ShaderNodeTexCoord")
sepz = fn.nodes.new("ShaderNodeSeparateXYZ")
fall = fn.nodes.new("ShaderNodeMapRange")  # thick on the water, thin higher up
fall.inputs["From Min"].default_value = 0.0
fall.inputs["From Max"].default_value = 1.0
fall.inputs["To Min"].default_value = 0.018
fall.inputs["To Max"].default_value = 0.0
fn.links.new(grad.outputs["Generated"], sepz.inputs["Vector"])
fn.links.new(sepz.outputs["Z"], fall.inputs["Value"])
fn.links.new(fall.outputs["Result"], vol.inputs["Density"])
fn.links.new(vol.outputs["Volume"], fn.nodes["Material Output"].inputs["Volume"])
bm = bmesh.new()
bmesh.ops.create_cube(bm, size=1)
box = mesh_object("mistbox", bm, fog)
box.scale = (70, 160, 5)
box.location = (0, 60, 2.4)
if os.environ.get("NO_VOLUME"):
    bpy.data.objects.remove(box)

# -- two eyes in the reeds ------------------------------------------------------------------------
eye_mat, eye_node = emission("eyes", (1.0, 0.55, 0.08), 0.0)
for dx in (-0.08, 0.08):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=10, v_segments=8, radius=0.06)
    bmesh.ops.scale(bm, vec=(1.0, 0.6, 0.55), verts=bm.verts)
    e = mesh_object("eye", bm, eye_mat)
    e.location = (1.95 + dx, 19.0, 1.4)
    e.visible_shadow = False
on = int(FRAMES * 0.55) if OPT.get("eyes", True) else FRAMES + 10
for f, v in ((1, 0.0), (on, 0.0), (on + 6, 80.0), (int(FRAMES * 0.8), 80.0), (int(FRAMES * 0.8) + 2, 0.0),
             (int(FRAMES * 0.8) + 5, 80.0), (FRAMES, 80.0)):
    eye_node.inputs["Strength"].default_value = v
    eye_node.inputs["Strength"].keyframe_insert("default_value", frame=f)

# -- camera: a slow glide down the channel, as if from a boat ------------------------------------------
cam_data = bpy.data.cameras.new("cam")
cam_data.lens = 17
cam_data.sensor_fit = "VERTICAL"
cam_data.sensor_height = 24
cam_data.dof.use_dof = True
cam_data.dof.focus_distance = 22
cam_data.dof.aperture_fstop = 4.0
cam = bpy.data.objects.new("cam", cam_data)
col.objects.link(cam)
scene.camera = cam
cam.location = (0.4, -4.0, 1.05)
cam.rotation_euler = (math.radians(92.5), 0, math.radians(1.5))
cam.keyframe_insert("location", frame=1)
cam.keyframe_insert("rotation_euler", frame=1)
cam.location = (-0.1, 4.5, 1.2)
cam.rotation_euler = (math.radians(93.0), 0, math.radians(-1.0))
cam.keyframe_insert("location", frame=FRAMES)
cam.keyframe_insert("rotation_euler", frame=FRAMES)
try:
    fcs = cam.animation_data.action.fcurves
    for fc in fcs:
        for k in fc.keyframe_points:
            k.interpolation = "SINE"
            k.easing = "EASE_IN_OUT"
        if fc.data_path == "rotation_euler":  # a gentle sway, like a boat on water
            m = fc.modifiers.new("NOISE")
            m.scale = 55
            m.strength = 0.006
            m.phase = rnd.uniform(0, 100)
        if fc.data_path == "location" and fc.array_index == 2:
            m = fc.modifiers.new("NOISE")
            m.scale = 45
            m.strength = 0.04
except Exception as e:  # newer Blender versions keep curves elsewhere; the move still works without sway
    print("no sway:", e)

# -- a lantern hanging at the front of the boat, and a fire in front of the mudhif ------------------------
lamp_mat, _ = emission("lantern", (1.0, 0.6, 0.25), 25.0)
bm = bmesh.new()
bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=8, radius=0.045)
lantern = mesh_object("lantern", bm, lamp_mat)
lantern.parent = cam
lantern.location = (0.42, -0.62, -2.3)
lantern.visible_shadow = False
lantern.visible_camera = False
lamp = bpy.data.lights.new("lantern", "POINT")
lamp.energy = 70
lamp.color = (1.0, 0.58, 0.26)
lamp.shadow_soft_size = 0.06
lo = bpy.data.objects.new("lantern_light", lamp)
lo.parent = cam
lo.location = (0.42, -0.62, -2.3)
col.objects.link(lo)
fire = bpy.data.lights.new("fire", "POINT")
fire.energy = 1500
fire.color = (1.0, 0.45, 0.15)
fire.shadow_soft_size = 0.4
fi = bpy.data.objects.new("fire", fire)
fi.location = (2.5, 51.5, 0.5)
col.objects.link(fi)
try:  # the fire flickers
    fire.keyframe_insert("energy", frame=1)
    for fc in fire.animation_data.action.fcurves:
        m = fc.modifiers.new("NOISE")
        m.scale = 3
        m.strength = 600
except Exception as e:
    print("no flicker:", e)

# -- compositing: mist by distance, glow around lights -------------------------------------------------
vl = scene.view_layers[0]
vl.use_pass_mist = True
scene.use_nodes = True
tree = scene.node_tree
for n in list(tree.nodes):
    tree.nodes.remove(n)
rl = tree.nodes.new("CompositorNodeRLayers")
comp = tree.nodes.new("CompositorNodeComposite")
mix = tree.nodes.new("CompositorNodeMixRGB")
mix.inputs[2].default_value = (0.040, 0.052, 0.080, 1)
fac = tree.nodes.new("CompositorNodeMath")
fac.operation = "MULTIPLY"
fac.inputs[1].default_value = 0.8
tree.links.new(rl.outputs["Mist"], fac.inputs[0])
tree.links.new(fac.outputs[0], mix.inputs[0])
tree.links.new(rl.outputs["Image"], mix.inputs[1])
last = mix.outputs[0]
try:
    glare = tree.nodes.new("CompositorNodeGlare")
    for attr, val in (("glare_type", "FOG_GLOW"), ("quality", "HIGH"), ("threshold", 0.9), ("size", 8), ("mix", -0.55)):
        try:
            setattr(glare, attr, val)
        except Exception:
            pass
    for name, val in (("Threshold", 0.9), ("Highlights Threshold", 0.9), ("Strength", 0.45), ("Size", 0.7)):
        if name in glare.inputs:
            try:
                glare.inputs[name].default_value = val
            except Exception:
                pass
    tree.links.new(last, glare.inputs[0])
    last = glare.outputs[0]
except Exception as e:
    print("no glare:", e)
tree.links.new(last, comp.inputs["Image"])

print("built: %d objects, frames %d-%d of %d at %dx%d, %d samples" % (len(bpy.data.objects), FIRST, LAST, FRAMES, WIDTH, HEIGHT, SAMPLES))
bpy.ops.render.render(animation=True)
