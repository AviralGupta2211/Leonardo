"""One timed Forge hero delivery. Use the same series directory for both shots and retries."""

import argparse
import math
import os
import resource
import signal
import subprocess
import sys
from contextlib import suppress
from pathlib import Path
from time import perf_counter

from . import direct3_run, dispatch_run, duet, sustain_cycles
from .alloy_cycles import digest, write
from .lathe_record import durations, matches, read
from .lathe_schema import require

SHOTS = ("original", "edit")


def recipe():
    return {
        **direct3_run.recipe(),
        "sustain_run": digest(Path(__file__)),
        "sustain_cycles": digest(Path(sustain_cycles.__file__)),
    }


def check_animation(movie):
    matches(movie, {"invocations": 1})
    durations([movie["plan_s"], movie["animation_s"]], movie["worker"]["wall_s"])
    durations([r["seconds"] for r in movie["writes"]], movie["animation_s"])
    require(
        all(r["pose_source"] in ("render_graph", "render_write") for r in movie["writes"]),
        "Missing animation pose witness",
    )


def deliver(shot, blender, root):
    # Duet's call-local bindings leave the original Direct functions untouched.
    # Keep Direct's entire builder, TGA producer, sink and readback path.
    root = root.resolve(strict=True)
    render = duet._bind(direct3_run.render, direct3_cycles=sustain_cycles)

    def publish(path, receipt):
        require(path == root / "delivery.json" and receipt["route"] == "direct3", "Wrong path")
        check_animation(read(root / "movie/result.json"))
        write(
            path,
            {**receipt, "route": "sustain", "cycles_log": digest(root / "movie/cycles.log")},
        )

    run = duet._bind(direct3_run.deliver, render=render, recipe=recipe, write=publish)
    run(shot, blender, root)


def attempts(series, shot):
    require(shot in SHOTS, "Unexpected shot")
    folder = series / shot
    paths = sorted(folder.iterdir()) if folder.exists() else []
    for number, path in enumerate(paths, 1):
        require(
            path.name == f"{number:04d}" and path.is_dir() and not path.is_symlink(),
            "Missing or invalid attempt",
        )
    return paths


def measure(command, log, timeout):
    """Direct-style wait4 clock with a deadline on the complete process group."""
    require(math.isfinite(timeout) and timeout > 0, "Invalid deadline")

    def expired(*_):
        raise TimeoutError("Delivery timed out")

    def kill_group():
        with suppress(ProcessLookupError):
            os.killpg(child.pid, signal.SIGKILL)

    previous = signal.signal(signal.SIGALRM, expired)
    timed_out = False
    start = perf_counter()
    try:
        with subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True
        ) as child:
            try:
                signal.setitimer(signal.ITIMER_REAL, max(1e-6, timeout - (perf_counter() - start)))
                _, status, usage = os.wait4(child.pid, 0)
            except BaseException as exc:
                kill_group()
                if not isinstance(exc, (TimeoutError, KeyboardInterrupt)):
                    raise
                timed_out = isinstance(exc, TimeoutError)
                _, status, usage = os.wait4(child.pid, 0)
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
            if child.returncode:
                kill_group()
    finally:
        signal.signal(signal.SIGALRM, previous)
    wall = perf_counter() - start
    return {
        "wall_s": wall,
        "cpu_s": usage.ru_utime + usage.ru_stime,
        "peak_rss_bytes": usage.ru_maxrss * (1024 if sys.platform == "linux" else 1),
        "returncode": child.returncode,
        "timeout_s": timeout,
        "timed_out": timed_out or wall > timeout,
    }


def timed(shot, blender, series, timeout):
    require(math.isfinite(timeout) and timeout > 0, "Invalid deadline")
    prior = attempts(series, shot)
    for path in prior:
        require(read(path / "clock.json")["status"] == "failed", "Already delivered")
    root = series / shot / f"{len(prior) + 1:04d}"
    root.mkdir(parents=True)
    root = root.resolve(strict=True)
    command = [sys.executable, "-m", "experiments.sustain_run", shot, blender, root, "--inner"]
    before = dispatch_run.swap()
    with (root / "delivery.log").open("xb") as log:
        clock = measure(command, log, timeout)
    receipt = root / "delivery.json"
    passed = clock["returncode"] == 0 and not clock["timed_out"] and receipt.is_file()
    clock.update(
        shot=shot,
        attempt=len(prior) + 1,
        status="success" if passed else "failed",
        swap_before=before,
        swap_after=dispatch_run.swap(),
        driver_peak_rss_native=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        receipt=digest(receipt) if receipt.is_file() else None,
        log_sha256=digest(root / "delivery.log"),
    )
    write(root / "clock.json", clock)
    print(shot, clock, flush=True)
    return int(not passed)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shot", choices=SHOTS)
    parser.add_argument("blender", type=Path)
    parser.add_argument("series", type=Path)
    parser.add_argument("--timeout", type=float, default=600.0)
    parser.add_argument("--inner", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.inner:
        deliver(args.shot, args.blender, args.series.resolve(strict=True))
        return 0
    return timed(args.shot, args.blender, args.series, args.timeout)


if __name__ == "__main__":
    raise SystemExit(main())
