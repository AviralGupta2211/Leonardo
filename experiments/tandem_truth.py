"""Offline Blender 4.5 audit. Pass -- ARM FRESH.json, then compare(native, tandem).

All rectangles and clearances are left, top, right, bottom in film pixels.
The fingerprint excludes delivery identifiers, render windows and timing.
"""

import hashlib
import json
import math
import os
import sys
from array import array
from pathlib import Path

if __package__:
    from . import forge_audit as forge
    from . import gear_reopen as gear
    from .lathe_schema import require, unique
else:
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import forge_audit as forge
    import gear_reopen as gear
    from lathe_schema import require, unique

SIZE = (1920, 1080)
TRIM, GUARD = 8, 4
FRAMES = list(range(1, 97))
PARTS = ("geometry", "materials", "transforms")


def encode(data):
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inputs(root):
    files = {
        "delivery": root / "delivery.json",
        "stage_receipt": root / "stage/result.json",
        "movie_receipt": root / "movie/result.json",
    }
    payloads = {k: p.read_bytes() for k, p in files.items()}
    delivery, stage, movie = (json.loads(v, object_pairs_hook=unique) for v in payloads.values())
    shot, route = delivery["shot"], delivery["route"]
    require(shot in ("original", "edit") and route in ("native", "tandem"), "arm")
    design = root / "design"
    plan_bytes = (design / f"{shot}.json").read_bytes()
    plan = forge.read_plan(plan_bytes)
    binding = {k: hashlib.sha256(v).hexdigest() for k, v in payloads.items()}
    binding.update(
        audit_script=digest(Path(__file__)),
        project=digest(root / "stage/interval.blend"),
        parent=digest(design / f"{shot}.blend"),
        scene_sha256=hashlib.sha256(plan_bytes).hexdigest(),
        build_receipt=digest(design / f"{shot}-receipt.json"),
        movie=digest(root / "movie/movie.mp4"),
    )
    job = movie["job"]
    require(
        all(
            delivery[k] == binding[k]
            for k in (
                "stage_receipt",
                "movie_receipt",
                "project",
                "parent",
                "build_receipt",
                "movie",
            )
        )
        and stage["derived"] == job["project"] == binding["project"]
        and stage["job"]["project"] == job["parent"] == binding["parent"]
        and stage["job"]["scene_sha256"] == job["scene_sha256"] == binding["scene_sha256"]
        and stage["job"]["shot"] == job["shot"] == shot
        and stage["job"]["mode"] == "build"
        and job["build_sha256"] == binding["stage_receipt"]
        and movie["sink"]["movie_sha256"] == binding["movie"]
        and plan["goal"] == delivery["request"]
        and plan["goal"]["direction"] == ("same" if shot == "original" else "opposite"),
        "inconsistent arm receipts",
    )
    require(
        job["frames"] == FRAMES
        and job["size"] == list(SIZE)
        and job["movie"] is True
        and movie["trim"] == TRIM
        and (
            job["mode"] == "native"
            if route == "native"
            else job["mode"] == "interval" and job["support"] == "prism"
        ),
        "expected full native or Tandem movie",
    )
    return binding, shot, route, plan, movie["writes"]


def coverage(row, bounds, native):
    rect = row["rect"]
    x, y, r, b = rect
    w, h = SIZE
    require(all(type(v) is int for v in rect) and 0 <= x < r <= w and 0 <= y < b <= h, "rect")
    cuts = (x > 0, y > 0, r < w, b < h)
    sides = ("left", "top", "right", "bottom")
    require(not native or not any(cuts), "cropped native")
    require(set(row["guard"]) == {s for s, cut in zip(sides, cuts) if cut}, "guard inventory")
    for band in row["guard"].values():
        require(
            0 <= band["retained"] <= band["edge"] <= band["max"] <= 24
            and band["retained"] <= 3
            and band["edge"] <= 4,
            "guard values",
        )
    left, top, right, bottom = bounds
    margin = [left - x, top - y, r - right, b - bottom]
    require(
        all(v >= (TRIM + GUARD if cut else 0) for v, cut in zip(margin, cuts)),
        f"frame {row['frame']} outside protected film: {margin}",
    )
    return margin


def project(np, coords, matrix, camera):
    """Every evaluated vertex, including enclosed and back-facing geometry."""
    xyz = np.frombuffer(coords, dtype=np.float32).reshape(-1, 3)
    clip = matrix[:, :3] @ xyz.T + matrix[:, 3:4]
    depth = clip[3]
    require(
        len(depth)
        and np.isfinite(clip).all()
        and 0 < camera.clip_start < depth.min()
        and depth.max() < camera.clip_end,
        "invalid clip depth",
    )
    x = (1 + clip[0] / depth) * (SIZE[0] / 2)
    y = (1 - clip[1] / depth) * (SIZE[1] / 2)
    return (float(x.min()), float(y.min()), float(x.max()), float(y.max()))


def pixels(boxes):
    # A point exactly on an integer right/bottom edge needs the next pixel.
    lft, top, right, bottom = zip(*boxes, strict=True)
    return [
        math.floor(min(lft)),
        math.floor(min(top)),
        math.floor(max(right)) + 1,
        math.floor(max(bottom)) + 1,
    ]


def shader(material):
    require(material and material.use_nodes and not material.library, "local material")
    tree = material.node_tree
    nodes = {}
    for node in tree.nodes:
        if node.type == "OUTPUT_MATERIAL":
            require(
                not node.inputs["Volume"].is_linked and not node.inputs["Displacement"].is_linked,
                "volume or displacement",
            )
        values = []
        for socket in node.inputs:
            value = getattr(socket, "default_value", None)
            if value is not None and not isinstance(value, (int, float, str)):
                value = list(value)
            values.append((socket.identifier, value))
        nodes[node.name] = [
            node.bl_idname,
            node.mute,
            getattr(node, "operation", None),
            getattr(node, "noise_dimensions", None),
            values,
        ]
    links = sorted(
        (
            link.from_node.name,
            link.from_socket.identifier,
            link.to_node.name,
            link.to_socket.identifier,
        )
        for link in tree.links
    )
    return [list(material.diffuse_color), nodes, links]


def feed(hasher, *buffers):
    for buf in buffers:
        hasher.update(len(buf).to_bytes(8, "little"))
        hasher.update(buf)


def check_train(specs, objects, samples, reference, stats, frame):
    for spec in specs:
        name = spec["id"]
        wheel = objects[name]
        shaft = objects[name + " | Shaft"]
        require(
            wheel.get("leo_wheel") == name
            and wheel.get("teeth") == spec["teeth"]
            and wheel.rotation_mode == "XYZ"
            and shaft.parent == wheel,
            name + " assembly",
        )
        angle = wheel.rotation_euler.z
        error = gear.check_pose(spec, frame, angle, wheel.matrix_world)
        gear.check_pose(spec, frame, angle, shaft.matrix_world)
        pair = samples[name], samples[shaft.name]
        if frame == 1:
            require(pair[0] == forge.snapshot(wheel.original.data), name + " modified wheel")
            section = {}
            forge.tooth_section(spec, pair[0], section)
            bore = section["bore_radius"]
            forge.shaft_section(name, forge.snapshot(shaft.original.data))
            stats[name] = dict(
                forge.shaft_section(name, pair[1], bore=bore), bore_radius=bore, max_angle_error=0.0
            )
            reference[name] = pair
        # Byte equality extends the measured bore and journal to every pose.
        require(pair == reference[name], name + " changing geometry")
        stats[name]["max_angle_error"] = max(stats[name]["max_angle_error"], error)


def collect(bpy, plan, writes, native):
    import numpy as np

    scene = bpy.context.scene
    layer = bpy.context.view_layer
    r = scene.render
    camera = scene.camera
    require(
        (scene.frame_start, scene.frame_end, scene.frame_step) == (1, 96, 1)
        and layer.use
        and not layer.material_override
        and not r.use_border
        and not r.use_motion_blur
        and not scene.background_set
        and not scene.use_nodes
        and camera.name == "Track"
        and r.pixel_aspect_x == r.pixel_aspect_y == 1,
        "unsupported stage",
    )
    specs = plan["wheels"]
    wheels = gear.tagged_wheels(scene, specs)
    sources = sorted(scene.objects, key=lambda obj: obj.name)
    shafts = {forge.find_shaft(scene, wheel, name).name for name, wheel in wheels.items()}
    require({o.name for o in sources if "shaft" in o.name.lower()} == shafts, "shaft inventory")
    hashes = {k: hashlib.sha256() for k in PARTS}
    reference, stats, frames = {}, {}, []
    for f, row in zip(FRAMES, writes, strict=True):
        scene.frame_set(f)
        graph = bpy.context.evaluated_depsgraph_get()
        require(
            row["frame"] == scene.frame_current_final == f
            and scene.camera == camera
            and not any(i.is_instance for i in graph.object_instances),
            "frame or instance",
        )
        collections = set(gear.render_collections(layer.layer_collection))
        objects = {o.name: gear.visible(o, graph, collections) for o in sources}
        cam = objects[camera.name]
        require(cam.data.type == "PERSP" and not cam.data.dof.use_dof, "camera")
        projection = cam.calc_matrix_camera(
            graph, x=SIZE[0], y=SIZE[1], scale_x=r.pixel_aspect_x, scale_y=r.pixel_aspect_y
        )
        clip = np.asarray(projection, dtype=np.float64) @ np.linalg.inv(
            np.asarray(cam.matrix_world.normalized(), dtype=np.float64)
        )
        feed(hashes["transforms"], encode([f, list(map(list, projection))]))
        samples, materials, boxes = {}, {}, []
        count = 0
        for name, obj in objects.items():
            require(
                obj.is_evaluated and not obj.is_instancer and not obj.particle_systems,
                "unevaluated or instanced object",
            )
            world = np.asarray(obj.matrix_world, dtype=np.float64)
            feed(
                hashes["transforms"],
                encode([name, obj.type, obj.parent.name if obj.parent else None, world.tolist()]),
            )
            if obj.type in ("CAMERA", "LIGHT"):
                continue
            require(
                obj.type == "MESH"
                and all(
                    m.show_render and m.show_viewport and m.type in ("BEVEL", "WEIGHTED_NORMAL")
                    for m in obj.modifiers
                ),
                "mesh stack",
            )
            mesh = obj.data
            sample = samples[name] = forge.snapshot(mesh)
            feed(hashes["geometry"], name.encode(), *sample)
            slots = []
            for slot in obj.material_slots:
                mat = slot.material
                if mat.name not in materials:
                    materials[mat.name] = shader(mat)
                slots.append(mat.name)
            indices = array("i", [0]) * len(mesh.polygons)
            mesh.polygons.foreach_get("material_index", indices)
            feed(hashes["materials"], encode([name, slots]), indices.tobytes())
            boxes.append(project(np, sample[0], clip @ world, cam.data))
            count += len(sample[0]) // 12
        feed(hashes["materials"], encode(materials))
        check_train(specs, objects, samples, reference, stats, f)
        bounds = pixels(boxes)
        frames.append(
            {
                "frame": f,
                "rect": row["rect"],
                "bounds": bounds,
                "vertices": count,
                "meshes": len(samples),
                "clearance_px": coverage(row, bounds, native),
            }
        )
    return {k: h.hexdigest() for k, h in hashes.items()}, stats, frames


def compare(native, tandem):
    """Raise on mismatched independent reports, returning the common fingerprint."""
    require(
        native["route"] == "native"
        and tandem["route"] == "tandem"
        and native["shot"] == tandem["shot"]
        and native["binding"]["delivery"] != tandem["binding"]["delivery"]
        and native["binding"]["audit_script"] == tandem["binding"]["audit_script"],
        "expected independent matching arms",
    )
    for report in (native, tandem):
        require(
            report["passed"] is True
            and report["frames_checked"] == 96
            and [r["frame"] for r in report["frames"]] == FRAMES,
            "incomplete audit",
        )
    names = {"driver", "output"}
    if native["shot"] == "original":
        names.add("idler")
    shafts = native.get("shafts", {})
    require(set(shafts) == names and shafts == tandem.get("shafts"), "different shafts")
    for shaft in shafts.values():
        require(
            all(
                type(shaft.get(key)) in (float, int) and math.isfinite(shaft[key])
                for key in (
                    "radius",
                    "bore_radius",
                    "radial_clearance",
                    "z_min",
                    "z_max",
                    "max_angle_error",
                )
            )
            and 0 < shaft["radius"] < shaft["bore_radius"]
            and 0 < shaft["radial_clearance"]
            and math.isclose(
                shaft["bore_radius"] - shaft["radius"], shaft["radial_clearance"], abs_tol=1e-12
            )
            and shaft["z_min"] < shaft["z_max"]
            and 0 <= shaft["max_angle_error"] <= 1e-5,
            "invalid shaft clearance or motion",
        )
    for a, b in zip(native["frames"], tandem["frames"], strict=True):
        require(
            all(a[k] == b[k] for k in ("meshes", "vertices", "bounds"))
            and all(type(a[k]) is int and a[k] > 0 for k in ("meshes", "vertices")),
            "different vertex support",
        )
        x, y, r, t = a["bounds"]
        require(0 <= x < r <= SIZE[0] and 0 <= y < t <= SIZE[1], "invalid vertex bounds")
    for part in PARTS:
        require(native["fingerprint"][part] == tandem["fingerprint"][part], "different " + part)
    return native["fingerprint"]


def run(bpy, root, output):
    flags = sys.argv[: sys.argv.index("--")]
    require(output.suffix == ".json" and not os.path.lexists(output), "fresh JSON destination")
    require(
        bpy.app.version[:2] == (4, 5)
        and bpy.app.background
        and "--factory-startup" in flags
        and "--disable-autoexec" in flags
        and not bpy.context.preferences.filepaths.use_scripts_auto_execute
        and not bpy.app.autoexec_fail
        and bpy.data.is_saved
        and Path(bpy.data.filepath).resolve(strict=True)
        == (root / "stage/interval.blend").resolve(strict=True),
        "safe reopen of delivered stage",
    )
    binding, shot, route, plan, writes = inputs(root)
    scene = bpy.context.scene
    require(
        scene.get("interval_source") == binding["parent"]
        and scene.get("leo_source_hash") == binding["scene_sha256"]
        and json.loads(scene["leo_source"], object_pairs_hook=unique) == plan,
        "stage source",
    )
    fingerprint, shafts, frames = collect(bpy, plan, writes, route == "native")
    require(inputs(root)[0] == binding, "arm changed during audit")
    report = {
        "passed": True,
        "route": route,
        "shot": shot,
        "frames_checked": len(frames),
        "blender": bpy.app.version_string,
        "binding": binding,
        "fingerprint": fingerprint,
        "shafts": shafts,
        "frames": frames,
        "size": SIZE,
        "trim": TRIM,
        "guard": GUARD,
    }
    payload = encode(report) + b"\n"
    with output.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    import bpy

    run(bpy, *(Path(arg) for arg in sys.argv[sys.argv.index("--") + 1 :]))
