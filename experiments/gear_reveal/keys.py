"""Name every frame by all that can change its pixels.

Two frames share a key only when the camera, lens, lights, world, render settings and
every visible part agree at five moments of the exposure. A new web on one wheel
therefore renames each frame that shows the wheel anywhere, also those where only its
shadow, reflection or bounce is in the picture.

python -m experiments.gear_reveal.keys TAKE.blend KEYS.json
"""

import argparse
import hashlib
import json
import platform
from pathlib import Path

# Bookkeeping and output paths. Everything else that Blender exposes counts.
IDLE = """
    name name_full session_uid users use_fake_user use_extra_user tag is_evaluated is_editable
    is_embedded_data is_missing is_runtime_data is_library_indirect filepath threads threads_mode
    use_persistent_data frame_path is_movie_format file_extension preview_samples
    preview_threshold bl_idname bl_label bl_description bl_icon bl_static_type
"""
# A node's own place and tint in the editor. On a light the word color means light.
LAYOUT = """
    label location location_absolute width height hide select color use_custom_color dimensions
    warning_propagation show_options show_preview show_texture bl_width_default bl_width_min
    bl_width_max bl_height_default bl_height_min bl_height_max
"""


def _plain(value):
    if isinstance(value, (bool, int, float, str)) or value is None:
        return value
    if isinstance(value, set):
        return sorted(value)
    try:
        return [_plain(v) for v in value]
    except TypeError:
        return repr(value)


def facts(item, idle=IDLE):
    """Every plain property of a Blender struct, without its labels."""
    out, skip = {}, set(idle.split())
    for p in item.bl_rna.properties:
        if p.type in ("POINTER", "COLLECTION") or p.identifier in skip:
            continue
        out[p.identifier] = _plain(getattr(item, p.identifier))
    return out


def digest(value):
    if not isinstance(value, bytes):
        value = json.dumps(value, sort_keys=True).encode()
    return hashlib.sha256(value).hexdigest()


def tree(nodes):
    """Nodes, unlinked values and links of a shader, independent of names and layout."""
    if nodes is None:
        return None
    index = {n.name: i for i, n in enumerate(nodes.nodes)}
    rows = []
    for node in nodes.nodes:
        row = {"type": node.bl_idname, "facts": facts(node, IDLE + LAYOUT)}
        row["in"] = [
            None if s.is_linked else _plain(getattr(s, "default_value", None)) for s in node.inputs
        ]
        row["out"] = [_plain(getattr(s, "default_value", None)) for s in node.outputs]
        ramp = getattr(node, "color_ramp", None)
        if ramp is not None:
            row["ramp"] = [facts(ramp)] + [[e.position, *e.color] for e in ramp.elements]
        rows.append(row)

    def slot(sockets, socket):
        return next(i for i, s in enumerate(sockets) if s == socket)

    links = sorted(
        (
            index[k.from_node.name],
            slot(k.from_node.outputs, k.from_socket),
            index[k.to_node.name],
            slot(k.to_node.inputs, k.to_socket),
        )
        for k in nodes.links
    )
    return digest([rows, links])


def shape(mesh):
    """Evaluated positions, faces, shading normals and material slots."""
    from array import array

    h = hashlib.sha256()
    for items, name, code, width in (
        (mesh.vertices, "co", "f", 3),
        (mesh.loops, "vertex_index", "i", 1),
        (mesh.polygons, "loop_total", "i", 1),
        (mesh.polygons, "material_index", "i", 1),
        (mesh.corner_normals, "vector", "f", 3),
    ):
        data = array(code, [0]) * (len(items) * width)
        items.foreach_get(name, data)
        h.update(data.tobytes())
    return h.hexdigest()


def role(obj):
    return obj.get("leo_wheel", obj.name)


def members(group, seen):
    """The visible parts of a light's group. A light in such a group reaches only some parts."""
    if group is None:
        return None
    if group.children:
        raise ValueError(group.name + " holds other groups. Keys read plain ones.")
    states = [c.light_linking.link_state for c in group.collection_objects]
    return sorted([role(o), s] for o, s in zip(group.objects, states) if o.name in seen)


def take_keys(path):
    import bpy

    bpy.ops.wm.open_mainfile(filepath=str(Path(path).resolve()), use_scripts=False)
    scene = bpy.context.scene
    deps = bpy.context.evaluated_depsgraph_get()
    r, view, layer = scene.render, scene.view_settings, scene.view_layers[0]
    machine = [bpy.app.version_string, bpy.app.build_hash.decode(), platform.machine()]
    rules = [r, r.image_settings, scene.cycles, view, scene.display_settings, layer, layer.cycles]
    layers = [[[a.name, a.type] for a in layer.aovs], tree(scene.node_tree)]
    materials = {m.name: digest([tree(m.node_tree), facts(m)]) for m in bpy.data.materials}
    shapes = {}
    for obj in scene.objects:
        if obj.type != "MESH":
            continue
        owned = [obj.data.animation_data, obj.data.shape_keys]
        if any(o is not None for o in owned):
            raise ValueError(obj.name + " changes shape. Keys assume rigid parts.")
        mesh = obj.evaluated_get(deps).to_mesh()
        slots = [materials[s.material.name] for s in obj.material_slots]
        shapes[obj.name] = digest(
            [shape(mesh), slots, facts(obj.cycles) if hasattr(obj, "cycles") else None]
        )

    half = r.motion_blur_shutter / 2
    moments = (-half, -half / 2, 0.0, half / 2, half)
    rows = []
    for frame in range(scene.frame_start, scene.frame_end + 1):
        seen = {}
        for s in moments:
            t = frame + s
            scene.frame_set(int(t // 1), subframe=t - t // 1)
            if s == 0:
                settings = digest([machine, *map(facts, rules), *layers])
            for obj in scene.objects:
                now = obj.evaluated_get(deps)
                if now.hide_render or obj.type not in ("MESH", "LIGHT", "CAMERA"):
                    continue
                row = seen.setdefault(obj.name, [])
                row.append([list(c) for c in now.matrix_world])
                if obj.type == "LIGHT":
                    row.append(facts(now.data))
                if obj.type == "CAMERA":
                    dof = now.data.dof
                    spot = dof.focus_object.evaluated_get(deps).matrix_world.translation
                    row.append([facts(now.data), facts(dof), list(spot)])
        parts = [["settings", settings], ["world", digest([tree(scene.world.node_tree)])]]
        for obj in scene.objects:
            if obj.name not in seen:
                continue
            fixed = shapes.get(obj.name)
            if obj.type == "LIGHT":
                fixed = tree(obj.data.node_tree)
            linking = obj.light_linking
            groups = [linking.receiver_collection, linking.blocker_collection]
            if any(groups):
                fixed = [fixed, *(members(g, seen) for g in groups)]
            parts.append([role(obj), digest([fixed, seen[obj.name]])])
        rows.append({"frame": frame, "key": digest([frame, parts]), "parts": dict(parts)})
    return rows


def changed(before, after):
    """Which parts differ on each frame of two takes."""
    out = []
    for a, b in zip(before, after, strict=True):
        names = [*a["parts"], *(n for n in b["parts"] if n not in a["parts"])]
        parts = [n for n in names if a["parts"].get(n) != b["parts"].get(n)]
        if bool(parts) != (a["key"] != b["key"]):
            raise ValueError("Keys and parts disagree")
        out.append({"frame": b["frame"], "parts": parts})
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("take", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    args.out.write_text(json.dumps(take_keys(args.take), indent=0) + "\n")
