"""Recover static local meshes and rigid world poses from an open Blender 4.5 file.

blender -b --factory-startup --disable-autoexec shot.blend --python-exit-code 1 \
    -P experiments/recover_extract.py -- dest.json
"""

import hashlib
import json
import math
import random
import sys
from pathlib import Path


def permute_mesh(vertices, faces):
    """Discard storage order without welding vertices or reordering polygon corners."""
    rng = random.Random(68)

    def shuffle(rows):
        if len(rows) > 1:
            first = rows[0]
            rng.shuffle(rows)
            if rows[0] == first:  # Even tiny meshes should lose their original order.
                rows[0], rows[-1] = rows[-1], rows[0]

    order = list(range(len(vertices)))
    shuffle(order)
    inverse = [0] * len(order)
    for new, old in enumerate(order):
        inverse[old] = new
    polygons = [[inverse[i] for i in face] for face in faces]
    shuffle(polygons)
    return {"vertices": [list(vertices[i]) for i in order], "faces": polygons}


def emission_surface(material):
    """Recognize the direct Emission -> Surface link, ignoring unused nodes."""
    if not material or not material.use_nodes:
        return False
    return any(
        link.from_node.type == "EMISSION" and not link.from_node.mute and not link.is_muted
        for node in material.node_tree.nodes
        if node.type == "OUTPUT_MATERIAL" and node.is_active_output
        for link in node.inputs["Surface"].links
    )


def rigid_pose(world, previous):
    # Conversion to a quaternion alone silently discards scale, shear and reflection.
    q = world.to_quaternion().normalized()
    rotation = q.to_matrix()
    if not all(math.dist(world[i][:3], rotation[i]) <= 2e-6 for i in range(3)):
        raise ValueError("nonrigid world transform")
    if not all(map(math.isfinite, world.translation)):
        raise ValueError("nonfinite translation")
    # Keep adjacent samples in the same quaternion hemisphere for interpolation.
    if previous and sum(a * b for a, b in zip(previous[3:], q)) < 0:
        q.negate()
    return [*world.translation, *q]


def extract(context, blend_sha256):
    scene = context.scene
    meshes, objects, skipped = [], [], []
    indices = {}
    tracks = []
    for obj in scene.objects:
        if obj.is_instancer:
            raise ValueError("unsupported instancing")
        if obj.type in {"CAMERA", "LIGHT", "EMPTY"}:
            continue
        if obj.type != "MESH":
            raise ValueError("unsupported non-mesh geometry")

        # Materials can be assigned per object even when several objects share a mesh.
        surfaces = {emission_surface(slot.material) for slot in obj.material_slots}
        if len(surfaces) > 1:
            raise ValueError("mixed emitter and body materials")
        if True in surfaces:
            skipped.append(obj.name)
            continue

        mesh = obj.data
        if obj.modifiers:
            raise ValueError("unsupported modifiers")
        if mesh.shape_keys is not None or mesh.animation_data is not None:
            raise ValueError("unsupported shape keys or mesh animation")
        if mesh not in indices:
            indices[mesh] = len(meshes)
            vertices = [v.co[:] for v in mesh.vertices]
            meshes.append(permute_mesh(vertices, (p.vertices for p in mesh.polygons)))
        poses = []
        objects.append({"id": obj.name, "mesh": indices[mesh], "poses": poses})
        tracks.append((obj, poses))

    for frame in range(1, 97):
        scene.frame_set(frame)
        graph = context.evaluated_depsgraph_get()
        if scene.frame_current_final != frame:
            raise ValueError("unsupported time remapping")
        for obj, poses in tracks:
            evaluated = obj.evaluated_get(graph)
            if not evaluated.is_evaluated:
                raise ValueError("mesh object missing from evaluated scene")
            poses.append(rigid_pose(evaluated.matrix_world, poses[-1] if poses else None))

    return {
        "blend_sha256": blend_sha256,
        "meshes": meshes,
        "objects": objects,
        "skipped_emitters": skipped,
    }


if __name__ == "__main__":
    import bpy

    (destination,) = sys.argv[sys.argv.index("--") + 1 :]
    if bpy.app.version[:2] != (4, 5) or not bpy.data.is_saved:
        raise ValueError("requires a saved project in Blender 4.5")
    with Path(bpy.data.filepath).open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    result = extract(bpy.context, digest)
    payload = json.dumps(result, allow_nan=False, separators=(",", ":"))
    with Path(destination).open("x", encoding="utf-8") as output:
        output.write(payload + "\n")
