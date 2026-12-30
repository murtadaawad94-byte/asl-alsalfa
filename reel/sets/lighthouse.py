"""NOT READY YET (too grey and flat in tests): do not use in an episode until it looks right.

A lighthouse on a rocky island in a storm at night: big waves, low clouds, lightning, and the lamp turning (or dark).

    blender -b -P lighthouse.py -- OUT_DIR SECONDS WIDTH HEIGHT SAMPLES [FPS] [FIRST LAST STEP]
Options (SET_OPTIONS): "light": false for a dark lighthouse (the lamp has gone out); "lightning": false for none;
"camera": "push" (slowly toward the island, the default) or "pass" (sideways along the waves).
"""
import json
import math
import os
import random
import sys

import bpy  # noqa: I001 (bpy first: as a Python module it brings bmesh and mathutils)
import bmesh

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = argv[0] if len(argv) > 0 else "/tmp/lighthouse/"
SECONDS = float(argv[1]) if len(argv) > 1 else 6.0
WIDTH = int(argv[2]) if len(argv) > 2 else 1080
HEIGHT = int(argv[3]) if len(argv) > 3 else 1920
SAMPLES = int(argv[4]) if len(argv) > 4 else 16
FPS = int(argv[5]) if len(argv) > 5 else 30
FRAMES = max(int(round(SECONDS * FPS)), 1)
FIRST = int(argv[6]) if len(argv) > 6 else 1
LAST = int(argv[7]) if len(argv) > 7 else FRAMES
STEP = int(argv[8]) if len(argv) > 8 else 1
OPT = json.loads(os.environ.get("SET_OPTIONS") or "{}")
LIGHT_ON = OPT.get("light", True)
rnd = random.Random(11)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
col = scene.collection


def principled(name, color, rough=0.5, emit=None, strength=0.0, noise=0.0, scale=1.0, transmission=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    if transmission:
        b.inputs["Transmission Weight"].default_value = transmission
    if emit is not None:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = strength
    if noise:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        tex = nt.nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = 3.0 * scale
        tex.inputs["Detail"].default_value = 10
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = (color[0] * 0.45, color[1] * 0.45, color[2] * 0.45, 1)
        ramp.color_ramp.elements[1].color = (min(color[0] * 1.5, 1), min(color[1] * 1.5, 1), min(color[2] * 1.5, 1), 1)
        nt.links.new(tc.outputs["Object"], tex.inputs["Vector"])
        nt.links.new(tex.outputs["Fac"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = noise
        nt.links.new(tex.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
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
    for p in me.polygons:
        p.use_smooth = smooth
    return o


def cylinder(name, r1, r2, depth, loc, mat, segs=32):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=r1, radius2=r2, depth=depth)
    o = obj(name, bm, mat)
    o.location = loc
    return o


# -- render ---------------------------------------------------------------------------------
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = SAMPLES
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.05
scene.cycles.use_denoising = True
scene.cycles.max_bounces = 4
scene.cycles.diffuse_bounces = 2
scene.cycles.glossy_bounces = 2
scene.cycles.transmission_bounces = 2
scene.cycles.volume_bounces = 0
scene.cycles.caustics_reflective = False
scene.cycles.caustics_refractive = False
scene.cycles.volume_step_rate = 4.0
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

# -- a stormy sky: dark clouds moving --------------------------------------------------------
world = bpy.data.worlds.new("storm")
scene.world = world
world.use_nodes = True
wn = world.node_tree
bg = wn.nodes["Background"]
tc = wn.nodes.new("ShaderNodeTexCoord")
mp = wn.nodes.new("ShaderNodeMapping")
clouds = wn.nodes.new("ShaderNodeTexNoise")
clouds.inputs["Scale"].default_value = 2.2
clouds.inputs["Detail"].default_value = 12
clouds.inputs["Roughness"].default_value = 0.62
ramp = wn.nodes.new("ShaderNodeValToRGB")
ramp.color_ramp.elements[0].position = 0.38
ramp.color_ramp.elements[0].color = (0.01, 0.012, 0.018, 1)
ramp.color_ramp.elements[1].position = 0.72
ramp.color_ramp.elements[1].color = (0.12, 0.14, 0.18, 1)
wn.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
wn.links.new(mp.outputs["Vector"], clouds.inputs["Vector"])
wn.links.new(clouds.outputs["Fac"], ramp.inputs["Fac"])
wn.links.new(ramp.outputs["Color"], bg.inputs["Color"])
mp.inputs["Location"].default_value = (0, 0, 0)
mp.inputs["Location"].keyframe_insert("default_value", frame=1)
mp.inputs["Location"].default_value = (0.05 * SECONDS / 6, 0.02, 0)
mp.inputs["Location"].keyframe_insert("default_value", frame=FRAMES)
bg.inputs["Strength"].default_value = 1.0
world.mist_settings.start = 30
world.mist_settings.depth = 260
world.mist_settings.falloff = "QUADRATIC"

# -- the sea: big waves ------------------------------------------------------------------------
sea_mat = principled("sea", (0.006, 0.014, 0.016), rough=0.18)
sn = sea_mat.node_tree
sb = sn.nodes["Principled BSDF"]
foam_attr = sn.nodes.new("ShaderNodeAttribute")
foam_attr.attribute_name = "foam"
foam_ramp = sn.nodes.new("ShaderNodeValToRGB")
foam_ramp.color_ramp.elements[0].position = 0.25
foam_ramp.color_ramp.elements[0].color = (0, 0, 0, 1)
foam_ramp.color_ramp.elements[1].position = 0.75
foam_ramp.color_ramp.elements[1].color = (1, 1, 1, 1)
foam_mix = sn.nodes.new("ShaderNodeMix")
foam_mix.data_type = "RGBA"
foam_mix.inputs[6].default_value = (0.006, 0.014, 0.016, 1)
foam_mix.inputs[7].default_value = (0.55, 0.6, 0.62, 1)
sn.links.new(foam_attr.outputs["Fac"], foam_ramp.inputs["Fac"])
sn.links.new(foam_ramp.outputs["Color"], foam_mix.inputs["Factor"])
sn.links.new(foam_mix.outputs[2], sb.inputs["Base Color"])
rough_mix = sn.nodes.new("ShaderNodeMapRange")
rough_mix.inputs["To Min"].default_value = 0.12
rough_mix.inputs["To Max"].default_value = 0.8
sn.links.new(foam_ramp.outputs["Color"], rough_mix.inputs["Value"])
sn.links.new(rough_mix.outputs["Result"], sb.inputs["Roughness"])
bm = bmesh.new()
bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=1)
sea = obj("sea", bm, sea_mat)
oc = sea.modifiers.new("ocean", "OCEAN")
oc.geometry_mode = "GENERATE"
oc.resolution = 12
try:
    oc.viewport_resolution = 4
except Exception:
    pass
oc.spatial_size = 60
oc.repeat_x, oc.repeat_y = 5, 5
oc.wave_scale = 2.6
oc.choppiness = 1.6
oc.wind_velocity = 22
oc.use_normals = True
try:
    oc.use_foam = True
    oc.foam_layer_name = "foam"
    oc.foam_coverage = 0.35
except Exception as e:
    print("no foam:", e)
oc.time = 1.0
oc.keyframe_insert("time", frame=1)
oc.time = 1.0 + SECONDS * 1.1
oc.keyframe_insert("time", frame=FRAMES)
sea.location = (0, 100, 0)
bm = bmesh.new()
bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=500)
far = obj("far_sea", bm, sea_mat)
far.location = (0, 200, -12)

# -- the rocky island: cliffs, with grass on the flat top -----------------------------------------
rock = principled("rock", (0.05, 0.048, 0.045), rough=0.85, noise=0.6, scale=1.5)
rn = rock.node_tree
geo = rn.nodes.new("ShaderNodeNewGeometry")
sepn = rn.nodes.new("ShaderNodeSeparateXYZ")
slope = rn.nodes.new("ShaderNodeMapRange")
slope.inputs["From Min"].default_value = 0.75
slope.inputs["From Max"].default_value = 0.9
gmix = rn.nodes.new("ShaderNodeMix")
gmix.data_type = "RGBA"
gmix.inputs[7].default_value = (0.025, 0.035, 0.015, 1)
rb = rn.nodes["Principled BSDF"]
old = [l for l in rn.links if l.to_socket == rb.inputs["Base Color"]][0].from_socket
rn.links.new(geo.outputs["Normal"], sepn.inputs["Vector"])
rn.links.new(sepn.outputs["Z"], slope.inputs["Value"])
rn.links.new(slope.outputs["Result"], gmix.inputs["Factor"])
rn.links.new(old, gmix.inputs[6])
rn.links.new(gmix.outputs[2], rb.inputs["Base Color"])
bm = bmesh.new()
bmesh.ops.create_cube(bm, size=1)
bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=24, use_grid_fill=True)
for v in bm.verts:
    x, y, z = v.co
    wob = 1 + 0.18 * math.sin(9 * x + 2 * y) + 0.1 * math.sin(17 * y + 3)
    v.co.x *= 70 * wob
    v.co.y *= 44 * (1 + 0.15 * math.sin(7 * x))
    if z > 0:
        v.co.z = 24 + 2.5 * math.sin(6 * x) * math.cos(5 * y)
    else:
        v.co.z = -8
island = obj("island", bm, rock, smooth=False)
island.location = (10, 175, 0)
disp_tex = bpy.data.textures.new("rocky", "VORONOI")
disp_tex.noise_scale = 0.35
d = island.modifiers.new("detail", "DISPLACE")
d.texture = disp_tex
d.strength = 4.0
d.texture_coords = "GLOBAL"
disp2 = bpy.data.textures.new("rocky2", "CLOUDS")
disp2.noise_scale = 1.5
d2 = island.modifiers.new("detail2", "DISPLACE")
d2.texture = disp2
d2.strength = 1.2
d2.texture_coords = "GLOBAL"

# -- the lighthouse and the keepers' house ----------------------------------------------------------
white = principled("white", (0.55, 0.54, 0.5), rough=0.6, noise=0.15, scale=8)
black = principled("black", (0.02, 0.02, 0.02), rough=0.4)
tower = cylinder("tower", 2.6, 1.9, 18, (14, 170, 33), white)
gallery = cylinder("gallery", 2.7, 2.7, 0.35, (14, 170, 42.2), black)
glass_mat = principled("glass", (0.8, 0.85, 0.9), rough=0.05, transmission=0.9)
lantern_room = cylinder("lantern_room", 1.5, 1.5, 2.5, (14, 170, 43.6), glass_mat, segs=16)
roof = cylinder("roof", 1.9, 0.1, 1.6, (14, 170, 45.6), black)
bm = bmesh.new()
bmesh.ops.create_cube(bm, size=1)
bmesh.ops.scale(bm, vec=(11, 6, 5), verts=bm.verts)
house = obj("house", bm, white, smooth=False)
house.location = (2, 172, 27)
lamp_color = (1.0, 0.86, 0.6)
lamp_mat, lamp_node = emission("lamp", lamp_color, 60.0 if LIGHT_ON else 0.0)
bm = bmesh.new()
bmesh.ops.create_uvsphere(bm, u_segments=16, v_segments=10, radius=0.6)
lamp = obj("lamp", bm, lamp_mat)
lamp.location = (14, 170, 43.5)
lamp.visible_shadow = False
if LIGHT_ON:
    beam = bpy.data.lights.new("beam", "SPOT")
    beam.energy = 2.0e7
    beam.color = lamp_color
    beam.spot_size = math.radians(9)
    beam.spot_blend = 0.4
    beam.shadow_soft_size = 0.3
    bo = bpy.data.objects.new("beam", beam)
    bo.location = (14, 170, 43.5)
    col.objects.link(bo)
    bo.rotation_euler = (math.radians(91), 0, math.radians(120))
    bo.keyframe_insert("rotation_euler", frame=1)
    bo.rotation_euler = (math.radians(91), 0, math.radians(120 + 360 * SECONDS / 8.0))  # one turn every 8 seconds
    bo.keyframe_insert("rotation_euler", frame=FRAMES)
    try:
        for fc in bo.animation_data.action.fcurves:
            for k in fc.keyframe_points:
                k.interpolation = "LINEAR"
    except Exception:
        pass
    glow = bpy.data.lights.new("glow", "POINT")
    glow.energy = 3000
    glow.color = lamp_color
    go = bpy.data.objects.new("glow", glow)
    go.location = (14, 170, 43.5)
    col.objects.link(go)

# -- storm air: a thin volume so the beam and the lightning show --------------------------------------
air = bpy.data.materials.new("air")
air.use_nodes = True
an = air.node_tree
an.nodes.remove(an.nodes["Principled BSDF"])
vol = an.nodes.new("ShaderNodeVolumePrincipled")
vol.inputs["Density"].default_value = 0.02
vol.inputs["Anisotropy"].default_value = 0.5
vol.inputs["Color"].default_value = (0.7, 0.75, 0.8, 1)
an.links.new(vol.outputs["Volume"], an.nodes["Material Output"].inputs["Volume"])
bm = bmesh.new()
bmesh.ops.create_cube(bm, size=1)
box = obj("air", bm, air, smooth=False)
box.scale = (260, 240, 90)
box.location = (10, 150, 40)
if os.environ.get("NO_VOLUME"):
    bpy.data.objects.remove(box)

# -- light: a weak moon behind the clouds, and lightning --------------------------------------------
moon = bpy.data.lights.new("moon", "SUN")
moon.energy = 1.6
moon.color = (0.6, 0.7, 1.0)
mo = bpy.data.objects.new("moon", moon)
mo.rotation_euler = (math.radians(-62), 0, math.radians(200))
col.objects.link(mo)
if OPT.get("lightning", True):
    flash = bpy.data.lights.new("lightning", "SUN")
    flash.color = (0.75, 0.82, 1.0)
    flash.angle = math.radians(3)
    fo = bpy.data.objects.new("lightning", flash)
    fo.rotation_euler = (math.radians(-55), 0, math.radians(-30))
    col.objects.link(fo)
    keys = [(1, 0.0)]
    for at in (0.32, 0.78):
        f = int(FRAMES * at)
        keys += [(f - 1, 0.0), (f, 25.0), (f + 1, 4.0), (f + 2, 30.0), (f + 4, 0.0)]
    keys.append((FRAMES, 0.0))
    for f, e in keys:
        flash.energy = e
        flash.keyframe_insert("energy", frame=max(1, min(f, FRAMES)))
    try:
        for fc in flash.animation_data.action.fcurves:
            for k in fc.keyframe_points:
                k.interpolation = "CONSTANT"
    except Exception:
        pass

# -- camera: on the water, rising and falling with the waves ----------------------------------------
cd = bpy.data.cameras.new("cam")
cd.lens = 24
cd.sensor_fit = "VERTICAL"
cd.sensor_height = 24
cam = bpy.data.objects.new("cam", cd)
col.objects.link(cam)
scene.camera = cam
target = bpy.data.objects.new("target", None)
target.location = (10, 170, 30)
col.objects.link(target)
tr = cam.constraints.new("TRACK_TO")
tr.target = target
tr.track_axis = "TRACK_NEGATIVE_Z"
tr.up_axis = "UP_Y"
if OPT.get("camera", "push") == "pass":
    start, end = (-30, 20, 6.0), (20, 26, 6.0)
else:
    start, end = (-6, 10, 5.5), (0, 40, 6.5)
cam.location = start
cam.keyframe_insert("location", frame=1)
cam.location = end
cam.keyframe_insert("location", frame=FRAMES)
try:
    for fc in cam.animation_data.action.fcurves:
        for k in fc.keyframe_points:
            k.interpolation = "SINE"
            k.easing = "EASE_IN_OUT"
        if fc.array_index == 2:  # the swell lifts and drops the camera
            m = fc.modifiers.new("NOISE")
            m.scale = 25
            m.strength = 0.9
        else:
            m = fc.modifiers.new("NOISE")
            m.scale = 30
            m.strength = 0.25
except Exception as e:
    print("no swell:", e)

# -- compositing: mist and glow ---------------------------------------------------------------------
vl = scene.view_layers[0]
vl.use_pass_mist = True
scene.use_nodes = True
tree = scene.node_tree
for n in list(tree.nodes):
    tree.nodes.remove(n)
rl = tree.nodes.new("CompositorNodeRLayers")
comp = tree.nodes.new("CompositorNodeComposite")
mix = tree.nodes.new("CompositorNodeMixRGB")
mix.inputs[2].default_value = (0.05, 0.06, 0.075, 1)
fac = tree.nodes.new("CompositorNodeMath")
fac.operation = "MULTIPLY"
fac.inputs[1].default_value = 0.75
tree.links.new(rl.outputs["Mist"], fac.inputs[0])
tree.links.new(fac.outputs[0], mix.inputs[0])
tree.links.new(rl.outputs["Image"], mix.inputs[1])
last = mix.outputs[0]
try:
    glare = tree.nodes.new("CompositorNodeGlare")
    for attr, val in (("glare_type", "FOG_GLOW"), ("quality", "HIGH"), ("threshold", 1.0), ("size", 8), ("mix", -0.5)):
        try:
            setattr(glare, attr, val)
        except Exception:
            pass
    tree.links.new(last, glare.inputs[0])
    last = glare.outputs[0]
except Exception as e:
    print("no glare:", e)
tree.links.new(last, comp.inputs["Image"])

scene.view_settings.exposure = 0.8
print("built: %d objects, frames %d-%d of %d at %dx%d, %d samples" % (len(bpy.data.objects), FIRST, LAST, FRAMES, WIDTH, HEIGHT, SAMPLES))
bpy.ops.render.render(animation=True)
