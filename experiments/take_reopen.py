"""Independent read-only Blender 4.5 check. See docs/TAKE_REOPEN.md."""

import hashlib
import json
import math
import os
import sys
import tempfile
from pathlib import Path

if __package__:
    from .take_format import DEFAULT_SIZE, job_size
else:  # Blender does not put the script directory on sys.path.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from take_format import DEFAULT_SIZE, job_size


def validate(job):
    errors = []
    facts = job.get("facts")
    if not isinstance(facts, dict):
        return ["invalid facts"]
    try:
        job_size(job)
    except ValueError as exc:
        errors.append(str(exc))
    if job.get("asset") not in ("procedural", "hybrid"):
        errors.append("invalid asset")
    if type(job.get("samples")) is not int or job["samples"] < 1:
        errors.append("invalid samples")
    for key in ("hero", "animated", "external"):
        values = facts.get(key)
        if (
            not isinstance(values, list)
            or (key == "hero" and not values)
            or any(not isinstance(v, str) or not v.strip() or "\x00" in v for v in values)
        ):
            errors.append("invalid " + key)
    if not errors:
        if any("/" in v or "\\" in v or v in (".", "..") for v in facts["external"]):
            errors.append("expected image basenames")
        if bool(facts["external"]) != (job["asset"] == "hybrid"):
            errors.append("asset and external disagree")
    return errors


def settings(scene):
    r = scene.render
    return {
        "start": scene.frame_start,
        "end": scene.frame_end,
        "step": scene.frame_step,
        "fps": r.fps / r.fps_base,
        "remap": r.frame_map_old != r.frame_map_new,
        "width": r.resolution_x,
        "height": r.resolution_y,
        "percent": r.resolution_percentage,
        "border": r.use_border,
        "engine": r.engine,
        "samples": scene.cycles.samples,
        "format": r.image_settings.file_format,
        "color": r.image_settings.color_mode,
    }


def mismatches(actual, samples, size=DEFAULT_SIZE):
    required = {
        "start": 1,
        "end": 96,
        "step": 1,
        "fps": 24,
        "remap": False,
        "width": size[0],
        "height": size[1],
        "percent": 100,
        "border": False,
        "engine": "CYCLES",
        "samples": samples,
        "format": "PNG",
        "color": "RGB",
    }
    return [key for key, value in required.items() if actual.get(key) != value]


def action_curves(action, slot):
    if not action:
        return
    if action.is_action_layered:
        for layer in action.layers:
            for strip in layer.strips:
                bag = strip.channelbag(slot) if slot else None
                if bag:
                    yield from bag.fcurves
    else:
        yield from action.fcurves


def curves(block):
    ad = block.animation_data
    if not ad:
        return
    yield from action_curves(ad.action, ad.action_slot)
    yield from ad.drivers
    if ad.use_nla:
        for track in ad.nla_tracks:
            if not track.mute:
                for strip in track.strips:
                    if not strip.mute:
                        yield from action_curves(strip.action, strip.action_slot)


def nodes(tree, seen):
    """Walk upstream from shader outputs, including nested node groups."""
    if not tree or tree in seen:
        return
    seen.add(tree)
    pending = [n for n in tree.nodes if getattr(n, "is_active_output", False)]
    visited = set()
    while pending:
        node = pending.pop()
        if node in visited:
            continue
        visited.add(node)
        yield node
        yield from nodes(getattr(node, "node_tree", None), seen)
        for socket in node.inputs:
            pending.extend(link.from_node for link in socket.links if not link.is_muted)


def sources(ob):
    """IDs that can animate an object, including rigs and shader dependencies."""
    pending = [ob]
    seen = set()
    while pending:
        obj = pending.pop()
        if not obj or obj in seen:
            continue
        seen.add(obj)
        pending.append(obj.parent)
        pending.extend(getattr(c, "target", None) for c in obj.constraints if not c.mute)
        data = obj.data
        yield "transform", obj
        if data:
            yield obj.type.lower(), data
            if getattr(data, "shape_keys", None):
                yield "shape", data.shape_keys
            if obj.type == "CAMERA" and data.dof.use_dof:
                pending.append(data.dof.focus_object)
        for mod in obj.modifiers:
            if mod.show_render:
                pending.append(getattr(mod, "object", None))
                if getattr(mod, "node_group", None):
                    yield "modifier", mod.node_group
        for slot in obj.material_slots:
            if slot.material:
                yield "material", slot.material


def scan(scene, bpy, report, fail):
    channels, owners, images, environment = {}, {}, set(), set()
    mats = set()

    def register(block):
        if block not in channels:
            channels[block] = []
            for fc in curves(block):
                if fc.mute or (fc.group and fc.group.mute) or (fc.is_empty and not fc.driver):
                    continue
                if not fc.is_valid:
                    fail("invalid animation curve")
                channels[block].append((fc.data_path, fc.array_index))
        return block

    def related(kind, block):
        yield register(block)
        if kind == "material" and block.is_editable:
            mats.add(block)
        tree = block if kind == "modifier" else getattr(block, "node_tree", None)
        if tree and getattr(block, "use_nodes", True):
            yield register(tree)
            for node in nodes(tree, set()):
                if getattr(node, "node_tree", None):
                    yield register(node.node_tree)
                if getattr(node, "image", None):
                    images.add(node.image)

    for ob in scene.objects:
        entries = set()
        for kind, block in sources(ob):
            for source in related(kind, block):
                if channels[source]:
                    entries.add((kind, source))
        owners[ob.name] = entries
    if scene.world:
        environment.update(related("world", scene.world))
    if scene.use_nodes and scene.render.use_compositing:
        environment.update(related("compositor", scene))
    report["editable_materials"] = len(mats)
    return {k: v for k, v in channels.items() if v}, owners, images, environment


def resources(bpy, images, expected, report, fail):
    used = set()
    saved = set()
    packed = 0
    for im in bpy.data.images:
        if im.source in ("VIEWER", "GENERATED"):
            continue
        name = im.filepath.replace("\\", "/").split("/")[-1]
        saved.add(name)
        if not im.packed_files or any(p.packed_file.size <= 0 for p in im.packed_files):
            fail("unpacked image")
        else:
            packed += 1
        if im in images:
            used.add(name)
            if im.packed_files and min(im.size) < 1:
                fail("invalid packed image")
    if saved != set(expected):
        fail("saved image basenames disagree")
    if used != set(expected):
        fail("connected image basenames disagree")
    report["images"] = {
        "packed": packed,
        "connected": len(used),
        "matched_indices": [i for i, v in enumerate(expected) if v in used],
    }
    if any(not lib.packed_file for lib in bpy.data.libraries):
        fail("unpacked library")
    for group in (
        bpy.data.fonts,
        bpy.data.sounds,
        bpy.data.volumes,
        bpy.data.movieclips,
        bpy.data.cache_files,
    ):
        for block in group:
            if (
                block.filepath
                and block.filepath != "<builtin>"
                and not getattr(block, "packed_file", None)
            ):
                fail("unpacked dependency")


def read_channel(block, paths, graph):
    values = []
    evaluated = block.evaluated_get(graph)
    for path, index in paths:
        value = evaluated.path_resolve(path)
        if not isinstance(value, (float, int, str)):
            value = value[index]
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("nonfinite")
        values.append(value)
    return tuple(values)


def camera_state(scene, graph, np):
    if not scene.camera or scene.camera.type != "CAMERA" or scene.camera.name not in scene.objects:
        raise ValueError("missing camera")
    cam = scene.camera.evaluated_get(graph)
    data = cam.data
    world = np.array(cam.matrix_world.normalized())
    r = scene.render
    projection = np.array(
        cam.calc_matrix_camera(
            graph,
            x=r.resolution_x,
            y=r.resolution_y,
            scale_x=r.pixel_aspect_x,
            scale_y=r.pixel_aspect_y,
        )
    )
    optics = [
        data.lens,
        data.shift_x,
        data.shift_y,
        data.clip_start,
        data.clip_end,
        data.ortho_scale,
        data.dof.focus_distance,
        data.dof.aperture_fstop,
    ]
    if (
        not np.isfinite(optics).all()
        or not np.isfinite(world).all()
        or not np.isfinite(projection).all()
        or data.clip_end <= data.clip_start
        or data.clip_start <= 0
        or data.type not in ("PERSP", "ORTHO")
    ):
        raise ValueError("invalid camera")
    return projection @ np.linalg.inv(world), tuple(world.flat) + tuple(optics), optics


def intersects(points, triangles, matrix, np):
    """Clip real triangles against the six homogeneous frustum planes."""
    clip = points @ matrix[:, :3].T + matrix[:, 3]
    if not np.isfinite(clip).all():
        raise ValueError("invalid projection")
    w = clip[:, 3]
    mask = np.zeros(len(points), dtype=np.uint8)
    for i in range(6):
        d = clip[:, i // 2]
        mask |= (w < (d if i % 2 else -d)).astype(np.uint8) << i
    a, b, c = mask[triangles].T
    keep = (a & b & c) == 0
    if not keep.any():
        return False
    # An interior vertex on a non-edge-on triangle certifies overlap.
    inside = keep & ((a == 0) | (b == 0) | (c == 0))
    if inside.any():
        tri = clip[triangles[inside][:64]][:, :, [0, 1, 3]]
        if (np.abs(np.linalg.det(tri)) > 0).any():
            return True
    for tri in triangles[keep]:
        poly = list(clip[tri])
        for i in range(6):
            if not poly:
                break
            new = []
            prev = poly[-1]
            for p in poly:
                sign = 1 if i % 2 else -1
                d = p[3] + sign * p[i // 2]
                e = prev[3] + sign * prev[i // 2]
                if (d < 0) != (e < 0):
                    new.append(prev + (p - prev) * (e / (e - d)))
                if d >= 0:
                    new.append(p)
                prev = p
            poly = new
        if len(poly) >= 3:
            xy = np.array([p[:2] / p[3] for p in poly])
            if abs(sum(u[0] * v[1] - u[1] * v[0] for u, v in zip(xy, np.roll(xy, 1, axis=0)))) > 0:
                return True
    return False


def geometry(ob, matrix, np):
    converted = ob.type != "MESH"
    mesh = ob.to_mesh() if converted else ob.data
    try:
        if not mesh or not mesh.polygons:
            return 0, False, None
        xyz = np.empty((len(mesh.vertices), 3), np.float32)
        mesh.vertices.foreach_get("co", xyz.ravel())
        if not np.isfinite(xyz).all():
            raise ValueError("nonfinite mesh")
        digest = hashlib.blake2b(xyz, digest_size=8).digest()
        hit = False
        if matrix is not None:
            tris = np.empty((len(mesh.loop_triangles), 3), np.int32)
            mesh.loop_triangles.foreach_get("vertices", tris.ravel())
            hit = intersects(xyz, tris, matrix, np)
        return len(mesh.polygons), hit, digest
    finally:
        if converted:
            ob.to_mesh_clear()


def active_collections(layer):
    if (
        not layer.exclude
        and not layer.holdout
        and not layer.indirect_only
        and not layer.collection.hide_render
    ):
        yield layer.collection
        for child in layer.children:
            yield from active_collections(child)


def audit(job, report, bpy, np):
    scene = bpy.context.scene
    facts = job["facts"]
    size = job_size(job)
    failures = report["failures"]

    def fail(code):
        if code not in failures:
            failures.append(code)

    report["blender"] = list(bpy.app.version)
    if bpy.app.version[:2] != (4, 5):
        fail("expected Blender 4.5")
    if bpy.context.preferences.filepaths.use_scripts_auto_execute or bpy.app.autoexec_fail:
        fail("autoexec enabled or blocked script dependency")
    report["settings"] = settings(scene)
    channels, owners, images, environment = scan(scene, bpy, report, fail)
    resources(bpy, images, facts["external"], report, fail)
    heroes = set(facts["hero"])
    for key in ("hero", "animated"):
        for i, name in enumerate(facts[key]):
            if name not in owners:
                fail(f"missing {key}[{i}]")
    if scene.render.use_sequencer and scene.sequence_editor and scene.sequence_editor.sequences_all:
        fail("sequence editor overrides scene")
    if not bpy.context.view_layer.use:
        fail("inactive view layer")
    initial = {}
    changed = set()
    editable = set()
    seen = set()
    counts = dict.fromkeys(heroes, 0)
    first_channels = {}
    varying = set()
    camera_states = set()
    contributing = set()
    last_camera = None
    for f in range(1, 97):
        row = {"frame": f, "faces": 0, "visible": 0, "changes": 0}
        report["frames"].append(row)
        errors = []
        try:
            scene.frame_set(f)
            graph = bpy.context.evaluated_depsgraph_get()
            errors.extend(mismatches(settings(scene), job["samples"], size))
            if scene.frame_current != f or scene.frame_current_final != f:
                errors.append("frame time")
            vp = None
            try:
                vp, pose, optics = camera_state(scene, graph, np)
                camera_states.add(pose)
                row["camera_changed"] = last_camera is not None and last_camera != pose
                last_camera = pose
                contributing.add(scene.camera.name)
                row["camera"] = [round(float(v), 7) for v in (*pose[3:12:4], *optics[:3])]
            except Exception:  # noqa: BLE001 - Keep the frame report when Blender rejects camera data.
                errors.append("invalid camera")
            collections = set(active_collections(bpy.context.view_layer.layer_collection))
            for block, paths in channels.items():
                try:
                    values = read_channel(block, paths, graph)
                    if values != first_channels.setdefault(block, values):
                        varying.add(block)
                        row["changes"] += 1
                except Exception:  # noqa: BLE001 - A broken channel must not stop checks on other channels.
                    errors.append("invalid animated property")
            for obj in scene.objects:
                ob = obj.evaluated_get(graph)
                world = np.array(ob.matrix_world)
                name = obj.name
                if not np.isfinite(world).all():
                    errors.append("nonfinite transform")
                    continue
                digest = None
                renderable = not ob.hide_render and any(
                    c in collections for c in obj.users_collection
                )
                if renderable and ob.type in ("LIGHT", "VOLUME", "POINTCLOUD", "CURVES"):
                    contributing.add(name)
                if ob.type in ("MESH", "CURVE", "SURFACE", "FONT", "META"):
                    visible = renderable and ob.visible_camera and not ob.is_holdout
                    matrix = vp @ world if vp is not None and visible and name in heroes else None
                    faces, hit, digest = geometry(ob, matrix, np)
                    if renderable and faces:
                        contributing.add(name)
                    if visible:
                        row["faces"] += faces
                    if faces and name in heroes:
                        seen.add(name)
                        if obj.is_editable and obj.data.is_editable:
                            editable.add(name)
                    if hit:
                        counts[name] += 1
                        row["visible"] += 1
                state = (world.tobytes(), digest)
                if state != initial.setdefault(name, state):
                    changed.add(name)
            if not row["visible"]:
                errors.append("no hero in frustum")
        except Exception as exc:  # noqa: BLE001 - Record any frame failure without disclosing scene data.
            errors.append("evaluation " + type(exc).__name__)
        if errors:
            row["errors"] = sorted(set(errors))
            for code in row["errors"]:
                fail(code)

    for i, name in enumerate(facts["hero"]):
        if name not in seen:
            fail(f"no geometry hero[{i}]")
    if not editable and not report["editable_materials"]:
        fail("no editable components")
    report["editable_heroes"] = len(editable)
    report["hero_frames"] = [counts[n] for n in facts["hero"]]
    report["camera_states"] = len(camera_states)
    report["changed_objects"] = len(changed)
    report["varying_ids"] = len(varying)
    report["animation"] = []
    for i, name in enumerate(facts["animated"]):
        entries = owners.get(name, ())
        kinds = sorted({kind for kind, source in entries})
        varies = name in changed or any(block in varying for _, block in entries)
        report["animation"].append({"sources": kinds, "varied": varies})
        if not entries and name not in changed:
            fail(f"no animation animated[{i}]")
    related_changes = varying & (
        environment | {block for name in contributing for _, block in owners[name]}
    )
    report["varying_scene_ids"] = len(related_changes)
    report["changed_render_objects"] = len(changed & contributing)
    if not changed.intersection(contributing) and not related_changes and len(camera_states) < 2:
        fail("no evaluated change")


def main(path):
    import bpy
    import numpy as np

    check = Path(path)
    job = json.loads(check.read_text(encoding="utf-8"))
    output = Path(job["output"])
    blend = Path(bpy.data.filepath)
    if (
        not check.is_absolute()
        or not output.is_absolute()
        or output.is_symlink()
        or output.resolve() in (check.resolve(), blend.resolve())
        or output.suffix.lower() == ".blend"
    ):
        raise ValueError("unsafe report destination or relative path")
    report = {"passed": False, "failures": validate(job), "blend_sha256": None, "frames": []}
    try:
        if not bpy.data.is_saved or not blend.is_file():
            report["failures"].append("missing saved project")
        else:
            with blend.open("rb") as stream:
                report["blend_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
            if not report["failures"]:
                audit(job, report, bpy, np)
    except Exception as exc:  # noqa: BLE001 - Return a failed report even for unexpected Blender errors.
        report["failures"].append("audit " + type(exc).__name__)
    report["passed"] = not report["failures"] and len(report["frames"]) == 96
    if any(
        isinstance(v, float) and not math.isfinite(v) for v in report.get("settings", {}).values()
    ):
        report.pop("settings")
        report["failures"].append("nonfinite settings")
        report["passed"] = False
    payload = json.dumps(report, allow_nan=False, separators=(",", ":"))
    with tempfile.NamedTemporaryFile(mode="w", dir=output.parent, delete=False) as tmp:
        tmp.write(payload)
    os.replace(tmp.name, output)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1])
