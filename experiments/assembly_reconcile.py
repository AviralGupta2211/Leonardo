"""Reconcile a saved assembly in Blender. Arguments after -- are one of

    artist PART FINISH OUTPUT.blend
    merge INCOMING.json OUTPUT.blend
    check EXPECTED.json

Both JSON files use the compiled assembly schema. EXPECTED includes the artist
override. leo_source tracks the upstream plan, never the local override.
"""

import json
import math
import os
import sys
import tempfile
from pathlib import Path

if __package__:
    from . import assembly_audit as audit
    from .assembly_blend import PALETTE, primitive
    from .meridian import paint
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import assembly_audit as audit
    from assembly_blend import PALETTE, primitive
    from meridian import paint


class Conflict(ValueError):
    """Only controlled diagnostics may enter LEO_EDIT."""


def require(condition, reason):
    if not condition:
        raise Conflict(reason)


def parse_plan(text):
    try:
        return json.loads(text, object_pairs_hook=audit.unique_fields)
    except (ValueError, TypeError, RecursionError):
        raise Conflict("invalid JSON") from None


def index(plan):
    try:
        require(isinstance(plan, dict) and plan.keys() == {"parts"}, "invalid plan")
        parts = audit.index_plan(plan)
        for part in parts.values():
            require(
                part.keys() == {"id", "shape", "size", "start", "end", "finish"},
                "unsupported part fields",
            )
            require(part["finish"] in PALETTE, "unknown finish")
        return parts
    except (audit.AuditError, KeyError, TypeError, ArithmeticError):
        raise Conflict("invalid or duplicate part") from None


def _compare(base, live, target):
    old, new = index(base), index(target)
    require(isinstance(live, dict) and old.keys() == live.keys(), "scene IDs differ from source")
    require(old.keys() <= new.keys(), "removal or rename")
    for key, part in old.items():
        require(isinstance(live[key], str) and live[key] in PALETTE, "unknown scene finish")
        if dict(part, finish=new[key]["finish"]) != new[key]:
            raise Conflict("existing geometry changed")
    return old, new


def reconcile(base, live, incoming):
    """Merge two compiled plans and the live {part ID: finish} map without mutating them."""
    old, new = _compare(base, live, incoming)
    require(new.keys() - old.keys(), "expected an addition")
    resolved = []
    for key, part in new.items():
        finish = part["finish"]
        if key in old and live[key] != old[key]["finish"]:
            require(finish in (old[key]["finish"], live[key]), "competing finishes")
            finish = live[key]
        resolved.append(dict(part, finish=finish))
    return {"parts": resolved}


def check(base, live, expected):
    """Check all geometry metadata against source and finishes against actual slots."""
    _, wanted = _compare(base, live, expected)
    require(wanted.keys() == live.keys(), "unexpected IDs")
    require(all(live[k] == p["finish"] for k, p in wanted.items()), "finish mismatch")


def material_finish(mat):
    """Recognize meridian.paint by values and wiring, independent of datablock names."""
    require(mat and mat.use_nodes and mat.node_tree, "missing shader")
    tree = mat.node_tree
    require(not (mat.animation_data or tree.animation_data), "animated material")
    require(len(tree.nodes) == 2 and len(tree.links) == 1, "unknown shader")
    link = tree.links[0]
    shader = link.from_node
    require(
        shader.type == "BSDF_PRINCIPLED"
        and link.to_node.type == "OUTPUT_MATERIAL"
        and link.to_socket.name == "Surface"
        and not (shader.mute or link.is_muted),
        "unknown shader",
    )
    inputs = shader.inputs
    values = (
        *mat.diffuse_color,
        *inputs["Base Color"].default_value,
        inputs["Metallic"].default_value,
        inputs["Roughness"].default_value,
    )
    for name, (rgb, metallic, rough) in PALETTE.items():
        reference = (*rgb, 1, *rgb, 1, metallic, rough)
        if all(math.isclose(a, b, abs_tol=1e-6) for a, b in zip(values, reference, strict=True)):
            return name
    raise Conflict("unknown material")


def inspect_scene(scene, base):
    parts = index(base)
    objects, live = {}, {}
    for obj in scene.objects:
        if "leo_part" not in obj:
            continue
        key = obj["leo_part"]
        require(
            isinstance(key, str) and key in parts and key not in objects,
            "unexpected or duplicate scene ID",
        )
        require(obj.type == "MESH" and len(obj.material_slots) == 1, "unsupported part object")
        require(
            len(obj.data.vertices)
            == {"box": 8, "cylinder": 128, "sphere": 482}[parts[key]["shape"]],
            "unexpected primitive",
        )
        objects[key] = obj
        live[key] = material_finish(obj.material_slots[0].material)
    require(objects.keys() == parts.keys(), "missing scene ID")

    # Spot-check actual mesh bounds and travel as well as the exact plan metadata.
    frame, subframe = scene.frame_current, scene.frame_subframe
    try:
        for sample in (1, audit.FRAMES // 2, audit.FRAMES):
            scene.frame_set(sample)
            for key, obj in objects.items():
                axes = list(zip(*(obj.matrix_world @ v.co for v in obj.data.vertices)))
                lo, hi = [min(a) for a in axes], [max(a) for a in axes]
                error = audit.bounds_error(parts[key], lo, hi, sample)
                require(error <= audit.TOLERANCE, "scene geometry differs from source")
    finally:
        scene.frame_set(frame, subframe=subframe)
    return objects, live


def save_copy(bpy, output):
    # Save beside the destination so Blender's remapped relative paths stay valid.
    # A hard link publishes the complete file atomically without replacing any entry.
    prefs = bpy.context.preferences.filepaths
    versions = prefs.save_version
    fd, temp = tempfile.mkstemp(dir=output.parent, suffix=".blend")
    os.close(fd)
    try:
        prefs.save_version = 0
        result = bpy.ops.wm.save_as_mainfile(
            filepath=temp, copy=True, relative_remap=True, check_existing=False
        )
        require("FINISHED" in result and os.stat(temp).st_size, "save failed")
        os.link(temp, output)
    finally:
        prefs.save_version = versions
        os.unlink(temp)


def execute(bpy, args):
    require(bpy.data.filepath and bpy.context.mode == "OBJECT", "load a saved assembly")
    scene = bpy.context.scene
    base = parse_plan(scene.get("leo_source"))
    objects, live = inspect_scene(scene, base)
    match args:
        case ["check", path]:
            check(base, live, parse_plan(Path(path).read_text(encoding="utf8")))
            return {"finishes": live}
        case ["artist", key, finish, dest]:
            require(key in objects and finish in PALETTE, "unknown part or finish")
            require(live[key] != finish, "finish already assigned")
            expected = {
                "parts": [
                    dict(p, finish=finish if k == key else live[k]) for k, p in index(base).items()
                ]
            }
        case ["merge", path, dest]:
            incoming = parse_plan(Path(path).read_text(encoding="utf8"))
            expected = reconcile(base, live, incoming)
            base = incoming
        case _:
            raise Conflict("invalid command")

    output = Path(dest).absolute()
    require(output.suffix == ".blend" and not os.path.lexists(output), "expected new blend file")
    materials = {live[k]: obj.material_slots[0].material for k, obj in objects.items()}
    added, changed = [], {}
    for key, part in index(expected).items():
        finish = part["finish"]
        if live.get(key) == finish:
            continue
        if finish not in materials:
            materials[finish] = paint(finish, *PALETTE[finish])
        if key in objects:
            slot = objects[key].material_slots[0]
            slot.link = "OBJECT"  # Leave even a shared mesh's material table untouched.
            slot.material = materials[finish]
            changed[key] = finish
        else:
            primitive(part, materials[finish])
            added.append(key)
    if args[0] == "merge":
        scene["leo_source"] = json.dumps(base, sort_keys=True, allow_nan=False)
    _, actual = inspect_scene(scene, parse_plan(scene["leo_source"]))
    check(base, actual, expected)
    save_copy(bpy, output)
    return {"added": added, "changed": changed, "finishes": actual}


def main():
    import bpy

    try:
        args = sys.argv[sys.argv.index("--") + 1 :]
        report = execute(bpy, args)
        report.update(status="ok", command=args[0])
    except Conflict as exc:
        report = {"status": "conflict", "reason": str(exc)}
    except (
        OSError,
        ValueError,
        LookupError,
        TypeError,
        RuntimeError,
        AttributeError,
        ReferenceError,
        ArithmeticError,
    ):
        report = {"status": "conflict", "reason": "cannot read, verify or save assembly"}
    print("LEO_EDIT=" + json.dumps(report, separators=(",", ":"), sort_keys=True), flush=True)
    if report["status"] == "conflict":
        raise RuntimeError("Assembly edit refused")


if __name__ == "__main__":
    main()
