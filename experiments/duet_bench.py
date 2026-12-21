"""Replay an existing stream_sink movie without rendering or encoding.

    PYTHONPATH=src python -m experiments.duet_bench TAKE/movie.mp4 TAKE/result.json \
        --repeats 4 --output fresh.json
    PYTHONPATH=src python -m experiments.duet_bench TAKE/movie.mp4 TAKE/result.json \
        --repeats 4 --reverse --output reversed.json

Use a separate fresh output per run. Omit --output for stdout. Repeats count
pairs, alternating AB and BA. --reverse starts with BA. Keep the thread settings
identical for a reversed replication. Only the candidate takes overrides.
For a separate thread-allocation trial try --probe 4 --decode 6 --filters 2 --raw 1.

Each invocation uses a fresh Python process group so even an unmodified baseline
blocked in read or wait can be stopped. The inner clock encloses only the full
verifier call, including child startup, validation, ordered frame hashes and
movie hash. The outer clock includes interpreter startup, imports, IPC and exit.
Inputs are prehashed, so expect a warm filesystem cache. All samples count.
These ratios measure verification only and cannot establish a delivery speedup.
"""

import argparse
import hashlib
import json
import os
import re
import resource
import signal
import stat
import subprocess
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path
from statistics import median
from time import perf_counter, process_time

from . import cards_metrics, cards_movie, duet, paper_series, stream_sink, take_metrics
from .lathe_schema import require, unique
from .take_metrics import _COUNT

_FIELDS = ("probe", "decoded_rgb_sha256", "movie_bytes", "movie_sha256")


def _sources():
    """Bind the two verifier implementations and their archive helpers to this run."""
    paths = [Path(__file__)] + [
        Path(module.__file__)
        for module in (duet, stream_sink, cards_movie, cards_metrics, paper_series, take_metrics)
    ]
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def _exact(a, b):
    # Python's ordinary comparison treats True, 1 and 1.0 as interchangeable.
    return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(
        b, sort_keys=True, allow_nan=False
    )


def _input(path):
    identity = cards_movie._identity(path)
    require(stat.S_ISREG(path.lstat().st_mode) and identity[2], "Expected nonempty regular input")
    return identity


def _control(movie, result):
    identities = {p: _input(p) for p in (movie, result)}
    payload = result.read_bytes()
    data = json.loads(payload, object_pairs_hook=unique)
    sink = data["sink"]
    expected = {k: sink[k] for k in _FIELDS}
    probe = expected["probe"]
    size = [probe["width"], probe["height"]]
    require(any(_exact(size, s) for s in ([640, 360], [1920, 1080])), "Invalid size")
    hashes = sink["rgb_sha256"]
    require(
        isinstance(hashes, list)
        and len(hashes) == _COUNT
        and hashes == expected["decoded_rgb_sha256"]
        and all(isinstance(h, str) and re.fullmatch("[0-9a-f]{64}", h) for h in hashes),
        "Invalid source or decoded hashes",
    )
    for record in (data, data.get("job", {})):
        if "size" in record:
            require(_exact(size, record["size"]), "Wrong result size")
        if "frames" in record:
            require(_exact(record["frames"], list(range(1, _COUNT + 1))), "Wrong timeline")
    if "writes" in data:
        require([w["rgb_sha256"] for w in data["writes"]] == hashes, "Wrong frame writes")
    require(
        _exact(expected["movie_bytes"], identities[movie][2])
        and expected["movie_sha256"] == cards_movie._sha(movie, identities[movie]),
        "Movie does not match receipt",
    )
    return identities, hashlib.sha256(payload).hexdigest(), size, hashes, expected


def _worker(request):
    require(request["sources"] == _sources(), "Verifier sources changed before sample")
    movie = Path(request["movie"])
    size = tuple(request["size"])
    hashes = request["hashes"]
    if request["arm"] == "baseline":
        verifier = stream_sink._verify
        kwargs = {}
    else:
        require(request["arm"] == "duet", "Unknown verifier")
        verifier = duet.verify
        kwargs = {"tuning": duet.Threads(**request["tuning"])}

    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = process_time()
    start = perf_counter()
    verified = verifier(movie, size, hashes, **kwargs)
    elapsed = perf_counter() - start
    host = process_time() - cpu
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    require(request["sources"] == _sources(), "Verifier sources changed during sample")
    return {
        "verified": verified,
        "verify_s": elapsed,
        "driver_cpu_s": host,
        "children_cpu_s": after.ru_utime - before.ru_utime + after.ru_stime - before.ru_stime,
        "driver_peak_rss_native": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "largest_child_peak_rss_native": after.ru_maxrss,
    }


def _isolated(request):
    with (
        tempfile.TemporaryFile() as source,
        tempfile.TemporaryFile() as output,
        tempfile.TemporaryFile() as errors,
    ):
        source.write(json.dumps(request, allow_nan=False).encode())
        source.seek(0)
        start = perf_counter()
        child = subprocess.Popen(
            [sys.executable, "-m", "experiments.duet_bench", "--worker"],
            stdin=source,
            stdout=output,
            stderr=errors,
            start_new_session=True,
        )
        try:
            status = child.wait(timeout=75)
            if status:
                errors.seek(0)
                raise ValueError(errors.read(4096).decode(errors="replace") or f"Exit {status}")
        except BaseException:
            # Kill the group, including the baseline's directly launched tools.
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait(timeout=5)
            raise
        outer = perf_counter() - start
        output.seek(0)
        return {**json.load(output, object_pairs_hook=unique), "worker_wall_s": outer}


def _swap():
    if sys.platform == "darwin":
        return subprocess.check_output(
            ["sysctl", "-n", "vm.swapusage"], text=True, timeout=5
        ).strip()
    return None


def benchmark(movie, result, *, repeats=4, reverse=False, tuning=duet.DEFAULT):
    """Abort on the first failed or inconsistent sample. No partial ratio."""
    require(type(repeats) is int and repeats > 0, "Expected positive repeats")
    movie, result = movie.absolute(), result.absolute()
    begin = perf_counter()
    sources = _sources()
    identities, result_sha, size, hashes, expected = _control(movie, result)

    def stable():
        for path, identity in identities.items():
            require(cards_movie._identity(path) == identity, f"Changed input {path.name}")

    arms = ("baseline", "duet")
    samples = []
    ratios = []
    swap = _swap()
    for pair in range(repeats):
        order = arms[::-1] if (pair % 2) ^ reverse else arms
        times = {}
        for arm in order:
            stable()
            row = _isolated(
                {
                    "arm": arm,
                    "sources": sources,
                    "movie": str(movie),
                    "size": size,
                    "hashes": hashes,
                    "tuning": asdict(tuning) if arm == "duet" else {},
                }
            )
            stable()
            require(_exact(row.pop("verified"), expected), f"{arm} disagrees with receipt")
            times[arm] = row["verify_s"]
            require(0 < times[arm] <= row["worker_wall_s"], "Invalid clock")
            samples.append({"pair": pair + 1, "arm": arm, **row})
        ratios.append(times["baseline"] / times["duet"])

    require(cards_movie._sha(movie, identities[movie]) == expected["movie_sha256"], "Changed movie")
    require(cards_movie._sha(result, identities[result]) == result_sha, "Changed receipt")
    stable()
    return {
        "scope": "Full verifier only, warm inputs, no render or encode, no discarded samples",
        "clock": "verify_s inside worker, worker_wall_s includes launch through exit",
        "rss": "Lifetime high water per process, bytes on macOS and KiB on Linux, not summed",
        "platform": sys.platform,
        "python": sys.version,
        "verifiers": {"baseline": "stream_sink._verify", "duet": "duet.verify"},
        "source_sha256": sources,
        "swap_before": swap,
        "swap_after": _swap(),
        "movie": str(movie),
        "result": str(result),
        "result_sha256": result_sha,
        "matched": expected,
        "duet_threads": asdict(tuning),
        "reverse": reverse,
        "samples": samples,
        "median_verify_s": {
            arm: median(row["verify_s"] for row in samples if row["arm"] == arm) for arm in arms
        },
        "paired_baseline_over_duet": ratios,
        "median_paired_baseline_over_duet": median(ratios),
        "study_wall_s": perf_counter() - begin,
    }


def _publish(output, payload):
    """Stage beside the target and publish without replacing any competing output."""
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".duet-") as work:
        staged = Path(work) / "report.json"
        staged.write_text(payload, encoding="utf-8")
        os.link(staged, output)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("movie", type=Path)
    parser.add_argument("result", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--repeats", type=int, default=4)
    parser.add_argument("--reverse", action="store_true")
    for key, value in vars(duet.DEFAULT).items():
        parser.add_argument("--" + key, type=int, default=value, help=f"threads, default {value}")
    args = parser.parse_args(argv)
    if args.output and os.path.lexists(args.output):
        raise FileExistsError(args.output)
    report = benchmark(
        args.movie,
        args.result,
        repeats=args.repeats,
        reverse=args.reverse,
        tuning=duet.Threads(args.probe, args.decode, args.filters, args.raw),
    )
    payload = json.dumps(report, indent=2, allow_nan=False) + "\n"
    if args.output:
        _publish(args.output, payload)
    else:
        print(payload, end="")


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        print(json.dumps(_worker(json.load(sys.stdin)), allow_nan=False))
    else:
        main()
