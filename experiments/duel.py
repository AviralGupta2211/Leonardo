"""Freeze two native selectors and a blur / motion control, then score held-back RGB."""

import argparse
import ctypes
import hashlib
import math
import platform
import shutil
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

from PIL import ImageFilter
from PIL import __version__ as pillow

from . import mend, rescue_metric, take_metrics
from . import mend_record as mr
from .alloy_cycles import digest, write
from .lathe_record import read
from .lathe_schema import require
from .stream_relay import FRAMES, SIZE

SOURCES = {name: Path(__file__).with_name(f"duel_{name}.cpp") for name in ("a", "b")}
LOCK = Path(__file__).resolve().parents[1] / "evidence/76-duel/lock.json"
COUNT = math.prod(mend.grid(SIZE))
NBYTES = 3 * math.prod(SIZE)
FLAGS = ["-std=c++17", "-O3", "-shared", "-fPIC"]
ARMS = ("a", "b", "simple")
BUDGETS = (COUNT // 4, COUNT // 2)


def pins():
    return {name: digest(file) for name, file in SOURCES.items()}


@contextmanager
def compiled():
    """Build only the two fixed experiment sources in a fresh temporary directory."""
    sources = pins()
    require(read(LOCK)["sources"] == sources, "Selectors changed after freeze")
    compiler = shutil.which("clang++") or shutil.which("c++")
    require(compiler, "Need a C++17 compiler")
    with TemporaryDirectory() as tmp:
        handles, clocks = {}, {}
        for name, file in SOURCES.items():
            binary = Path(tmp) / f"{name}.so"
            start = perf_counter()
            subprocess.run([compiler, *FLAGS, str(file), "-o", str(binary)], check=True, timeout=60)
            fn = ctypes.CDLL(str(binary)).estimate
            fn.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_float)]
            fn.restype = None
            clocks[name] = {"build_load_s": perf_counter() - start, "library": digest(binary)}
            handles[name] = fn
        require(sources == pins(), "Changed selectors")
        yield (
            handles,
            clocks,
            subprocess.check_output([compiler, "--version"], text=True).splitlines()[0],
        )


def run(fn, current, previous):
    for plane in (current, previous):
        require(plane is None or (type(plane) is bytes and len(plane) == NBYTES), "Wrong plane")
    require(current is not None, "No current plane")
    out = (ctypes.c_float * COUNT)(*([math.nan] * COUNT))
    fn(current, previous, out)
    return list(out)


def simple(image, previous):
    """Score every block, including blocks that would not trigger Mend's alarm."""
    y = image.convert("L")
    spatial = rescue_metric.scores(y, y.filter(ImageFilter.BoxBlur(2)))
    if previous is None:
        return [1 - s for s in spatial]
    temporal = rescue_metric.scores(y, previous)
    return [1 - min(s, t) for s, t in zip(spatial, temporal, strict=True)]


def select(scores, count=COUNT):
    require(
        len(scores) == count and count % 4 == 0 and all(map(math.isfinite, scores)),
        "Invalid scores",
    )
    order = sorted(range(count), key=scores.__getitem__, reverse=True)
    level = bytearray(count)
    for i in order[: count // 2]:
        level[i] = 1
    for i in order[: count // 4]:
        level[i] = 2
    return bytes(level)


def hit_counts(level, failures):
    require(
        len(level) == len(failures)
        and len(level) > 0
        and len(level) % 4 == 0
        and max(level) <= 2
        and max(failures) <= 1
        and level.count(2) == level.count(1) == len(level) // 4,
        "Invalid mask",
    )
    chosen = [v for v, f in zip(level, failures, strict=True) if f]
    return [chosen.count(2), len(chosen) - chosen.count(0)]


def plan(root, src, handles):
    """No reference frames enter this pass. Alternate invocation order by frame."""
    frames = []
    previous = prior = None
    for f, image in mr.frames(root, src):
        require(image.size == SIZE and image.mode == "RGB", "Unexpected preview")
        current = image.tobytes()
        row = {}
        for name in ARMS if f % 2 else ARMS[::-1]:
            start, cpu = perf_counter(), process_time()
            scores = (
                simple(image, prior) if name == "simple" else run(handles[name], current, previous)
            )
            estimate = perf_counter() - start
            level = select(scores)
            wall, processor = perf_counter() - start, process_time() - cpu
            row[name] = (level, estimate, wall, processor)
        frames.append((f, row))
        previous, prior = current, image
    require([f for f, _ in frames] == list(FRAMES), "Missing preview")
    return frames


def totals(rows):
    bad = sum(row["failed"] for row in rows)
    result = {}
    for name in ARMS:
        data = [row[name] for row in rows]
        hits = [sum(r["hits"][j] for r in data) for j in range(2)]
        result[name] = {
            "hits": hits,
            "missed": [bad - v for v in hits],
            "recall": [v / bad if bad else None for v in hits],
            "frames_with_misses": [
                sum(r[name]["hits"][j] < r["failed"] for r in rows) for j in range(2)
            ],
            "wall_s": sum(r["wall_s"] for r in data),
            "process_cpu_s": sum(r["process_cpu_s"] for r in data),
            "median_score_ms": 1000 * median(r["estimate_s"] for r in data),
        }
    return {"frames": len(rows), "failed": bad, "arms": result}


def evaluate(root, src, ref, masks):
    rows = []
    for (f, row), (i, image), (j, target) in zip(
        masks, mr.frames(root, src), mr.frames(root, ref), strict=True
    ):
        require(f == i == j, "Scoring shifted in time")
        failed = mr.failed_blocks(target, image)
        require(len(failed) == COUNT, "Wrong score grid")
        item = {"frame": f, "failed": sum(failed)}
        for name, (mask, score, wall, cpu) in row.items():
            item[name] = {
                "hits": hit_counts(mask, failed),
                "mask_sha256": hashlib.sha256(mask).hexdigest(),
                "estimate_s": score,
                "wall_s": wall,
                "process_cpu_s": cpu,
            }
        rows.append(item)
    return {
        "preview": src["movie"],
        "reference": ref["movie"],
        "result": totals(rows),
        "rows": rows,
    }


def study(root):
    start = perf_counter()
    frozen = read(LOCK)
    require(
        frozen["sources"] == pins() and frozen["brief"] == digest(LOCK.with_name("brief.txt")),
        "Changed contract",
    )
    sources = {
        str(p.name): digest(p)
        for p in [
            Path(__file__),
            LOCK,
            *[Path(m.__file__) for m in (mr, mend, rescue_metric, take_metrics)],
        ]
    }
    pairs = {(c, t): (a, b) for c in mr.CANDIDATES for t, (a, _, b) in mr.bindings(c).items()}
    with compiled() as (handles, costs, compiler):
        masks = {key: plan(root, src, handles) for key, (src, _) in pairs.items()}
    planned = perf_counter() - start
    results = {}
    for (route, shot), (src, ref) in pairs.items():
        row = evaluate(root, src, ref, masks[route, shot])
        results[route + "-" + shot] = row
        print(
            route,
            shot,
            row["result"]["failed"],
            {k: v["recall"] for k, v in row["result"]["arms"].items()},
            flush=True,
        )
    require(read(LOCK) == frozen and frozen["sources"] == pins(), "Changed sources")
    return {
        "scope": "Ranking only on known development films. No repaired deliveries.",
        "sources": sources,
        "platform": platform.machine(),
        "python": sys.version.split()[0],
        "pillow": pillow,
        "lock": frozen,
        "build": costs,
        "compiler": compiler,
        "flags": FLAGS,
        "dispatch": mr.direct3_record.DISPATCH_SHA,
        "direct": mr.DIRECT_SHA,
        "floor": mend.FLOOR,
        "blocks": COUNT,
        "selected": list(BUDGETS),
        "compile_decode_plan_s": planned,
        "offline_s": perf_counter() - start,
        "cases": results,
        "pooled": totals([r for v in results.values() for r in v["rows"]]),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("delivery", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    require(not args.report.exists() and not args.report.is_symlink(), "New report required")
    write(args.report, study(args.delivery))
