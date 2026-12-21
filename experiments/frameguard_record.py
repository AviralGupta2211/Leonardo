"""Validate the reopened solve against exported triangle vertices and independent poses."""

import argparse
import math
from pathlib import Path

from leonardo.gear_check import inspect

from . import alloy_control, alloy_record
from .alloy_relief import paired
from .alloy_transfer import build
from .finish_record import check_archive_cost
from .frameguard_camera import MARGIN, PAD
from .gear_clearance import certify
from .halo_run import digest, write
from .lathe_record import archive, matches, read
from .lathe_schema import require


def compare_poses(old, new, step):
    matches(new, {k: old[k] for k in ("objects", "triangles", "sky")})
    for scene in (old, new):
        require([f["frame"] for f in scene["frames"]] == alloy_record.MOVIE, "Wrong poses")
    for a, b in zip(old["frames"], new["frames"], strict=True):
        matches(b, {k: a[k] for k in ("frame", "transforms", "lights")})
        before, after = a["camera"], b["camera"]
        require(
            len(before) == len(after) == 16 and before[3:] == after[3:],
            "Camera rotation or optics changed",
        )
        expected = [x - step * u for x, u in zip(before[:3], before[4:7], strict=True)]
        require(math.dist(expected, after[:3]) <= 2e-6, "Wrong on-axis translation")


def framing(audit):
    result = {}
    for k, w in audit["wheels"].items():
        require(
            [item["frame"] for item in w["screen_bounds"]] == alloy_record.MOVIE, "Missing pose"
        )
        margins = []
        for item in w["screen_bounds"]:
            a, b, c, d = item["bounds"]
            require(all(map(math.isfinite, (a, b, c, d))) and a < c and b < d, "Bad projection")
            margins.append(min(a, b, 1 - c, 1 - d))
        result[k] = {
            "min_margin": min(margins),
            "frame": margins.index(min(margins)) + 1,
            "outside": sum(m < 0 for m in margins),
            "short": sum(m < MARGIN for m in margins),
        }
    return result


def solve_again(scene, triangles, wheels):
    # Recompute from unshifted, exported triangles in camera coordinates. No Blender matrix calls.
    import numpy as np

    positions = np.fromfile(triangles, dtype="<f4").reshape(-1, 8, 4)[:, :3, :3]
    support = 0.0
    counts = {}
    margins = [0.5] * len(scene["frames"])
    for j, obj in enumerate(scene["objects"]):
        if obj["name"] not in wheels:
            continue
        start = obj["offset"]
        vertices = positions[start : start + obj["count"]].reshape(-1, 3)
        points = np.unique(vertices, axis=0).astype("float64")
        counts[obj["name"]] = len(points)
        for index, frame in enumerate(scene["frames"]):
            c = frame["camera"]
            matrix = np.array(frame["transforms"][j]).reshape(4, 3)
            axes = np.array([c[8:11], c[12:15], c[4:7]]).T
            eye = points @ (matrix[:3] @ axes) + (matrix[3] - c[:3]) @ axes
            require(np.min(eye[:, 2]) > 0.1, "Check near plane separately")
            xy = np.maximum(np.abs(eye[:, 0]), np.abs(eye[:, 1]) * 16 / 9)
            required = xy / (c[3] * (1 - 2 * MARGIN)) - eye[:, 2]
            margins[index] = min(margins[index], float(0.5 - 0.5 * np.max(xy / eye[:, 2]) / c[3]))
            support = max(support, float(np.max(required)))
    require(set(counts) == set(wheels), "Missing tagged parts")
    return {
        "support": support,
        "exported_positions": counts,
        "min_margin": min(margins),
        "outside_frames": sum(m < 0 for m in margins),
        "short_frames": sum(m < MARGIN for m in margins),
    }


def validate(hero, root, name, assembly=False):
    original, adjusted = [alloy_control.inputs(p / "design", name) for p in (hero, root)]
    matches(adjusted, {k: original[k] for k in ("scene_sha256", "measured_sha256")})
    camera = read(root / "design" / (name + "-camera.json"))
    matches(
        camera,
        {
            "source_blend_sha256": original["project"],
            "destination_blend_sha256": adjusted["project"],
            "plan_sha256": original["scene_sha256"],
            "margin": MARGIN,
            "roundoff": PAD,
            "frames_checked": 96,
        },
    )
    require(camera["applied_dolly"] == camera["lower_bound"] + PAD, "Dolly budget")
    before, after = [framing(read(p / "design" / (name + "-report.json"))) for p in (hero, root)]
    require(
        before.keys() == after.keys() and all(t["short"] == 0 for t in after.values()),
        "Framing failed",
    )
    measured = read(root / "design" / (name + "-report.measured.json"))
    require(inspect(measured)["passed"] and certify(measured)["passed"], "Mechanical regression")
    original_scene, new_scene = [read(p / ("export" + name) / "scene.json") for p in (hero, root)]
    for r, p, project in ((original_scene, hero, original), (new_scene, root, adjusted)):
        matches(
            r,
            {"project": project["project"], "triangles": digest(p / ("export" + name) / "tri.bin")},
        )
    compare_poses(original_scene, new_scene, camera["applied_dolly"])
    targets = set(before)
    if assembly:
        targets = {o["name"] for o in original_scene["objects"]} - {"Studio tabletop"}
        require(
            "Lower case" in targets and len(targets) == len(original_scene["objects"]) - 1,
            "Assembly inventory",
        )
    require(set(camera["vertices_per_frame"]) == targets, "Wrong part set")
    solution = solve_again(original_scene, hero / ("export" + name) / "tri.bin", targets)
    repaired = solve_again(new_scene, root / ("export" + name) / "tri.bin", targets)
    require(repaired["min_margin"] >= MARGIN, "Reopened crop")
    require(abs(solution["support"] - camera["lower_bound"]) <= 1e-5, "Support disagreement")
    return {
        "camera": camera,
        "before": before,
        "after": after,
        "check": solution,
        "reopened": repaired,
        "source": original,
        "adjusted": adjusted,
    }


def collect(hero, root, alloy, finish, oidn, geometry_only=False, assembly=False):
    shots = {}
    require((root / "paired.metal").read_bytes() == paired(build(alloy)), "Changed shader")
    require(digest(root / "alloy") == digest(alloy / "alloy"), "Renderer changed")
    for name in alloy_record.SHOTS:
        result = shots[name] = validate(hero, root, name, assembly)
        if not geometry_only:
            stem = "movie" + name
            entry = ("movie", 1080, True, (16, 3, "paired", "paired.metal"))
            run = alloy_record.verify(root, name, finish, oidn, entry)
            movie = archive(root / stem, root / (stem + "-lossless"), run["sha256"])
            check_archive_cost(movie["timings"])
            result.update(run=run, movie_sha256=movie["movie_sha256"], movie_cost=movie["timings"])
    return shots


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("hero", "root", "alloy", "finish", "oidn", "output"):
        p.add_argument(k, type=Path)
    p.add_argument("--geometry-only", action="store_true")
    p.add_argument("--assembly", action="store_true")
    a = p.parse_args()
    write(a.output, collect(a.hero, a.root, a.alloy, a.finish, a.oidn, a.geometry_only, a.assembly))
