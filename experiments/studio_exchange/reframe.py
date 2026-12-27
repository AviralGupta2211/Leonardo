"""Rebuild centered physical cameras in an empty Blender and check fractional crop origins.

Test the framing of a fallback for a host without lens shift. No media is read, no plate is
resampled and no native Unreal operation is implied. Inputs are the two trusted CSV exports.
"""

import csv
import math
import sys
from pathlib import Path


def convert(row, Matrix):
    # Stage world Y is the reflection of studio Y. Camera local axes are right, up and back.
    basis = []
    for i, symbol in enumerate("xyz"):
        sign = -1 if i == 1 else 1
        basis.append(
            (
                sign * float(row["r" + symbol]),
                sign * float(row["u" + symbol]),
                -sign * float(row["f" + symbol]),
                sign * float(row[symbol + "_cm"]) / 100,
            )
        )
    return Matrix([*basis, (0, 0, 0, 1)])


def measure(bpy, tracks, observed, recipes, cuts):
    from mathutils import Matrix, Vector

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    cam = bpy.data.cameras.new("Centered")
    obj = bpy.data.objects.new(cam.name, cam)
    scene.collection.objects.link(obj)
    cam.type = "PERSP"
    cam.sensor_fit = "HORIZONTAL"
    cam.shift_x = cam.shift_y = 0
    graph = bpy.context.evaluated_depsgraph_get()
    maximum = rounded = -1
    worst = []
    rows = pixels = 0
    with (
        tracks.open(encoding="utf-8", newline="") as poses,
        observed.open(encoding="utf-8", newline="") as source,
    ):
        keys = csv.DictReader(poses, strict=True)
        points = csv.DictReader(source, strict=True)
        for edit, frames in cuts.items():
            for frame in range(1, frames + 1):
                row = next(keys)
                lens = row["lens"]
                if (row["edit"], row["frame"], row["tick24"]) != (edit, str(frame), str(frame - 1)):
                    raise ValueError("Camera clock changed")
                gate = recipes[lens]
                width, height = gate["width_px"], gate["height_px"]
                pixels += width * height
                left, top = gate["left_px"], gate["top_px"]
                if not (0 <= left <= width - 1920 and 0 <= top <= height - 1080):
                    raise ValueError("Bad crop")
                cam.lens = float(row["focal_mm"])
                cam.sensor_width, cam.sensor_height = gate["width_mm"], gate["height_mm"]
                if not math.isclose(
                    cam.sensor_width / cam.sensor_height, width / height, rel_tol=1e-6
                ):
                    raise ValueError("Inconsistent filmback")
                obj.matrix_world = convert(row, Matrix)
                graph.update()
                matrix = (
                    obj.calc_matrix_camera(graph, x=width, y=height) @ obj.matrix_world.inverted()
                )
                seen = set()
                for _ in range(8):
                    point = next(points)
                    index = (point["part"], point["vertex"])
                    if index in seen or any(point[k] != row[k] for k in ("edit", "frame", "lens")):
                        raise ValueError("Unpaired point")
                    seen.add(index)
                    x, y, z = (float(point[c + "_m"]) for c in "xyz")
                    u, v = float(point["u_px"]), float(point["v_px"])
                    a, b, _, d = matrix @ Vector((x, y, z, 1))
                    if d <= 0:
                        raise ValueError("Behind camera")
                    dx = width * (1 + a / d) / 2 - u
                    dy = height * (1 - b / d) / 2 - v
                    error = math.hypot(dx - left, dy - top)
                    if not math.isfinite(error):
                        raise ValueError("Bad projection")
                    rounded = max(rounded, math.hypot(dx - round(left), dy - round(top)))
                    if error > maximum:
                        maximum = error
                        worst = [edit, frame, lens, *index]
                    rows += 1
        if next(keys, None) is not None or next(points, None) is not None:
            raise ValueError("Unexpected samples")
    return {
        "apertures": recipes,
        "rows": rows,
        "max_px": maximum,
        "rounded_max_px": rounded,
        "worst": worst,
        "raster_ratio": pixels / (sum(cuts.values()) * 1920 * 1080),
        "passed": maximum <= 0.1 < rounded,
    }


def main():
    import bpy

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from experiments.studio_exchange import aperture, stage

    film, source, keys_sha, points, points_sha, target = sys.argv[sys.argv.index("--") + 1 :]
    stage.require(bpy.app.version == (4, 5, 18), "Requires Blender 4.5.18")
    count = stage.CONFIG[film][0]
    source, points = Path(source), Path(points)
    files = [source, points]
    for path in files:
        stage.require(path.stat().st_nlink == 1 and path.stat().st_size <= 2_000_000, "CSV size")
    stage.require(list(map(stage.digest, files)) == [keys_sha, points_sha], "CSV mismatch")
    schedule = {"Original": count, "Revision": count}
    result = measure(bpy, source, points, aperture.steps(source), schedule)
    stage.require(list(map(stage.digest, files)) == [keys_sha, points_sha], "Changed CSV")
    report = dict(film=film, keys=keys_sha, points=points_sha, **result)
    stage.write(Path(target), report)
    stage.require(result["passed"], "Incorrect framing or missing rounding control")


if __name__ == "__main__":
    main()
