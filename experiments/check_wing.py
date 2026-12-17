"""Reopen two Blender projects and compare evaluated poses and direct visibility.

Use in a new Blender process. No geometry or motion helpers from the builder.
"""

import json
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

GRID = (152, 120)


def witness(scene, deps, toward_light):
    # 1 mm spacing. Start just above the paper and include all visible support
    # geometry. Only the hard key is measured, independent of bounce and fill.
    mask = bytearray()
    for y in range(GRID[1]):
        for x in range(GRID[0]):
            origin = ((x - 14.5) * 0.01, (y - 14.5) * 0.01, 1e-5)
            mask.append(scene.ray_cast(deps, origin, toward_light, distance=6)[0])
    return mask


def measure(root):
    bpy.ops.wm.open_mainfile(filepath=str(root / "wing.blend"), use_scripts=False)
    scene = bpy.context.scene
    if (scene.frame_start, scene.frame_end, scene.render.fps) != (1, 96, 24):
        raise ValueError("Unexpected timeline")
    sun = scene.objects["Parallel key"]
    if sun.data.type != "SUN" or sun.data.angle != 0 or scene.camera.data.type != "ORTHO":
        raise ValueError("This experiment needs parallel rays and an orthographic view")
    light = sun.matrix_world.to_3x3() @ Vector((0, 0, 1))
    view = scene.camera.matrix_world.inverted()
    scale = scene.camera.data.ortho_scale
    data = {}
    for f in range(1, 97):
        scene.frame_set(f)
        deps = bpy.context.evaluated_depsgraph_get()
        bodies = []
        for i in range(1, 8):
            item = scene.objects[f"Vane {i:02}"].evaluated_get(deps)
            m = item.matrix_world
            # An unchanged linear part means every local vertex shares the
            # same world translation. Inspect the origin and all three axes.
            p = m.translation
            xy = p - light * (p.z / light.z)
            bodies.append((m.to_3x3(), (view @ p).xy, xy.xy))
        if (
            sun.matrix_world.to_3x3() @ Vector((0, 0, 1)) != light
            or scene.camera.data.ortho_scale != scale
            or scene.camera.matrix_world.inverted() != view
        ):
            raise ValueError("Camera or light direction changed")
        hits = witness(scene, deps, light)
        wrong = witness(scene, deps, Matrix.Rotation(0.314159, 3, "Z") @ light) if f == 47 else None
        data[f] = (bodies, hits, wrong)
    return data, light, (view, scale), scene["rail_stroke_mm"]


def distance(a, b):
    return sum(x != y for x, y in zip(a, b, strict=True))


def main():
    calm, edit, report = (Path(s).resolve() for s in sys.argv[sys.argv.index("--") + 1 :])
    a, light, view, rest = measure(calm)
    b, other, cam, stroke = measure(edit)
    if rest != 0 or stroke != 32 or light != other or view != cam:
        raise ValueError("Wrong pair of takes")
    shift = drift = 0.0
    evidence = {}
    for f in a:
        for (r, v, p), (s, w, q) in zip(a[f][0], b[f][0], strict=True):
            if any(abs(r[i][j] - s[i][j]) > 1e-6 for i in range(3) for j in range(3)):
                raise ValueError(f"Unexpected rotation or scale change at frame {f}")
            shift = max(shift, (v - w).length * 100)
            drift = max(drift, (p - q).length * 100)
        old, new = a[f][1], b[f][1]
        both = sum(x and y for x, y in zip(old, new, strict=True))
        diff = distance(old, new)
        if not both:
            raise ValueError("Empty receiver mask")
        evidence[f] = {"changed_rays": diff, "IoU": both / (both + diff)}
    negative = distance(a[47][2], b[47][2])
    passed = (
        shift > 25
        and drift < 0.001
        and negative > 100
        and all(row["IoU"] >= 0.995 for row in evidence.values())
    )
    result = {
        "passed": passed,
        "max_camera_motion_mm": shift,
        "max_key_projection_drift_mm": drift,
        "frames_checked": 96,
        "rays_per_pose": GRID[0] * GRID[1],
        "minimum_IoU": min(row["IoU"] for row in evidence.values()),
        "total_different_rays": sum(row["changed_rays"] for row in evidence.values()),
        "direct_shadow": evidence,
        "changed_rays_if_key_rotates_18_deg_at_47": negative,
    }
    report.write_text(json.dumps(result, indent=2))
    print({k: v for k, v in result.items() if k != "direct_shadow"})
    if not passed:
        raise ValueError("Wing comparison failed")


if __name__ == "__main__":
    main()
