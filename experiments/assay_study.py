"""Benchmark the same full movie attestation with two metric implementations.

Inputs are the six existing movie folders selected by the Direct and Dispatch
ledgers (two references, two Direct and two Rapid candidates, references shared).
Each timing opens both files again. Movie generation and reference acquisition
are outside the benchmark. No renderer can use reference RGB through this API.
"""

import argparse
import hashlib
import json
import os
import platform
import resource
import select
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, nullcontext
from pathlib import Path
from time import perf_counter, process_time

import PIL
from PIL import Image

from . import assay, cards_movie, duet
from . import take_metrics as tm
from .alloy_cycles import digest, write
from .lathe_record import matches, read
from .lathe_schema import require

SIZE = (1920, 1080)
HOME = Path(__file__).resolve().parents[1]
STUDIES = ("evidence/66-direct/study.json", "evidence/50-dispatch/study.json")
PINS = (
    "dd29bb42d84d8bef92c994eeffefa6e62694a081ecd4d21c340744bdd6f4db26",
    "3d23a3044963af4c855782987e054f8a75e127a99e0d05778ad232ab2e988b2a",
)
TUNING = duet.Threads(probe=3, decode=3, filters=1)


def recipe():
    parts = [
        f"experiments/{name}.py"
        for name in (
            "assay",
            "assay_study",
            "alloy_cycles",
            "duet",
            "cards_movie",
            "cards_metrics",
            "take_metrics",
            "lathe_record",
            "lathe_schema",
        )
    ]
    return {key: digest(HOME / key) for key in (*parts, "experiments/assay.cpp", *STUDIES)}


def binding(folder, pin):
    path = folder / "result.json"
    require(path.is_file(), "Regular receipt required")
    require(not path.is_symlink() and digest(path) == pin["movie_receipt"], "Result receipt")
    result = read(path)
    require(digest(path) == pin["movie_receipt"], "Changed result receipt")
    job = result.get("job", result)
    matches(job, {k: pin[k] for k in ("shot", "project")})
    rgb = pin["rgb_sha256"]
    require(len(rgb) == len(set(rgb)) == tm._COUNT, "Expected unique complete take")
    matches(
        result["sink"], {"movie_sha256": pin["movie"], "rgb_sha256": rgb, "decoded_rgb_sha256": rgb}
    )
    return result["sink"]


def _read(pipe, view, poll, deadline):
    offset = 0
    while offset < len(view):
        duet._remaining(deadline)
        n = pipe.readinto(view[offset:])
        if n is None:
            poll.poll(50)
        elif not n:
            break
        else:
            offset += n
    return offset


def _open(stack, folder, pin, deadline):
    """Start independent probes and decoders. Defer acceptance until all checks finish."""
    sink = binding(folder, pin)
    path = (folder / "movie.mp4").absolute()
    require(not path.is_symlink() and path.is_file(), "Movie file")
    identity = cards_movie._identity(path)
    require(path.stat().st_size == sink["movie_bytes"], "Movie length")
    require(cards_movie._sha(path, identity) == pin["movie"], "Movie digest")
    report = stack.enter_context(tempfile.TemporaryFile())  # noqa: SIM115  # ExitStack owns the file.
    probe = stack.enter_context(duet._tool(duet._probe_command(path, TUNING), report))
    decoder = stack.enter_context(duet._tool(duet._decode_command(path, TUNING), subprocess.PIPE))
    pipe = decoder[0].stdout
    os.set_blocking(pipe.fileno(), False)
    poll = select.poll()
    poll.register(pipe, select.POLLIN)
    view = memoryview(bytearray(SIZE[0] * SIZE[1] * 3))

    def frame(index):
        require(_read(pipe, view, poll, deadline) == len(view), "Truncated RGB")
        require(hashlib.sha256(view).hexdigest() == pin["rgb_sha256"][index], "Frame hash")
        return bytes(view)

    def finish():
        require(_read(pipe, view[:1], poll, deadline) == 0, "Trailing RGB")
        duet._finish("ffmpeg", *decoder, deadline)
        duet._finish("ffprobe", *probe, deadline)
        report.seek(0)
        matches(sink, {"probe": cards_movie._validate_probe(json.load(report), SIZE)})
        require(cards_movie._identity(path) == identity, "Movie changed")
        require(binding(folder, pin) == sink, "Receipt changed")

    return frame, finish


def _cpu():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return process_time() + r.ru_utime + r.ru_stime


def compare(left, right, fn, workers=4):
    """left and right are (folder, trusted pin) pairs for a previously rendered shot."""
    start, cpu = perf_counter(), _cpu()
    deadline = start + 180
    require(
        left[1]["shot"] == right[1]["shot"] and left[1]["project"] != right[1]["project"],
        "Expected independent builds of the same layout",
    )
    measured = 0.0
    previous = None
    rows = []
    with ExitStack() as stack:
        sources = [_open(stack, *item, deadline) for item in (left, right)]
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=2))
        measure = stack.enter_context(assay.sequence(fn, SIZE, workers) if fn else nullcontext())
        for i in range(tm._COUNT):
            futures = [pool.submit(reader, i) for reader, _ in sources]
            a, b = [f.result(timeout=duet._remaining(deadline)) for f in futures]
            tick = perf_counter()
            if fn:
                row = measure(i + 1, a, b)
            else:
                ref, cand = (Image.frombytes("RGB", SIZE, x) for x in (a, b))
                row, previous = tm._measure(i + 1, ref, cand, previous)
            measured += perf_counter() - tick
            rows.append(row)
        for _, finish in sources:
            finish()
    summary = tm._summary(rows, SIZE)
    clock = {
        "method": "native" if fn else "pillow",
        "wall_s": perf_counter() - start,
        "cpu_s": _cpu() - cpu,
        "metric_s": measured,
    }
    return summary, clock


def cases(root):
    documents = []
    for p, pin in zip(STUDIES, PINS, strict=True):
        raw = (HOME / p).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == pin, "Control study changed")
        documents.append(json.loads(raw))
    direct, dispatch = documents
    for which, shot in (
        ("direct3", "original"),
        ("rapid", "edit"),
        ("rapid", "original"),
        ("direct3", "edit"),
    ):
        base = direct["shots"][shot]
        source = base["control"]
        left = root / "fresh" / f"cycles8-{shot}" / "movie"
        if which == "direct3":
            alt = base
            right = root / "direct3" / f"direct3-{shot}" / "movie"
        else:
            (alt,) = [r for r in dispatch["results"] if r["route"] == which and r["shot"] == shot]
            right = root / "fresh" / f"rapid-{shot}" / "movie"
        yield (left, source), (right, alt)


def study(root):
    bindings = recipe()
    result = {
        "scope": "Comparison only, both takes already exist",
        "sources": bindings,
        "machine": platform.machine(),
        "python": platform.python_version(),
        "pillow": PIL.__version__,
        "ffmpeg": subprocess.check_output(
            ["ffmpeg", "-version"], text=True, timeout=15
        ).splitlines()[0],
        "workers": 4,
        "cases": [],
    }
    pairs = list(cases(root))
    cold_start = perf_counter()
    with assay.compile_kernel() as (fn, meta):
        cold_score, cold_clock = compare(*pairs[0], fn)
        result["first_use"] = {
            "compile_to_comparison_s": perf_counter() - cold_start,
            "comparison": cold_clock,
            "movies": [p[1]["movie"] for p in pairs[0]],
        }
        result["build"] = meta
        for i, (left, right) in enumerate(pairs):
            clocks = []
            check = None
            # Reverse the order within each pair of layouts and across repetitions.
            sequence = (fn, None, None, fn) if i % 2 else (None, fn, fn, None)
            for impl in sequence:
                score, clock = compare(left, right, impl)
                print(right[1]["route"], right[1]["shot"], clock, score["passed"], flush=True)
                if check is None:
                    check = score
                else:
                    require(score == check, "Nonidentical complete quality records")
                clocks.append(clock)
            require(
                check["passed"] == (right[1]["route"] == "direct3"), "Unexpected control verdict"
            )
            if i == 0:
                require(cold_score == check, "Nonidentical fresh-build comparison")
            rows = check.pop("frame_metrics")
            packed = json.dumps(
                rows, sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode()
            result["cases"].append(
                {
                    "shot": right[1]["shot"],
                    "route": right[1]["route"],
                    "movies": [a[1]["movie"] for a in (left, right)],
                    "metrics_sha256": hashlib.sha256(packed).hexdigest(),
                    "quality": check,
                    "clocks": clocks,
                }
            )
    require(bindings == recipe(), "Source change")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    require(not os.path.lexists(args.report), "Fresh report required")
    write(args.report, study(args.root))
