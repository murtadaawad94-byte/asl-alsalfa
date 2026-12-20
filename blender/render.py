"""Runs inside Blender. You normally never call this yourself:
    blender -b --factory-startup -P blender/render.py -- job.json
"""
import json
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import templates as T  # noqa: E402


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def use_gpu():
    """Turns on the graphics card for Cycles. Returns False if there is none."""
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
    except KeyError:
        return False
    for kind in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
        try:
            prefs.compute_device_type = kind
            prefs.get_devices()
        except Exception:
            continue
        found = [d for d in prefs.devices if d.type == kind]
        if found:
            for d in prefs.devices:
                d.use = d.type == kind
            return True
    return False


def setup_render(job):
    scene = bpy.context.scene
    r = scene.render
    r.resolution_x, r.resolution_y = job["width"], job["height"]
    r.resolution_percentage = 100
    r.fps = job["fps"]
    r.image_settings.file_format = "JPEG"
    r.image_settings.quality = 95
    r.use_overwrite = False  # lets an interrupted render continue
    for view in ("Khronos PBR Neutral", "Standard"):
        try:
            scene.view_settings.view_transform = view
            break
        except TypeError:
            continue
    if job["engine"] == "cycles":
        r.engine = "CYCLES"
        scene.cycles.samples = job["samples"]
        scene.cycles.use_denoising = True
        fast = not job["raytracing"]
        for attr, value in (("max_bounces", 2 if fast else 4), ("diffuse_bounces", 1 if fast else 3),
                            ("caustics_reflective", False), ("use_light_tree", False),  # only three lights
                            ("denoising_quality", "FAST" if fast else "HIGH"), ("denoising_prefilter", "FAST" if fast else "ACCURATE")):
            if hasattr(scene.cycles, attr):
                setattr(scene.cycles, attr, value)
        scene.cycles.device = "GPU" if use_gpu() else "CPU"
        r.use_persistent_data = True
    else:
        for name in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
            try:
                r.engine = name
                break
            except TypeError:
                continue
        ee = scene.eevee
        for attr, value in (("taa_render_samples", job["samples"]), ("use_raytracing", job["raytracing"]),
                            ("use_shadows", True)):
            if hasattr(ee, attr):
                setattr(ee, attr, value)
    if job.get("motion_blur") and hasattr(r, "use_motion_blur"):
        r.use_motion_blur = True
        r.motion_blur_shutter = 0.4


def main():
    job = json.load(open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8"))
    total = sum(c["frames"] for c in job["clips"])
    done = 0
    for clip in job["clips"]:
        reset()
        spec = clip["scene"]
        stage = T.Stage(spec, job["theme"], clip["index"], clip["frames"] / job["fps"], job["models"], job["font"])
        T.TEMPLATES[spec["template"]](stage)
        stage.effect(spec["effect"])
        stage.camera(spec["camera"])
        scene = bpy.context.scene
        stage.bake(clip["frames"], job["fps"])
        setup_render(job)
        scene.frame_start, scene.frame_end = 1, clip["frames"]
        if job.get("save_blend"):
            bpy.ops.wm.save_as_mainfile(filepath=clip["blend"], check_existing=False)
        only = job.get("only_frames")
        if only:  # preview stills
            for f in only:
                scene.frame_set(min(max(int(f * clip["frames"]), 1), clip["frames"]))
                scene.render.filepath = os.path.join(clip["dir"], "still_%03d.jpg" % round(f * 100))
                bpy.ops.render.render(write_still=True)
            continue
        scene.render.filepath = os.path.join(clip["dir"], "####")
        base = done

        def report(sc, *_):
            print("REEL %d %d" % (base + sc.frame_current, total), flush=True)
        bpy.app.handlers.render_write.clear()
        bpy.app.handlers.render_write.append(report)
        bpy.ops.render.render(animation=True)
        done += clip["frames"]
        print("REEL %d %d" % (done, total), flush=True)


main()
