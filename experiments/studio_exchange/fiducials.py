"""Measure a centered-camera fallback on real rendered alpha, one pose per shifted lens.

Blender 4.5.18 only. Inputs are the trusted camera and landmark CSVs from a local replay.
Use a new destination. All geometry is disposable and generated in an empty file.
"""

import csv
import math
import sys
from itertools import combinations
from pathlib import Path

_RADIUS = 24
_WIN = 36


def points(rows):
    return [(float(r["u_px"]), float(r["v_px"])) for r in rows]


def clearance(rows):
    xy = points(rows)
    if len(xy) != 8 or any(not math.isfinite(a) for pair in xy for a in pair):
        raise ValueError("Need eight finite observations")
    border = min(min(x, y, 1920 - x, 1080 - y) for x, y in xy)
    return min(border, min(math.dist(a, b) / 2 for a, b in combinations(xy, 2)))


def _targets(bpy, row, observations):
    from mathutils import Matrix, Vector

    from experiments.studio_exchange.reframe import convert

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 0
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 3
    scene.render.film_transparent = True
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "16"
    cam = bpy.data.cameras.new("Optic")
    cam.sensor_fit = "HORIZONTAL"
    cam.lens = float(row["focal_mm"])
    cam.clip_start = 0.001
    obj = bpy.data.objects.new("Camera", cam)
    scene.collection.objects.link(obj)
    pose = convert(row, Matrix)
    obj.matrix_world = pose
    scene.camera = obj

    # Use the actual world coordinates and depths. The expected pixels never place a target.
    right, up, back = (pose.col[i].to_3d() for i in range(3))
    vertices, faces = [], []
    for p in observations:
        center = Vector(tuple(float(p[c + "_m"]) for c in "xyz"))
        depth = (pose.translation - center).dot(back)
        if not 0.001 < depth < 100:
            raise ValueError("Target clipped")
        radius = _RADIUS * depth * float(row["width_mm"]) / (1920 * cam.lens)
        first = len(vertices)
        for i in range(128):
            t = math.tau * i / 128
            vertices.append(center + radius * (math.cos(t) * right + math.sin(t) * up))
        faces.append(tuple(range(first, len(vertices))))
    mesh = bpy.data.meshes.new("Targets")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    scene.collection.objects.link(bpy.data.objects.new("Dots", mesh))
    return scene, cam


def _render(bpy, scene, path, w, h):
    import numpy as np

    scene.render.resolution_x, scene.render.resolution_y = w, h
    scene.render.filepath = str(path.absolute())
    if path.is_symlink() or path.exists():
        raise FileExistsError(path)
    if bpy.ops.render.render(write_still=True) != {"FINISHED"}:
        raise ValueError("Render aborted")
    image = bpy.data.images.load(str(path.absolute()), check_existing=False)
    if tuple(image.size) != (w, h) or image.channels != 4:
        raise ValueError("Bad render")
    rgba = np.empty(h * w * 4, dtype="f")
    image.pixels.foreach_get(rgba)
    bpy.data.images.remove(image)
    return rgba.reshape(h, w, 4)[::-1, :, 3].astype("d")


def translate(alpha, x, y):
    """Sample alpha at pixel centers in the wider raster with bilinear interpolation."""
    import numpy as np

    out = np.zeros((1080, 1920))
    for shift, weight in ((x, 1 - x % 1), (x + 1, x % 1)):
        for line, factor in ((y, 1 - y % 1), (y + 1, y % 1)):
            if weight and factor:
                i, j = math.floor(shift), math.floor(line)
                if i < 0 or j < 0 or i + 1920 > alpha.shape[1] or j + 1080 > alpha.shape[0]:
                    raise ValueError("Insufficient overscan")
                out += weight * factor * alpha[j : j + 1080, i : i + 1920]
    return out


def centroid(alpha, point):
    import numpy as np

    x, y = (int(v) - _WIN for v in point)
    a = alpha[y : y + 2 * _WIN, x : x + 2 * _WIN]
    mass = float(a.sum())
    if not math.isclose(mass, math.pi * _RADIUS**2, rel_tol=0.02):
        raise ValueError("Lost or overlapping targets")
    t = np.arange(2 * _WIN) + 0.5
    return (x + float(t @ a.sum(axis=0)) / mass, y + float(t @ a.sum(axis=1)) / mass)


def trial(bpy, row, observations, gate, dest):
    import numpy as np

    if clearance(observations) <= 2 * _WIN:
        raise ValueError("Target windows overlap or touch the edge")
    scene, cam = _targets(bpy, row, observations)
    cam.shift_x = (960 - float(row["cx_px"])) / 1920
    cam.shift_y = (float(row["cy_px"]) - 540) / 1920
    cam.sensor_width = float(row["width_mm"])
    cam.sensor_height = float(row["height_mm"])
    actual = _render(bpy, scene, dest / (row["lens"] + "-shift.png"), 1920, 1080)
    cam.sensor_width, cam.sensor_height = gate["width_mm"], gate["height_mm"]
    cam.shift_x = cam.shift_y = 0
    wide = _render(
        bpy, scene, dest / (row["lens"] + "-wide.png"), gate["width_px"], gate["height_px"]
    )
    x, y = gate["left_px"], gate["top_px"]
    crop = translate(wide, x, y)
    rounded = translate(wide, round(x), round(y))
    xy = points(observations)

    def error(alpha):
        return max(math.dist(centroid(alpha, p), p) for p in xy)

    # A good centroid can still conceal soft or shifted edges.
    delta = np.abs(crop - actual)
    return {
        "frame": int(row["frame"]),
        "markers": len(xy),
        "native_shift_px": error(actual),
        "fractional_px": error(crop),
        "rounded_px": error(rounded),
        "max_alpha_difference": float(delta.max()),
        "absolute_difference_over_coverage": float(delta.sum() / actual.sum()),
    }


def main():
    import bpy

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from experiments.studio_exchange import aperture, stage

    keys, expected, landmarks, receipt, output = sys.argv[sys.argv.index("--") + 1 :]
    keys, landmarks, output = map(Path, (keys, landmarks, output))
    stage.require(bpy.app.version == (4, 5, 18), "Expected Blender 4.5.18")

    def check():
        for path, token in ((keys, expected), (landmarks, receipt)):
            stage.require(path.stat().st_size <= 2_000_000, "Oversize CSV")
            stage.require(stage.digest(path) == token, "CSV changed")

    check()
    recipes = aperture.steps(keys)
    frames = {3: {"Lens01": 35, "Lens03": 73}, 5: {"Lens05": 285}}[len(recipes)]
    with keys.open(newline="") as stream:
        poses = list(csv.DictReader(stream))
    with landmarks.open(newline="") as stream:
        known = list(csv.DictReader(stream))
    output.mkdir(mode=0o700)
    report = {}
    for lens, frame in frames.items():
        row = poses[frame - 1]
        stage.require(row["lens"] == lens, "Camera mismatch")
        rows = known[(frame - 1) * 8 : frame * 8]
        for p in rows:
            stage.require(all(p[k] == row[k] for k in ("edit", "lens", "frame")), "Point mismatch")
        report[lens] = trial(bpy, row, rows, recipes[lens], output)
    check()
    passed = all(
        max(r["native_shift_px"], r["fractional_px"]) <= 0.1 < r["rounded_px"]
        for r in report.values()
    )
    data = {"keys": expected, "reference": receipt, "observations": report, "passed": passed}
    stage.write(output / "Result.json", data)
    stage.require(passed, "Missed target or absent negative control")


if __name__ == "__main__":
    main()
