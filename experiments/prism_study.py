"""CPU-only projection estimate from existing Forge exports and Window receipts."""

import math
from functools import cache
from itertools import product
from pathlib import Path
from statistics import median

from PIL import Image, ImageChops

from . import (
    forge_design,
    interval_stage,
    prism_cycles,
    prism_support,
    window_film,
    window_plan,
    window_run,
)
from .alloy_cycles import digest
from .lathe_schema import require

SIZE = 1920, 1080
DELIVERY = Path("output/delivery")
HERO = Path("output/forge/hero")


def control(stage, source, shot, number, mode):
    """Check settings, exposure witnesses and schedule. No movie readback here."""
    root = DELIVERY / f"window{number}" / f"{shot}-{mode}"
    data = window_run.read(root / "result.json")
    plan = window_run.read(root / "plan.json")
    job = data["job"]
    expected = dict(
        source,
        mode=mode,
        size=list(SIZE),
        samples=8,
        adaptive=0.05,
        seed=37,
        transport="tga",
        movie=number == 2,
        save_png=number == 1,
        grid=32,
        margin=32,
    )
    require(
        all(job[k] == v for k, v in expected.items())
        and data["trim"] == window_film.TRIM
        and data["plan_sha256"] == digest(root / "plan.json"),
        f"Incompatible {root}",
    )
    window_run.check_worker(job, plan, data, data["worker"]["wall_s"])
    if number == 1:
        window_run.checked(stage, root)
    else:
        worker = window_run.read(root / "worker.json")
        require(
            digest(root / "worker.json") == data["worker_sha256"]
            and worker["writes"]
            == [
                {key: row[key] for key in ("frame", "rect", "pose", "seconds")}
                for row in data["writes"]
            ]
            and worker["job"] == job
            and worker["plan_sha256"] == data["plan_sha256"]
            and data["sink"]["rgb_sha256"]
            == data["sink"]["decoded_rgb_sha256"]
            == [row["rgb_sha256"] for row in data["writes"]],
            "Inconsistent worker or sink",
        )
    return data, plan


def camera(frame, width):
    """Analytic Interval look-at in Blender's horizontal sensor convention."""
    import numpy as np

    eye, focus, shift = interval_stage.camera_pose(frame, width)
    forward = np.subtract(focus, eye)
    forward /= math.hypot(*forward)
    right = np.cross(forward, [0, 0, 1])
    right /= math.hypot(*right)
    up = np.cross(right, forward)
    scale = 2 * 59 / 36
    rows = np.array([right * scale - 2 * shift * forward, up * scale * 16 / 9, forward, forward])
    return np.column_stack([rows, -rows @ eye])


def slabs(width, inset):
    # The real planner reads the evaluated bevel. Bracket the planning
    # estimate with the stock corners and the corners of the flat faces.
    for w, h, depth, z, bevel in [
        (width, 2.55, 0.146, -0.4932, 0.054),
        (width - 0.12, 2.43, 0.029, -0.581, 0.009),
        (width - 0.18, 2.37, 0.134, -0.663, 0.04),
    ]:
        yield [
            (sx * (w / 2 - dx), sy * (h / 2 - dy), z + sz * (depth / 2 - dz))
            for sx, sy, sz in product((-1, 1), repeat=3)
            for dx, dy, dz in (
                [(0, bevel, bevel), (bevel, 0, bevel), (bevel, bevel, 0)] if inset else [(0, 0, 0)]
            )
        ]


def dense_oracle(clouds, frame, width, slabs_xyz):
    """Independently project every exported triangle corner on the pilot poses."""
    import numpy as np

    eye, focus, shift = interval_stage.camera_pose(frame["frame"], width)
    back = np.subtract(eye, focus)
    back /= math.hypot(*back)
    azimuth = math.atan2(back[0], -back[1])
    right = (math.cos(azimuth), math.sin(azimuth), 0)
    up = np.cross(back, right)
    focal_px = 1920 * 59 / 36

    def bounds(points):
        delta = points - eye
        depth = -(delta @ back)
        require(depth.min() > 0.1, "Unexpected near-plane intersection")
        u = 960 - 1920 * shift + focal_px * (delta @ right) / depth
        v = 540 - focal_px * (delta @ up) / depth
        return (
            math.floor(u.min()) - 8,
            math.floor(v.min()) - 8,
            math.ceil(u.max()) + 8,
            math.ceil(v.max()) + 8,
        )

    boxes = [bounds(np.asarray(plate)) for plate in slabs_xyz]
    for index, xyz in clouds.items():
        pose = np.asarray(frame["transforms"][index])
        boxes.append(bounds(xyz @ pose[:9].reshape(3, 3) + pose[9:]))
    return window_plan.union(boxes)


def estimate(shot, source):
    """Only the former tabletop is replaced. Verify export against Interval's parent."""
    import numpy as np

    export = HERO / f"export{shot}"
    design = HERO / "design"
    path = export / "tri.bin"
    scene, sha = forge_design.read_hashed(export / "scene.json")
    plan, design_sha = forge_design.read_hashed(design / f"{shot}.json")
    receipt = window_run.read(design / f"{shot}-receipt.json")
    require(
        design_sha == source["scene_sha256"]
        and sha == receipt["sha256"][f"export{shot}/scene.json"],
        "Wrong input",
    )
    count = forge_design.validate_export(scene, path, source["parent"], plan, "hero")
    width = (sum(w["teeth"] for w in plan["wheels"]) + 2) * plan["module"] + 0.86
    xyz = np.memmap(path, "<f4", "r", shape=(count, 32))[:, :12].reshape(count, 3, 4)[:, :, :3]
    objects = scene["objects"]
    require([o["name"] for o in objects].count("Studio tabletop") == 1, "Unexpected table")
    clouds = {}
    boxes = {}
    for i, obj in enumerate(objects):
        if obj["name"] == "Studio tabletop":
            continue
        first = obj["offset"]
        points = xyz[first : first + obj["count"]].reshape(-1, 3)
        clouds[i] = points
        boxes[i] = list(product(*zip(points.min(0).tolist(), points.max(0).tolist(), strict=True)))

    @cache
    def hull(index):
        return prism_support.support_hull(clouds[index].tolist())

    inner, outer, coarse = [], [], []
    for frame in scene["frames"]:
        clip = camera(frame["frame"], width)
        meshes = []
        for i, corners in boxes.items():
            world = np.eye(4)
            world[:3] = np.reshape(frame["transforms"][i], (4, 3)).T
            meshes.append(((clip @ world).tolist(), corners, lambda i=i: hull(i)))
        stock = list(slabs(width, False))
        for inset, bounds in [(False, outer), (True, inner)]:
            plates = [
                (clip.tolist(), box, lambda p=p: p)
                for box, p in zip(stock, slabs(width, inset), strict=True)
            ]
            bounds.append(prism_support.refine(meshes + plates, 0.1, SIZE))
            if not inset:
                if frame["frame"] in window_plan.PILOT:
                    require(
                        dense_oracle(clouds, frame, width, stock) == bounds[-1],
                        "Reduced hull disagrees with dense pilot projection",
                    )
                coarse.append(
                    window_plan.union(
                        prism_support.projected(mat, box, 0.1, SIZE)
                        for mat, box, _ in meshes + plates
                    )
                )
    return inner, outer, coarse


def sky_check(root, plan):
    """Compare the planned fill to the true native exterior, including trim."""
    peaks = []
    for frame in window_plan.PILOT:
        rect = plan["rects"][frame - 1]
        x, y, r, b = rect
        t = window_film.TRIM
        require(x and y and r < SIZE[0] and b < SIZE[1], "Expected four synthetic cuts")
        with Image.open(root / f"frame_{frame:04d}.png") as image:
            film, _ = window_film.assemble(image.crop(rect), rect, SIZE, plan["bounds"][frame - 1])
            delta = ImageChops.difference(image, film)
            inside = delta.crop((t, t, SIZE[0] - t, SIZE[1] - t))
            peaks.append((window_film._peak(delta), window_film._peak(inside)))
    return peaks


def model(takes):
    """Local cost hypotheses from matched full controls. Exclude first exposure."""
    native, fixed, tight, interval = (
        takes[key]["writes"] for key in ("native", "fixed", "tight", "interval")
    )

    def pixels(row):
        return window_plan.area(row["rect"])

    def change(rows, i):
        return window_plan.dimensions(rows[i]["rect"]) != window_plan.dimensions(
            rows[i - 1]["rect"]
        )

    slope = median(
        (n["seconds"] - f["seconds"]) / (pixels(n) - pixels(f))
        for n, f in zip(native[1:], fixed[1:], strict=True)
    )
    contrast = {True: [], False: []}
    for i in range(1, 96):
        if change(interval, i):
            continue
        t, a = tight[i], interval[i]
        residual = t["seconds"] - a["seconds"] - slope * (pixels(t) - pixels(a))
        contrast[change(tight, i)].append(residual)
    resize = median(contrast[True]) - median(contrast[False])
    print("paired s/MP", round(slope * 1e6, 4), "resize s", round(resize, 4))
    return slope, resize


def report(shot):
    stage = DELIVERY / "interval3" / shot / "stage"
    _, source = window_run.inputs(stage)
    print(shot)
    takes = {}
    for number in (1, 2):
        for mode in ("native", "fixed", "moving", "interval", "tight"):
            data, plan = control(stage, source, shot, number, mode)
            print(number, mode, round(data["wall_s"], 3), round(plan["fraction"], 5))
            if number == 2:
                takes[mode] = data
                if mode == "moving":
                    recorded = plan["bounds"]
    slope, resize = model(takes)
    baseline = takes["interval"]
    inner, outer, coarse = estimate(shot, source)
    diffs = [
        abs(x - y) for a, b in zip(coarse, recorded, strict=True) for x, y in zip(a, b, strict=True)
    ]
    print("box reconstruction mismatches", sum(bool(v) for v in diffs), "max px", max(diffs))
    require(not any(diffs), "Revisit camera or geometry before estimating")
    for faces, stock, box in zip(inner, outer, coarse, strict=True):
        require(
            window_plan.union([faces, stock]) == stock and window_plan.union([box, stock]) == box,
            "Inconsistent plinth or hull",
        )
    job = {**baseline["job"], "runs": 2, "margin": 24, "context": 40}
    print("matched two-run boxes", round(prism_cycles.schedule(job, coarse)["fraction"], 5))
    for name, bounds in [("flat faces", inner), ("stock", outer)]:
        print(name, [bounds[f - 1] for f in window_plan.PILOT])
        print("margin, runs, fraction, gross seconds saved vs interval (model only)")
        for margin, runs in [(32, 2), (24, 1), (24, 2), (24, 3), (24, 4), (16, 2)]:
            plan = prism_cycles.schedule({**job, "margin": margin, "runs": runs}, bounds)
            pixels = (baseline["fraction"] - plan["fraction"]) * math.prod(SIZE) * 96
            saving = pixels * slope + (baseline["size_runs"] - plan["size_runs"]) * resize
            print(margin, runs, round(plan["fraction"], 5), round(saving, 2))
        plan = prism_cycles.schedule(job, bounds)
        rects = plan["rects"]
        gaps = [
            gap
            for (x, y, r, b), (l, t, u, v) in zip(bounds, rects, strict=True)
            for gap in (x - l, y - t, u - r, v - b)
        ]
        print("context min/median/sides>=32", min(gaps), median(gaps), sum(g >= 32 for g in gaps))
        print(
            "sizes",
            list(dict.fromkeys(map(window_plan.dimensions, rects))),
            "holds",
            plan["rect_runs"],
        )
        print(
            "native exterior peak (all, interior)",
            sky_check(DELIVERY / "window1" / f"{shot}-native", plan),
        )


if __name__ == "__main__":
    for shot in ("original", "edit"):
        report(shot)
