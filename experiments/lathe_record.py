"""Run or verify the open Lathe study on a fresh folder of audited Blender projects."""

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from time import perf_counter
from types import SimpleNamespace
from typing import NamedTuple

from . import cards_movie, halo_score
from .halo_run import digest, write
from .lathe_design import design
from .lathe_diagnostics import diagnose
from .lathe_panels import plates
from .lathe_run import check, sources
from .lathe_schema import require, unique
from .lumen_run import frames

SUBJECTS = {
    "Satsuma": ("tea", False),
    "Nightshift": ("vinyl", False),
    "Trio": ("tea", True),
    "Single": ("vinyl", True),
}
PROBES = "1,48,96"


class Arm(NamedTuple):
    height: int
    samples: int
    mode: int = -1
    seed: int = 37
    threshold: float = 0
    selected: str = PROBES
    tree: bool = True


COMMON = {
    "ref": Arm(360, 64, threshold=0.02),
    "disk": Arm(360, 64, 2),
    "path": Arm(360, 64, 3),
}
EXTRA = {
    "direct": Arm(360, 64, 0),
    "linear": Arm(360, 64, 2, tree=False),
    "second": Arm(360, 64, seed=193, threshold=0.02),
    "lo": Arm(360, 16, threshold=0.04),
    "hd": Arm(1080, 64, threshold=0.02),
    "hdRep": Arm(1080, 64, seed=193, threshold=0.02),
    "hdFast": Arm(1080, 16, threshold=0.04),
    "rich": Arm(1080, 192, threshold=0.008, selected="48"),
    "richRep": Arm(1080, 192, seed=193, threshold=0.008, selected="48"),
    "ends": Arm(1080, 192, threshold=0.008, selected="1,96"),
    "endsRep": Arm(1080, 192, seed=193, threshold=0.008, selected="1,96"),
    "lowDisk": Arm(1080, 16, 2),
    "lowPath": Arm(1080, 16, 3),
    "fullPath": Arm(1080, 64, 3),
    "animation": Arm(1080, 16, 2, selected="full"),
}
PAIRS = [("ref", "disk"), ("ref", "path")]
MORE = [
    ("ref", "direct"),
    ("disk", "linear"),
    ("ref", "second"),
    ("ref", "lo"),
    ("hd", "hdRep"),
    ("hd", "hdFast"),
    ("rich", "richRep"),
    ("ends", "endsRep"),
    ("hd", "lowDisk"),
    ("hd", "lowPath"),
    ("hd", "fullPath"),
]


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def matches(r, check):
    for key, value in check.items():
        require(
            json.dumps(r[key], sort_keys=True) == json.dumps(value, sort_keys=True),
            f"Mismatched {key}",
        )


def settings(s, scene):
    return {
        "scene_sha256": digest(scene),
        "size": [s.height * 16 // 9, s.height],
        "frames": frames(s.selected),
        "samples": s.samples,
        "seed": s.seed,
    }


def run(root, name, label, s, blender):
    common = [root / (name + ".json"), root / (label + name)]
    opts = [
        "--height",
        str(s.height),
        "--frames",
        s.selected,
        "--samples",
        str(s.samples),
        "--seed",
        str(s.seed),
    ]
    if s.mode < 0:
        cmd = [
            "experiments.lathe_control",
            *common,
            blender,
            root / (name + ".blend"),
            root / (name + "-audit.json"),
            *opts,
            "--adaptive",
            str(s.threshold),
            "--denoise",
        ]
    else:
        cmd = [
            "experiments.lathe_run",
            *common,
            root / "analytic",
            root / "agx.png",
            *opts,
            "--mode",
            str(s.mode),
        ]
        if s.tree:
            cmd.append("--bvh")
    subprocess.run([sys.executable, "-m", *cmd], check=True)


def durations(rows, wall):
    require(
        type(wall) in (float, int)
        and math.isfinite(wall)
        and wall > 0
        and rows
        and all(type(v) in (float, int) and math.isfinite(v) and v >= 0 for v in rows)
        and sum(rows) <= wall,
        "Invalid per-frame durations",
    )
    return rows


def verify(root, name, label, s, code):
    folder = root / (label + name)
    r = read(folder / "result.json")
    matches(r, settings(s, root / (name + ".json")))
    require(
        math.isfinite(r["wall_s"]) and 0 < r["worker"]["wall_s"] <= r["wall_s"], "Invalid timing"
    )
    if s.mode < 0:
        matches(
            r,
            {
                "project": digest(root / (name + ".blend")),
                "audit_sha256": digest(root / (name + "-audit.json")),
                "backend": "cycles",
                "adaptive": s.threshold,
                "denoise": True,
                "bounces": {"max_bounces": 12, "diffuse_bounces": 4, "glossy_bounces": 4},
            },
        )
        require(len(r["devices"]) == 1 and r["blender"], "Missing control device")
        times = [v["seconds"] for v in r["writes"]]
    else:
        matches(r, {"code": code, "mode": s.mode, "bvh": s.tree, "backend": "lathe"})
        rows = [v["worker"] for v in r["writes"]]
        check(rows, r["frames"])
        require(sum(v["gpu_s"] for v in rows) == r["gpu_s"], "Invalid cumulative GPU time")
        r["devices"] = [rows[0]["device"]]
        times = [v["wall_s"] for v in rows]
    r["frame_s"] = durations(times, r["worker"]["wall_s"])
    require([v["frame"] for v in r["writes"]] == r["frames"], "Unexpected output order")
    require(
        {p.name for p in folder.glob("*.png")} == {f"frame_{n:04d}.png" for n in r["frames"]},
        "Unexpected timeline",
    )
    for row in r["writes"]:
        require(row["sha256"] == digest(folder / f"frame_{row['frame']:04d}.png"), "Changed PNG")
    r["sha256"] = [w["sha256"] for w in r.pop("writes")]
    r["receipt_sha256"] = digest(folder / "result.json")
    return r


def archive(folder, dest, hashes):
    movie = read(dest / "receipt.json")
    path = dest / "movie.mp4"
    key = digest(path)
    size = (1920, 1080)
    probe, _ = cards_movie._probe(path, size)
    names = [f"frame_{i:04d}.png" for i in frames("full")]
    identities = {name: cards_movie._identity(folder / name) for name in names}
    with TemporaryFile() as raw, TemporaryFile() as decoded:
        png, rgb, _, _ = cards_movie._load(folder, size, raw, identities)
        require(png == hashes, "Source frame mismatch")
        cards_movie._decode(path, decoded)
        observed = cards_movie._verify(raw, decoded, size, rgb)
    matches(
        movie,
        {
            "width": 1920,
            "height": 1080,
            "fps": 24,
            "frames": frames("full"),
            "png_sha256": png,
            "rgb24_sha256": rgb,
            "decoded_rgb24_sha256": observed,
            "probe": probe,
            "movie_sha256": key,
            "movie_bytes": path.stat().st_size,
        },
    )
    require(digest(path) == key, "Archive changed")
    return movie


def delivery(root, name, r, execute):
    folder = root / ("animation" + name)
    dest = root / (name + "-Disk-lossless")
    if execute:
        cards_movie.encode(folder, dest, height=1080)
    movie = archive(folder, dest, r["sha256"])
    start = perf_counter()
    checks = diagnose(folder, root / (name + ".json"))
    require(checks["passed"] is True, "Sequence failed diagnostics")
    checks["seconds"] = perf_counter() - start
    checks["rows"] = [v for v in checks["rows"] if v["issues"]]
    return {"movie": movie, "diagnostics": checks}


def collect(root, blender=None):
    code = sources(SimpleNamespace(binary=root / "analytic", lut=root / "agx.png"))
    audits, runs, scores, movies = {}, {}, {}, {}
    for name, (key, edit) in SUBJECTS.items():
        scene = root / (name + ".json")
        require(design(key, edit) == scene.read_bytes(), "Different source")
        audit = audits[name] = read(root / (name + "-audit.json"))
        matches(
            audit,
            {
                "source_sha256": digest(scene),
                "blend_sha256": digest(root / (name + ".blend")),
                "passed": True,
                "frames_checked": 96,
                "resolution": [1920, 1080],
                "fps": 24,
            },
        )
        for label, s in (COMMON if edit else {**COMMON, **EXTRA}).items():
            if blender:
                run(root, name, label, s, blender)
            runs[label + name] = verify(root, name, label, s, code)
        if not edit:
            movies[name] = delivery(root, name, runs["animation" + name], bool(blender))
        for a, b in PAIRS + ([] if edit else MORE):
            left, right = a + name, b + name
            scores[left + "-" + right] = halo_score.compare(root / left, root / right)
    devices = {r["devices"][0].split(" (GPU - ")[0] for r in runs.values()}
    require(
        len(devices) == 1
        and len({r["blender"] for r in runs.values() if r["backend"] == "cycles"}) == 1,
        "Device or Blender version mismatch",
    )
    with TemporaryDirectory() as temp:
        panels = plates(root, Path(temp) / "blind", 577, "ref", "disk")
    return {
        "qualified": False,
        "audits": audits,
        "runs": runs,
        "comparisons": scores,
        "movies": movies,
        "plates": panels,
        "frames": sum(len(v["frames"]) for v in runs.values()),
        "render_s": sum(v["wall_s"] for v in runs.values()),
        "compare_s": sum(v["wall_s"] for v in scores.values()),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--render", metavar="BLENDER")
    args = p.parse_args()
    write(args.output, collect(args.root, args.render))
