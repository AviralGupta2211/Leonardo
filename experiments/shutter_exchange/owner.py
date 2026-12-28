"""Evaluate the public ribbon or a pinned, packed AFTER RAIN owner in Blender."""

import hashlib
import math
import stat

import numpy as np

from .samples import OPEN, need


def check_space_time(scene):
    """Our transfer assumes metres and a fixed centred global exposure."""
    need(scene.unit_settings.scale_length == 1.0, "expected metre scale")
    r = scene.render
    need(
        r.use_motion_blur
        and r.motion_blur_position == "CENTER"
        and abs(r.motion_blur_shutter - 2 * OPEN) < 1e-6
        and r.frame_map_old == r.frame_map_new
        and scene.cycles.rolling_shutter_type == "NONE",
        "expected centred global shutter and unremapped time",
    )


def digest(path):
    info = path.lstat()
    need(
        stat.S_ISREG(info.st_mode)
        and info.st_nlink == 1
        and path == path.absolute() == path.resolve(strict=True),
        "expected a physical local file",
    )
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def topology(faces, n):
    need(
        type(faces) is np.ndarray
        and faces.dtype == np.int32
        and faces.ndim == 2
        and faces.shape[1] in (3, 4)
        and len(faces) > 0,
        "expected triangles or quads",
    )
    need(np.array_equal(np.unique(faces), np.arange(n)), "missing vertex or index")
    need(np.all(np.diff(np.sort(faces, axis=1), axis=1) > 0), "repeated face corner")


def triplets(obj, deps, faces):
    evaluated = obj.evaluated_get(deps)
    mesh = evaluated.data
    count = len(mesh.vertices)
    need(len(mesh.polygons) == len(faces) and len(mesh.loops) == faces.size, "changed topology")
    loops = np.empty(faces.size, dtype=np.int32)
    mesh.loops.foreach_get("vertex_index", loops)
    need(np.array_equal(loops, faces.ravel()), "changed order")
    counts = np.empty(len(faces), dtype=np.int32)
    mesh.polygons.foreach_get("loop_total", counts)
    need(np.all(counts == faces.shape[1]), "changed arity")
    points = np.empty((count, 3), dtype=np.float32)
    mesh.vertices.foreach_get("co", points.ravel())
    transform = np.asarray(evaluated.matrix_world, dtype=np.float64)
    return points @ transform[:3, :3].T + transform[:3, 3]


def read(scene, obj, camera, faces, times, offset=0):
    """Check each evaluated face, camera and vertex, including unprojected ones."""
    import bpy

    n = len(obj.data.vertices)
    topology(faces, n)
    p = np.empty((len(times), n, 3), dtype=np.float32)
    c = np.empty((len(times), 4, 4), dtype=np.float64)
    lenses = np.empty(len(times), dtype=np.float64)
    for i, t in enumerate(times):
        value = float(t) + offset
        scene.frame_set(math.floor(value), subframe=value - math.floor(value))
        check_space_time(scene)
        deps = bpy.context.evaluated_depsgraph_get()
        eye = camera.evaluated_get(deps)
        data = eye.data
        need(
            data.type == "PERSP"
            and data.sensor_fit in ("AUTO", "HORIZONTAL")
            and abs(data.sensor_width - 36) < 0.0001
            and abs(data.clip_start - 0.001) < 1e-7
            and abs(data.clip_end - 40) < 1e-5
            and abs(data.shift_x) + abs(data.shift_y) < 1e-6,
            "unexpected camera gate",
        )
        need(scene.camera == camera, "wrong active camera")
        p[i] = triplets(obj, deps, faces)
        c[i] = np.asarray(eye.matrix_world, dtype=np.float64)
        lenses[i] = data.lens
    return p, c, lenses


def produce(times, owner=None, pin=None):
    if owner is None:
        from . import kinetic

        need(pin is None, "unexpected identity")
        return kinetic.faces(), kinetic.sample(times)
    import bpy

    # The only optional source is a specific, local scene made by Leonardo.
    # No external assets or scripts. Keep its digest outside the editable job.
    need(owner.name == "Scene.blend" and digest(owner) == pin, "unexpected owner identity")
    need(
        bpy.ops.wm.open_mainfile(filepath=str(owner), use_scripts=False, load_ui=False)
        == {"FINISHED"},
        "owner open",
    )
    sc = bpy.context.scene
    check_space_time(sc)
    r = sc.render
    need(
        len(bpy.data.scenes) == 1
        and not bpy.data.libraries
        and not bpy.data.texts
        and all(im.source == "VIEWER" or im.packed_file for im in bpy.data.images),
        "owner dependencies",
    )
    need(
        (
            r.resolution_x,
            r.resolution_y,
            r.resolution_percentage,
            r.fps,
            r.fps_base,
            r.pixel_aspect_x,
            r.pixel_aspect_y,
            sc.frame_start,
            sc.frame_end,
        )
        == (1920, 1080, 100, 24, 1.0, 1.0, 1.0, 1, 240),
        "owner clock",
    )
    # One membrane with fixed quads and time-varying local deformation, under
    # an animated, parented body. Reindex shot frames 177..200 as 1..24.
    wing = sc.objects["Fore · L"]
    lens = sc.objects["04   /   Departure"]
    faces = np.asarray([tuple(f.vertices) for f in wing.data.polygons], dtype=np.int32)
    need(faces.shape == (104 * 192, 4) and len(wing.data.vertices) == 105 * 193, "wrong membrane")
    values = read(sc, wing, lens, faces, times, 176)
    need(digest(owner) == pin, "owner drift")
    return faces, values
