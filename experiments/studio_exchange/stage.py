"""Transfer our own two rigid productions to a bare USDA stage. Run with Blender 4.5.18.

CLI after -- is FILM SOURCE.blend EXPECTED_SHA256 NEW_DIRECTORY. Use an isolated job
and only a scene Leonardo just authored. No external USD input is accepted.
"""

import csv
import hashlib
import json
import re
import sys
from pathlib import Path

CONFIG = {
    "Forge": (96, [1, 40, 73], ["Survey", "Contact", "Drive"]),
    "Iris": (360, [1, 61, 133, 205, 277], ["Signature", "Focus", "Pupil", "Lock", "Portrait"]),
}
LIMITS = {
    "world_m": 0.00002,
    "matrix": 0.00002,
    "screen_px": 0.10,
    "lens_mm": 0.001,
    "shift": 0.00001,
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    require(path.is_file() and not path.is_symlink(), "expected regular file")
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def guard(path, expected, count):
    """Check invariants of a brand-new, private, in-process export. Never vet a supplied USD."""
    require(
        list(path.parent.iterdir()) == [path] and not path.is_symlink(), "unexpected USD assets"
    )
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == expected, "export changed")
    subset(data, count)


def subset(data, count):
    require(data.isascii() and data.startswith(b"#usda 1.0\n"), "expected plain USDA")
    require(not any(c in data for c in (b"@", b"<", b">", b"\\")), "external reference")
    require(
        not re.search(
            rb"\b(asset|references|payload|subLayers|clips|Shader|Material|script|python)\b", data
        ),
        "outside our USD subset",
    )
    header = data[:512].split(b"\n)", 1)[0]
    for key, value in {
        "startTimeCode": "1",
        "endTimeCode": str(count),
        "metersPerUnit": "1",
        "timeCodesPerSecond": "24",
        "upAxis": '"Z"',
    }.items():
        require(f"{key} = {value}\n".encode() in header + b"\n", f"USD {key}")


def prepare(bpy, source, film):
    count, cuts, names = CONFIG[film]
    bpy.ops.wm.open_mainfile(filepath=str(source), use_scripts=False, load_ui=False)
    sc = bpy.context.scene
    require(
        not bpy.data.libraries and not bpy.data.texts and len(bpy.data.scenes) == 1,
        "external scene",
    )
    r = sc.render
    require(
        (
            r.resolution_x,
            r.resolution_y,
            r.resolution_percentage,
            r.pixel_aspect_x,
            r.pixel_aspect_y,
        )
        == (1920, 1080, 100, 1, 1)
        and sc.unit_settings.scale_length == 1,
        "unsupported raster or units",
    )
    require(
        (sc.frame_start, sc.frame_end, r.fps / r.fps_base) == (1, count, 24), "unsupported clock"
    )
    marks = sorted((m.frame, m.camera) for m in sc.timeline_markers if m.camera)
    require([n for n, c in marks] == cuts, "camera cut mismatch")
    sc.frame_set(1)
    # Bake the static enamel lettering on a disposable in-memory copy only.
    bpy.ops.object.select_all(action="DESELECT")
    text = [o for o in sc.objects if o.type in {"FONT", "CURVE"}]
    if text:
        for o in text:
            o.select_set(True)
        bpy.context.view_layer.objects.active = text[0]
        require(bpy.ops.object.convert(target="MESH") == {"FINISHED"}, "glyph conversion failed")
    cameras = {}
    for i, ((_, obj), name) in enumerate(zip(marks, names, strict=True), 1):
        require(obj.type == "CAMERA" and obj.name.endswith(name), "unexpected camera")
        obj.name = obj.data.name = f"Lens{i:02}"
        cameras[obj.name] = name

    parts = {}
    solids = sorted((o for o in sc.objects if o.type == "MESH"), key=lambda o: o.name)
    for i, obj in enumerate(solids, 1):
        key = f"Part{i:03}"
        parts[key] = obj.name
        obj.name = key
        obj.data.name = key
    for i, o in enumerate(sc.objects):
        if o.type == "EMPTY":
            o.name = f"Axis{i:03}"
        o.select_set(o.type in {"MESH", "EMPTY"} or o.name in cameras)
    unused = sorted(o.name for o in sc.objects if o.type == "CAMERA" and o.name not in cameras)
    require(unused == (["Track"] if film == "Forge" else []), "unexpected inactive camera")
    require(len(parts) == (24 if film == "Forge" else 174), "unexpected geometry count")
    return sc, parts, cameras


def objects(scene, names, kind):
    rows = {}
    for obj in scene.objects:
        if obj.type != kind or (kind == "CAMERA" and obj.name == "Track"):
            continue
        name = obj.name.partition(".")[0]
        require(name in names and name not in rows, "unexpected USD object")
        rows[name] = obj
    require(set(rows) == set(names), "dropped object")
    return [rows[k] for k in names]


def rigid_data(data):
    import numpy as np

    vertices = np.empty(len(data.vertices) * 3, dtype=np.float32)
    data.vertices.foreach_get("co", vertices)
    vertices = vertices.reshape(-1, 3)
    faces = np.empty(len(data.polygons), dtype=np.int32)
    indices = np.empty(len(data.loops), dtype=np.int32)
    data.polygons.foreach_get("loop_total", faces)
    data.loops.foreach_get("vertex_index", indices)
    require(len(vertices) > 0 and len(faces) > 0 and np.isfinite(vertices).all(), "invalid mesh")
    topo = hashlib.sha256(faces.tobytes() + indices.tobytes()).hexdigest()
    return vertices, topo


def geometry(bpy, scene, parts):
    scene.frame_set(1)
    graph = bpy.context.evaluated_depsgraph_get()
    return [rigid_data(obj.evaluated_get(graph).data) for obj in objects(scene, parts, "MESH")]


def sample(bpy, scene, parts, cameras, count, meshes):
    """Sample every named world transform and camera on every integer frame."""
    import numpy as np

    nodes = objects(scene, parts, "MESH") + objects(scene, cameras, "CAMERA")
    matrices = np.empty((count, len(nodes), 4, 4), dtype=np.float64)
    clips = np.empty((count, len(cameras), 4, 4), dtype=np.float64)
    optics = np.empty((count, len(cameras), 5), dtype=np.float64)
    for t in range(count):
        scene.frame_set(t + 1)
        graph = bpy.context.evaluated_depsgraph_get()
        for j, obj in enumerate(nodes):
            live = obj.evaluated_get(graph)
            matrices[t, j] = live.matrix_world
            if j < len(parts):
                verts, topo = rigid_data(live.data)
                start, start_faces = meshes[j]
                require(
                    topo == start_faces and np.array_equal(start, verts),
                    "deformation or topology change",
                )
            else:
                c = live.data
                require(c.type == "PERSP" and c.sensor_fit != "VERTICAL", "camera convention")
                # The vertical aperture of a horizontal fit follows the render aspect.
                optics[t, j - len(parts)] = (
                    c.lens,
                    c.sensor_width,
                    c.sensor_width * 9 / 16,
                    c.shift_x,
                    c.shift_y,
                )
                clips[t, j - len(parts)] = (
                    live.calc_matrix_camera(graph, x=1920, y=1080) @ live.matrix_world.inverted()
                )
    require(all(np.isfinite(a).all() for a in (matrices, clips, optics)), "non-finite sample")
    return matrices, clips, optics


def in_view(track, cuts):
    """Select the correct camera per timeline frame using an explicit edit decision."""
    import numpy as np

    matrices, clips, optics = track
    frames = np.arange(len(clips))
    active = np.searchsorted(cuts, frames + 1, side="right") - 1
    return matrices, clips[frames, active], optics


def landmarks(rows, shots, edit, cuts, pairs):
    """Keep eight separated projected mesh points per frame. No occlusion test."""
    import numpy as np

    seen = np.concatenate([s[0] for s in shots], axis=1)
    uv = np.concatenate([s[1] for s in shots], axis=2).transpose(0, 2, 1)
    xy = np.array([960, 540]) + uv * np.array([960, -540])
    for t, mask in enumerate(seen):
        points = np.flatnonzero(mask)
        require(len(points) >= 8, "fewer than eight points")
        locations = xy[t, points]
        distances = np.linalg.norm(locations - [960, 540], axis=1)
        lens = sum(t + 1 >= x for x in cuts)
        for _ in range(8):
            which = int(np.argmax(distances))
            require(distances[which] > 0, "coincident landmarks")
            i, slot, vertex = pairs[int(points[which])]
            _, _, position, other, restored = shots[i]
            prefix = (edit, t + 1, f"Lens{lens:02}", f"Part{i + 1:03}", vertex)
            observed = [960, 540] + restored[t, :, slot] * np.array([960, -540])
            rows[0].append((*prefix, *position[t, :, slot], *locations[which]))
            rows[1].append((*prefix, *other[t, :, slot], *observed))
            distances = np.minimum(distances, np.linalg.norm(locations - locations[which], axis=1))


def compare(source, copy, meshes, restored, edit, cuts, rows):
    import numpy as np

    a, p, ca = source
    b, q, cb = copy
    result = {
        "world_m": 0.0,
        "screen_px": 0.0,
        "matrix": float(abs(a - b).max()),
        "lens_mm": float(abs(ca[:, :, :3] - cb[:, :, :3]).max()),
        "shift": float(abs(ca[:, :, 3:] - cb[:, :, 3:]).max()),
    }
    probes = 0
    coverage = np.zeros(len(a), dtype=int)
    anchors, pairs, shots = [], [], []
    for i, ((left, topo), (right, check)) in enumerate(zip(meshes, restored, strict=True)):
        require(left.shape == right.shape and topo == check, "mesh topology drift")
        require(abs(left - right).max() <= 0.00001, "mesh vertex drift")
        ids = np.unique(np.linspace(0, len(left) - 1, 24).astype(int))

        def project(points, matrices, view, ids=ids, i=i):
            local = np.column_stack((points[ids], np.ones(len(ids))))
            world = matrices[:, i] @ local.T
            xyzw = view @ world
            with np.errstate(divide="ignore", invalid="ignore"):
                xy = xyzw[:, :2] / xyzw[:, 3:4]
            return world[:, :3], xy, xyzw[:, 3]

        world, xy, w = project(left, a, p)
        other, uv, v = project(right, b, q)
        seen = (w > 0) & (abs(xy) <= 1).all(axis=1)
        require(
            (v[seen] > 0).all() and np.isfinite(uv.transpose(0, 2, 1)[seen]).all(),
            "lost projection",
        )
        err = np.linalg.norm((xy - uv) * np.array([960, 540])[None, :, None], axis=1)
        if seen.any():
            value = float(np.max(err[seen]))
            if value > result["screen_px"]:
                result["screen_px"] = value
                frame, pt = np.unravel_index(int(np.argmax(np.where(seen, err, -1))), seen.shape)
                result["worst"] = [int(frame + 1), f"Part{i + 1:03}", int(ids[pt])]
        result["world_m"] = max(
            result["world_m"], float(np.linalg.norm(world - other, axis=1).max())
        )
        probes += int(seen.sum())
        coverage += seen.sum(axis=1)
        anchors.append(list(map(int, ids)))
        pairs.extend((i, j, int(v_id)) for j, v_id in enumerate(ids))
        shots.append((seen, xy, world, other, uv))
    landmarks(rows, shots, edit, cuts, pairs)
    require(int(coverage.min()) > 0, "no in-frame landmarks")
    result["in_frame"] = probes
    result["min_landmarks"] = int(coverage.min())
    result["passed"] = all(result[k] <= v for k, v in LIMITS.items())
    return result, anchors


def export(bpy, scene, path):
    scene.frame_set(1)
    result = bpy.ops.wm.usd_export(
        filepath=str(path),
        export_animation=True,
        selected_objects_only=True,
        visible_objects_only=False,
        export_mesh_colors=False,
        export_uvmaps=False,
        export_materials=False,
        export_custom_properties=False,
        export_curves=False,
        export_textures=False,
        export_lights=False,
        convert_world_material=False,
    )
    require(result == {"FINISHED"}, "export failed")
    return digest(path)


def reopen(bpy, path, identity, count):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = 24
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    guard(path, identity, count)
    result = bpy.ops.wm.usd_import(filepath=str(path), import_materials=False, set_frame_range=True)
    require(
        result == {"FINISHED"} and (scene.frame_start, scene.frame_end) == (1, count),
        "import range",
    )
    require(scene.render.fps / scene.render.fps_base == 24, "import rate")
    return scene


def write(path, info):
    with path.open("x", encoding="utf8") as f:
        json.dump(info, f, indent=2, allow_nan=False)
        f.write("\n")


def run(bpy, film, source, ident, folder, report):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from experiments.studio_exchange import poses

    count, cuts, names = CONFIG[film]
    path = folder / "Stage.usda"
    require(digest(source) == ident, "source changed")
    scene, parts, cameras = prepare(bpy, source, film)
    report.update(film=film, source=ident, frames=count, cuts=cuts, parts=len(parts), cameras=names)
    meshes = geometry(bpy, scene, parts)
    report["vertices"] = sum(len(v) for v, _ in meshes)
    track = sample(bpy, scene, parts, cameras, count, meshes)
    report["usd_sha256"] = export(bpy, scene, path)
    scene = reopen(bpy, path, report["usd_sha256"], count)
    require(sum(o.type == "CAMERA" for o in scene.objects) == len(cameras), "extra USD camera")
    solids = geometry(bpy, scene, parts)
    back = sample(bpy, scene, parts, cameras, count, solids)
    report["rigid_mesh_checks"] = 2 * count * len(parts)
    rows = ([], [])
    native = "Revision" if film == "Forge" else "Original"
    decisions = {
        "Original": [1, 37, 73] if film == "Forge" else cuts,
        "Revision": cuts if film == "Forge" else [1, 65, 133, 205, 277],
    }
    report["edits"] = {}
    for edit, times in decisions.items():
        result, ids = compare(
            in_view(track, times), in_view(back, times), meshes, solids, edit, times, rows
        )
        report["edits"][edit] = result
    report["passed"] = all(s["passed"] for s in report["edits"].values())
    for label, samples in (("OriginalPoses", track), ("ReopenedPoses", back)):
        file = folder / (label + ".csv")
        poses.write(file, samples[0][:, : len(parts)])
        report[label + "_sha256"] = digest(file)
    report["poses"] = poses.check(film, folder / "OriginalPoses.csv", folder / "ReopenedPoses.csv")
    report["passed"] = report["passed"] and report["poses"]["passed"]
    for name, data in zip(("OriginalScene", "ReopenedScene"), rows, strict=True):
        tab = folder / (name + ".csv")
        with tab.open("x", newline="", encoding="utf8") as file:
            writer = csv.writer(file, lineterminator="\n")
            writer.writerow(
                ["edit", "frame", "lens", "part", "vertex", "x_m", "y_m", "z_m", "u_px", "v_px"]
            )
            writer.writerows(data)
        report[name + "_sha256"] = digest(tab)
    matrices, clips, lenses = in_view(track, cuts)
    write(
        folder / "Reference.json",
        {
            "film": film,
            "fps": 24,
            "raster": [1920, 1080],
            "first_frame": 1,
            "meters_per_unit": 1,
            "cuts": cuts,
            "native_edit": native,
            "decisions": decisions,
            "parts": parts,
            "cameras": cameras,
            "landmark_vertex_indices": ids,
            "lens_fields": [
                "focal_mm",
                "filmback_width_mm",
                "effective_height_mm",
                "shift_x",
                "shift_y",
            ],
            "world_from_camera": matrices[:, len(parts) :].tolist(),
            "lenses": lenses.tolist(),
            "active_clip_from_world": clips.tolist(),
            "clip_from_world_by_camera": track[1].tolist(),
        },
    )
    report["reference_sha256"] = digest(folder / "Reference.json")
    require(
        digest(source) == ident and digest(path) == report["usd_sha256"], "changed source or export"
    )


def main():
    import bpy

    film, src, ident, out = sys.argv[sys.argv.index("--") + 1 :]
    require(film in CONFIG and bpy.app.version == (4, 5, 18), "requires Blender 4.5.18")
    folder = Path(out).absolute()
    folder.mkdir(mode=0o700)
    report = {
        "blender": bpy.app.version_string,
        "usd": list(bpy.app.usd.version),
        "passed": False,
        "limits": LIMITS,
        "scope": "self-authored Blender to USDA to Blender",
    }
    try:
        run(bpy, film, Path(src).absolute(), ident, folder, report)
    except Exception as exc:
        report["passed"] = False
        report["error"] = type(exc).__name__
        raise
    finally:
        write(folder / "exchange.json", report)
    require(report["passed"], "stage drift")


if __name__ == "__main__":
    main()
