"""Reopen our own USD with Blender, save a movable project, direct the lens and undo."""

from pathlib import Path
from time import perf_counter

import numpy as np

from . import owner
from .samples import FOCAL_EDIT, OPEN, direction, need, passes, score

STAGE = "Motion.usda"
BASE = "Transfer.blend"
CHANGE = "Closer.blend"


def check_scene(bpy, scene, stage):
    r = scene.render
    need(
        (
            scene.frame_start,
            scene.frame_end,
            r.fps,
            r.fps_base,
            r.resolution_x,
            r.resolution_y,
            r.resolution_percentage,
            r.pixel_aspect_x,
            r.pixel_aspect_y,
        )
        == (1, 24, 24, 1.0, 1920, 1080, 100, 1.0, 1.0),
        "shot clock",
    )
    need(
        not bpy.data.libraries
        and not bpy.data.texts
        and len(bpy.data.scenes) == 1
        and len(scene.objects) == 2
        and len(bpy.data.cache_files) == 1,
        "unrelated scene data",
    )
    mesh = scene.objects["Cloth"]
    cam = scene.objects["Optic"]
    need(
        mesh.type == "MESH" and cam.type == "CAMERA" and scene.camera == cam,
        "missing subject or camera",
    )
    need(
        len(mesh.modifiers) == 1 and mesh.modifiers[0].type == "MESH_SEQUENCE_CACHE",
        "deformation not connected",
    )
    cache = mesh.modifiers[0].cache_file
    need(
        cache
        and cache.filepath == "//" + STAGE
        and Path(bpy.path.abspath(cache.filepath)).resolve() == stage,
        "wrong media link",
    )
    need(
        abs(cam.data.clip_start - 0.001) < 1e-7 and abs(cam.data.clip_end - 40) < 1e-5,
        "camera depth",
    )
    need(abs(cam.data.sensor_height - 20.25) < 1e-5, "vertical aperture")
    need(
        r.use_motion_blur
        and abs(r.motion_blur_shutter - 2 * OPEN) < 1e-6
        and r.motion_blur_position == "CENTER",
        "lost shutter",
    )
    return mesh, cam


def save(bpy, folder, name):
    job = folder / name
    need(not job.is_symlink() and not job.exists(), "project exists")
    need(
        bpy.ops.wm.save_as_mainfile(filepath=str(job), relative_remap=False, compress=True)
        == {"FINISHED"},
        "save",
    )
    return owner.digest(job)


def import_stage(bpy, folder, seal):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    r = scene.render
    r.fps = 24
    r.resolution_x, r.resolution_y, r.resolution_percentage = 1920, 1080, 100
    stage = folder / STAGE
    need(owner.digest(stage) == seal, "stage changed")
    result = bpy.ops.wm.usd_import(
        filepath=str(stage), import_materials=False, set_frame_range=True
    )
    need(result == {"FINISHED"}, "import failed")
    raw = {
        "enabled": r.use_motion_blur,
        "span": r.motion_blur_shutter,
        "position": r.motion_blur_position,
        "camera_active": bool(scene.camera),
    }
    scene.camera = scene.objects["Optic"]
    # Preserve the declared exposure even when the importer leaves defaults.
    r.use_motion_blur = True
    r.motion_blur_position = "CENTER"
    r.motion_blur_shutter = 2 * OPEN
    cache = scene.objects["Cloth"].modifiers[0].cache_file
    need(Path(bpy.path.abspath(cache.filepath)).resolve() == stage, "source stage")
    # Bind the active blend directory before evaluating a relative cache.
    # An unsaved project could resolve this name in the process working directory.
    save(bpy, folder, "Workspace.blend")
    need(Path(bpy.data.filepath).resolve().parent == folder, "project directory")
    cache.filepath = "//" + STAGE
    scene.frame_set(1)
    return raw, save(bpy, folder, BASE)


def reload(bpy, folder, name, identity, seal):
    path = folder / name
    stage = folder / STAGE
    need(owner.digest(stage) == seal and owner.digest(path) == identity, "changed stage or project")
    need(
        bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False, load_ui=False)
        == {"FINISHED"},
        "reopen",
    )
    sc = bpy.context.scene
    mesh, cam = check_scene(bpy, sc, stage)
    return sc, mesh, cam


def redirect(bpy, folder, cam):
    action = cam.data.animation_data.action
    track = action.fcurves.find("lens")
    need(track and len(track.keyframe_points) >= 24, "missing native lens keys")
    for k in track.keyframe_points:
        a, b, c = k.co.y, k.handle_left.y, k.handle_right.y
        k.co.y = a * FOCAL_EDIT
        k.handle_left.y = b * FOCAL_EDIT
        k.handle_right.y = c * FOCAL_EDIT
    track.update()
    bpy.context.scene.frame_set(1)
    return save(bpy, folder, CHANGE)


def session(bpy, source, folder, proof, faces, times, truth, centres, training, *, record=False):
    start = perf_counter()
    seal = proof["digest"]
    raw, baseline = import_stage(bpy, source, seal)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    need(not folder.exists() and source.parent == folder.parent, "fresh location")
    folder.mkdir(mode=0o700)
    for name in (BASE, STAGE):
        (source / name).rename(folder / name)
    results = {"on_import": raw, "import_save_move_s": perf_counter() - start, "source": baseline}
    changed = None
    original = None
    for phase in ("base", "edit", "undo"):
        t0 = perf_counter()
        edit = phase == "edit"
        scene, obj, cam = reload(
            bpy, folder, CHANGE if edit else BASE, changed if edit else baseline, seal
        )
        observed = owner.read(scene, obj, cam, faces, times)
        centres_out = owner.read(scene, obj, cam, faces, centres)
        centre_result = score(centres, direction(training, edit), centres_out)
        result = score(times, direction(truth, edit), observed)
        results[phase] = {
            "seconds": perf_counter() - t0,
            "centres": centre_result,
            "withheld": result,
            "pass": passes(result) and passes(centre_result),
        }
        if phase == "base":
            original = (observed, centres_out)
            if record:
                # Only the mathematical ribbon. Held-out observation of the
                # actual reopened Blender, for an independent image-space check.
                output = folder / "Returned.npz"
                with output.open("xb") as f:
                    np.savez(
                        f, times=times, points=observed[0], poses=observed[1], lenses=observed[2]
                    )
                results["returned"] = owner.digest(output)
            start = perf_counter()
            changed = redirect(bpy, folder, cam)
            results.update(edit_s=perf_counter() - start, revision=changed)
        else:
            for a, b in zip(original, (observed, centres_out), strict=True):
                need(
                    np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1]),
                    "lens edit moved the mesh or camera",
                )
                if edit:
                    need(
                        np.allclose(b[2], a[2] * FOCAL_EDIT, atol=2e-5, rtol=0)
                        and np.all(np.abs(a[2] - b[2]) > 0.1),
                        "stale or incorrect lens edit",
                    )
                else:
                    need(np.array_equal(a[2], b[2]), "undo changed lens")
            del observed
    bpy.ops.wm.read_factory_settings(use_empty=True)
    need(
        owner.digest(folder / STAGE) == seal
        and owner.digest(folder / BASE) == baseline
        and owner.digest(folder / CHANGE) == changed,
        "project drift",
    )
    results["undo_exact"] = True
    return results
