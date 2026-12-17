"""Read one trusted Studio tabletop save in a fresh Blender 4.5 process.

blender -b shot.blend --python-exit-code 1 --python radiance_observe.py -- /new/report.json

Only the report is written. Compare observations with verify() on the host.
This checks saved scene properties and integer-frame evaluations, not pixels.
"""

import hashlib
import json
import math
import sys
from array import array
from pathlib import Path

_EXPOSURE = "view_settings.exposure"
_DIGESTS = {"camera", "geometry", "lights", "materials", "settings"}


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_encode(value).encode()).hexdigest()


def _numbers(values, count):
    return (
        isinstance(values, list)
        and len(values) == count
        and all(type(x) is int or (type(x) is float and math.isfinite(x)) for x in values)
    )


def _sha(value):
    return (
        isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)
    )


def _validate(report, count, edited):
    fields = {"timing", "render", "animation", "frames", "exposures", "exposure_keys"}
    if not isinstance(report, dict) or report.keys() != fields:
        raise ValueError("Incomplete tabletop observation")
    timing = report["timing"]
    if not isinstance(timing, dict) or any(
        type(timing.get(k)) is not int or timing[k] != v
        for k, v in (("start", 1), ("end", count), ("step", 1))
    ):
        raise ValueError("Unexpected frame range")
    if (
        not _numbers([timing.get("fps"), timing.get("fps_base")], 2)
        or min(timing["fps"], timing["fps_base"]) <= 0
    ):
        raise ValueError("Invalid frame rate")
    render = report["render"]
    if (
        not isinstance(render, dict)
        or render.get("engine") != "CYCLES"
        or not _numbers(render.get("resolution"), 3)
        or min(render["resolution"]) <= 0
        or type(render.get("samples")) is not int
        or render["samples"] < 1
        or not _sha(report["animation"])
    ):
        raise ValueError("Missing Cycles or animation evidence")
    rows = report["frames"]
    if not isinstance(rows, list) or len(rows) != count or not _numbers(report["exposures"], count):
        raise ValueError("Expected one measurement per frame")
    for i, row in enumerate(rows, 1):
        if (
            not isinstance(row, dict)
            or row.keys() != _DIGESTS | {"frame", "pose", "sun_direction"}
            or type(row["frame"]) is not int
            or row["frame"] != i
            or not _numbers(row["pose"], 12)
            or not _numbers(row["sun_direction"], 3)
            or not all(_sha(row[name]) for name in _DIGESTS)
        ):
            raise ValueError(f"Incomplete observation at frame {i}")
    for field in ("pose", "sun_direction"):
        if not any(math.dist(row[field], rows[0][field]) > 1e-5 for row in rows[1:]):
            raise ValueError(f"No measured motion in {field}")
    keys = report["exposure_keys"]
    if not isinstance(keys, list) or not all(_numbers(key, 2) for key in keys):
        raise ValueError("Invalid exposure keys")
    if edited and [key[0] for key in keys] != list(range(1, count + 1)):
        raise ValueError("Edited exposure needs an active key at each frame")


def verify(original, edited, exposures):
    """Require absolute EV at every edited frame and exact equality of protected evidence."""
    if (
        not isinstance(exposures, list)
        or len(exposures) < 2
        or not _numbers(exposures, len(exposures))
    ):
        raise ValueError("Expected a list of finite absolute exposures")
    _validate(original, len(exposures), False)
    _validate(edited, len(exposures), True)
    for field in ("timing", "render", "animation"):
        if _encode(original[field]) != _encode(edited[field]):
            raise ValueError(f"Changed {field}")
    for a, b in zip(original["frames"], edited["frames"], strict=True):
        for name in sorted(a):
            if _encode(a[name]) != _encode(b[name]):
                raise ValueError(f"Changed {name} at frame {a['frame']}")
    for ev, measured, (frame, keyed) in zip(
        exposures, edited["exposures"], edited["exposure_keys"], strict=True
    ):
        # Blender stores both the RNA property and F-curve coordinates as floats.
        if max(abs(ev - measured), abs(ev - keyed)) > 1e-6:
            raise ValueError(f"Wrong exposure at frame {frame}")
    return True


def _plain(value):
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    if isinstance(value, set):
        return sorted(value)
    return [_plain(v) for v in value]


def _settings(owner, *skip):
    """Capture writable scalar, enum and vector RNA. Follow relevant pointers explicitly."""
    if owner is None:
        return None
    return {
        p.identifier: _plain(getattr(owner, p.identifier))
        for p in owner.bl_rna.properties
        if p.type not in {"COLLECTION", "POINTER"}
        and not p.is_readonly
        and p.identifier not in ("tag", "filepath", *skip)
    }


def _name(item):
    return item.name if item is not None else None


def _curves(owner):
    anim = getattr(owner, "animation_data", None)
    if not anim:
        return
    if anim.drivers or anim.nla_tracks:
        raise ValueError("Expected direct Studio keyframes")
    if not anim.action:
        return
    if not anim.action_slot:
        raise ValueError("Missing active action slot")
    # In 4.5 the legacy action.fcurves collection can describe a different slot.
    for layer in anim.action.layers:
        for strip in layer.strips:
            bag = strip.channelbag(anim.action_slot)
            if bag:
                for curve in bag.fcurves:
                    if (
                        curve.mute
                        or not curve.is_valid
                        or curve.modifiers
                        or (curve.group and curve.group.mute)
                        or curve.sampled_points
                    ):
                        raise ValueError(f"Unsupported F-curve on {owner.name}")
                    yield curve


def _animation(scene, owners):
    keys = None
    protected = {}
    for name, owner in owners.items():
        curves = []
        for curve in _curves(owner):
            if owner is scene and curve.data_path == _EXPOSURE:
                if keys is not None or curve.array_index != 0:
                    raise ValueError("Ambiguous exposure curve")
                keys = [list(point.co) for point in curve.keyframe_points]
                continue
            points = [
                (
                    list(k.co),
                    k.interpolation,
                    list(k.handle_left),
                    list(k.handle_right),
                    k.handle_left_type,
                    k.handle_right_type,
                    k.easing,
                )
                for k in curve.keyframe_points
            ]
            curves.append((curve.data_path, curve.array_index, curve.extrapolation, points))
        if curves:
            protected[name] = curves
    return keys or [], _digest(protected)


def _mesh(mesh):
    """Hash evaluated topology, positions, material slots and shading in mesh order."""
    h = hashlib.sha256()
    fields = [
        (mesh.vertices, "co", 3, "f"),
        (mesh.edges, "vertices", 2, "i"),
        (mesh.loops, "vertex_index", 1, "i"),
        (mesh.polygons, "loop_start", 1, "i"),
        (mesh.polygons, "material_index", 1, "i"),
    ]
    # Blender 4.5 exposes evaluated split normals per corner, including custom values.
    normals = getattr(mesh, "corner_normals", None)
    if normals is not None:
        fields.append((normals, "vector", 3, "f"))
    for items, field, width, code in fields:
        values = array(code, [0]) * (width * len(items))
        items.foreach_get(field, values)
        if sys.byteorder != "little":
            values.byteswap()
        h.update(len(values).to_bytes(8, "little"))
        h.update(values)
    h.update(bytes(p.use_smooth for p in mesh.polygons))

    # Sharpness can change without changing the normals on coplanar faces.
    sharp = bytes(getattr(e, "use_edge_sharp", False) for e in mesh.edges)
    if any(sharp):
        h.update(b"use_edge_sharp")
        h.update(sharp)
    attributes = getattr(mesh, "attributes", {})
    for name in ("sharp_edge", "sharp_face"):
        attr = attributes.get(name)
        if attr is not None:
            h.update(name.encode())
            h.update(bytes(item.value for item in attr.data))
    if getattr(mesh, "has_custom_normals", False):
        h.update(b"custom_normals")
    return h.hexdigest()


def _geometry(original, obj):
    if obj.type == "MESH":
        return _mesh(obj.data)
    if obj.type == "CURVE":
        # Studio's handles and stems are Bezier curves. Their editable controls
        # and render resolution need not be recoverable from viewport triangles.
        data = original.data
        splines = [
            (s.type, _settings(s), [_settings(p) for p in s.bezier_points]) for s in data.splines
        ]
        mesh = obj.to_mesh()
        try:
            return _settings(data), splines, _mesh(mesh)
        finally:
            obj.to_mesh_clear()
    if obj.type != "EMPTY":
        raise ValueError(f"Unexpected tabletop object {obj.type}")


def _transform(obj):
    return {
        "type": obj.type,
        "data": _name(obj.data),
        "parent": _name(obj.parent),
        "cycles": _settings(getattr(obj, "cycles", None)),
        "world": _plain(obj.matrix_world),
        "basis": _plain(obj.matrix_basis),
        "parent_inverse": _plain(obj.matrix_parent_inverse),
        "rotation_mode": obj.rotation_mode,
        "visibility": [
            obj.hide_render,
            obj.is_holdout,
            obj.is_shadow_catcher,
            obj.visible_camera,
            obj.visible_diffuse,
            obj.visible_glossy,
            obj.visible_transmission,
            obj.visible_volume_scatter,
            obj.visible_shadow,
        ],
        "slots": [(s.link, _name(s.material)) for s in obj.material_slots],
        "modifiers": [_settings(m) for m in obj.modifiers],
    }


def _shader(owner, images):
    settings = _settings(owner), _settings(getattr(owner, "cycles", None))
    tree = owner.node_tree
    if not tree:
        return settings
    nodes = {}
    for node in tree.nodes:
        if node.type == "GROUP":
            raise ValueError("Unexpected shader group")
        spec = nodes[node.name] = {
            "type": node.bl_idname,
            "settings": _settings(node, "select", "location", "width", "height"),
            "inputs": [
                (s.identifier, _plain(getattr(s, "default_value", None))) for s in node.inputs
            ],
            "outputs": [
                (s.identifier, _plain(getattr(s, "default_value", None))) for s in node.outputs
            ],
        }
        if hasattr(node, "color_ramp"):
            ramp = node.color_ramp
            spec["ramp"] = _settings(ramp), [(e.position, list(e.color)) for e in ramp.elements]
        if hasattr(node, "texture_mapping"):
            spec["mapping"] = _settings(node.texture_mapping)
        if hasattr(node, "object"):
            spec["object"] = _name(node.object)
        image = getattr(node, "image", None)
        if image is not None:
            if image.name not in images:
                if not image.packed_file:
                    raise ValueError("Expected packed Studio texture")
                images[image.name] = hashlib.sha256(image.packed_file.data).hexdigest()
            spec["image"] = images[image.name], image.colorspace_settings.name, image.alpha_mode
    links = sorted(
        (
            l.from_node.name,
            l.from_socket.identifier,
            l.to_node.name,
            l.to_socket.identifier,
            l.is_muted,
        )
        for l in tree.links
    )
    return settings, nodes, links


def _layer(layer):
    return (
        layer.name,
        layer.exclude,
        layer.holdout,
        layer.indirect_only,
        layer.collection.hide_render,
        sorted(obj.name for obj in layer.collection.objects),
        [_layer(child) for child in layer.children],
    )


def _render(scene, layer):
    r, c, view = scene.render, scene.cycles, scene.view_settings
    summary = {
        "engine": r.engine,
        "resolution": [r.resolution_x, r.resolution_y, r.resolution_percentage],
        "samples": c.samples,
        "device": c.device,
        "seed": c.seed,
        "denoise": c.use_denoising,
        "transform": view.view_transform,
        "look": view.look,
        "gamma": view.gamma,
    }
    if (
        scene.use_nodes
        or (scene.sequence_editor and len(scene.sequence_editor.strips))
        or view.use_curve_mapping
    ):
        raise ValueError("Expected Studio's direct color pipeline")
    settings = (
        summary,
        _settings(r),
        _settings(r.image_settings),
        _settings(c),
        _settings(view, "exposure"),
        _settings(scene.display_settings),
        _settings(scene.unit_settings),
        _settings(layer),
        _settings(layer.cycles),
        _layer(layer.layer_collection),
        _name(layer.material_override),
        _name(getattr(layer, "world_override", None)),
    )
    return summary, _digest(settings)


def _frame(scene, graph, images):
    geometry, lights, materials = {}, {}, {}
    sun = None
    camera = scene.camera.evaluated_get(graph)
    for original in scene.objects:
        obj = original.evaluated_get(graph)
        state = _transform(obj)
        if obj.type == "LIGHT":
            light = obj.data
            lights[obj.name] = state, light.type, _shader(light, images)
            if light.type == "SUN":
                if sun is not None or obj.hide_render or light.energy <= 0 or max(light.color) <= 0:
                    raise ValueError("Expected one active Sun")
                sun = [-obj.matrix_world[i][2] for i in range(3)]
                length = math.hypot(*sun)
                if not length:
                    raise ValueError("Degenerate Sun direction")
                sun = [x / length for x in sun]
        elif obj.type != "CAMERA":
            geometry[obj.name] = state, _geometry(original, obj)
            for slot in obj.material_slots:
                mat = slot.material
                if mat and mat.name not in materials:
                    materials[mat.name] = _shader(mat, images)
    if sun is None or not materials:
        raise ValueError("Missing Sun or tabletop materials")
    lens = camera.data
    pose = camera.matrix_world.normalized()
    return {
        "pose": [x for row in list(pose)[:3] for x in row],
        "sun_direction": sun,
        "camera": _digest(
            (
                camera.name,
                _transform(camera),
                _settings(lens),
                _settings(lens.dof),
                _name(lens.dof.focus_object),
            )
        ),
        "lights": _digest((lights, _shader(scene.world, images))),
        "materials": _digest(materials),
        "geometry": _digest(geometry),
    }


def observe(context):
    """Read the already opened project without consulting its plan, paths or render logs."""
    scene = context.scene
    if (
        not scene.camera
        or sum(o.type == "CAMERA" for o in scene.objects) != 1
        or len(scene.view_layers) != 1
        or scene.render.engine != "CYCLES"
        or not any(
            o.type == "MESH"
            and o.name.startswith("Hero.")
            and o.parent
            and o.parent.name.startswith("Assembly.")
            for o in scene.objects
        )
    ):
        raise ValueError("Expected a Studio tabletop shot")
    timing = {
        "start": scene.frame_start,
        "end": scene.frame_end,
        "step": scene.frame_step,
        "fps": scene.render.fps,
        "fps_base": scene.render.fps_base,
    }
    if timing["start"] != 1 or timing["step"] != 1 or not 2 <= timing["end"] <= 240:
        raise ValueError("Unexpected Studio timeline")
    owners = {"scene": scene, "world": scene.world}
    for obj in scene.objects:
        owners["object/" + obj.name] = obj
        owners["data/" + obj.name] = obj.data
        for slot in obj.material_slots:
            if slot.material:
                owners["material/" + slot.material.name] = slot.material
    for name, owner in list(owners.items()):
        if getattr(owner, "node_tree", None):
            owners["nodes/" + name] = owner.node_tree
    keys, animation = _animation(scene, owners)
    frames, exposures, images = [], [], {}
    for number in range(1, scene.frame_end + 1):
        scene.frame_set(number)
        graph = context.evaluated_depsgraph_get()
        exposures.append(scene.view_settings.exposure)
        summary, settings = _render(scene, context.view_layer)
        if number == 1:
            render = summary
        frames.append({"frame": number, "settings": settings, **_frame(scene, graph, images)})
    return {
        "timing": timing,
        "render": render,
        "animation": animation,
        "frames": frames,
        "exposures": exposures,
        "exposure_keys": keys,
    }


def _write(context, destination):
    payload = _encode(observe(context))
    with destination.open("x", encoding="utf-8") as output:
        output.write(payload + "\n")


def main():
    import bpy

    args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if len(args) != 1 or not bpy.data.filepath:
        raise ValueError("Open a saved project and specify -- /new/observation.json")
    _write(bpy.context, Path(args[0]))


if __name__ == "__main__":
    main()
