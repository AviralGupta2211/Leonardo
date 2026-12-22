"""Independently replay the two Sustain deliveries against the pinned Direct movies."""

import argparse
import hashlib
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryFile
from time import perf_counter

from PIL import Image

from . import cards_movie, direct3_run, duet, forge_design, stream_relay, sustain_run
from . import direct3_record as direct
from .alloy_cycles import digest, write
from .alloy_record import positive
from .lathe_record import matches, read
from .lathe_schema import require

DIRECT = Path(__file__).resolve().parents[1] / "evidence/66-direct/study.json"
PIN = "dd29bb42d84d8bef92c994eeffefa6e62694a081ecd4d21c340744bdd6f4db26"


def controls():
    data, sha = forge_design.read_hashed(DIRECT)
    require(sha == PIN, "Changed Direct study")
    shots = data["shots"]
    require(set(shots) == set(sustain_run.SHOTS), "Incomplete Direct controls")
    for shot, row in shots.items():
        matches(row, {"shot": shot, "route": "direct3"})
        require(row["quality"]["passed"], "Invalid numerical control")
    return shots


def history(series, shot):
    paths = sustain_run.attempts(series, shot)
    require(paths, "No attempt recorded")
    clocks = []
    for i, path in enumerate(paths, 1):
        clock = read(path / "clock.json")
        positive(clock["wall_s"], clock["timeout_s"])
        receipt = path / "delivery.json"
        matches(
            clock,
            {
                "attempt": i,
                "shot": shot,
                "receipt": digest(receipt) if receipt.is_file() else None,
                "log_sha256": digest(path / "delivery.log"),
            },
        )
        require(
            type(clock["returncode"]) is int
            and type(clock["timed_out"]) is bool
            and (clock["timed_out"] or clock["wall_s"] <= clock["timeout_s"]),
            "Invalid exit or timeout",
        )
        success = clock["returncode"] == 0 and not clock["timed_out"] and clock["receipt"]
        matches(clock, {"status": "success" if success else "failed"})
        require(not success or i == len(paths), "Attempt after successful delivery")
        clocks.append(clock)
    return paths[-1], clocks


def diagnostics(path, movie):
    """The Blender progress clock is rounded and includes more than initialization."""
    lines = path.read_bytes().splitlines()
    pattern = re.compile(rb"^Fra:(\d+) .*?\| Time:([0-9.:]+) \| .*\| Sample 0/8\b")
    samples = [m.groups() for line in lines if (m := pattern.search(line))]
    rows = [r["seconds"] for r in movie["writes"]]
    output = {
        "log_sha256": digest(path),
        "initializing_messages": sum(line.endswith(b"| Initializing") for line in lines),
        "sample_zero_messages": len(samples),
        "first_write_s": rows[0],
        "remaining_mean_s": sum(rows[1:]) / (len(rows) - 1),
        "write_intervals_s": sum(rows),
        "worker_outside_intervals_s": movie["worker"]["wall_s"] - sum(rows),
    }
    if [int(frame) for frame, _ in samples] == list(direct.FRAMES):
        times = [
            sum(float(v) * 60**i for i, v in enumerate(reversed(t.split(b":")))) for _, t in samples
        ]
        output["to_sample_zero_s"] = times
        output["remaining_mean_to_sample_zero_s"] = sum(times[1:]) / (len(times) - 1)
    return output


def bounded(command, stdout):
    result = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        stdout=stdout,
        stderr=subprocess.PIPE,
        timeout=60,
        check=True,
    )
    require(not result.stderr, f"{command[0]} reported errors")


def verified(path, movie):
    """Use Cards' full PTS probe and an independent RGB24 decode with bounded waits."""
    probe, _ = duet._bind(cards_movie._probe, _run=bounded)(path, direct.SIZE, threads=0)
    matches(movie["sink"], {"probe": probe, "movie_bytes": path.stat().st_size})
    with TemporaryFile() as raw:
        duet._bind(cards_movie._decode, _run=bounded)(path, raw)
        raw.seek(0)
        frames = stream_relay.rgb_frames(raw, direct.SIZE, len(direct.FRAMES))
        for row, rgb in zip(movie["writes"], frames, strict=True):
            require(hashlib.sha256(rgb).hexdigest() == row["rgb_sha256"], "Changed decoded RGB")
            yield row, Image.frombytes("RGB", direct.SIZE, rgb)
    matches(movie["sink"], {"movie_sha256": digest(path)})


def inspect(root, shot, clock, frozen, audit):
    delivery, sha = forge_design.read_hashed(root / "delivery.json")
    matches(clock, {"receipt": sha})
    dest = root / "movie"
    matches(
        delivery,
        {
            **direct3_run.bindings(root, shot),
            "shot": shot,
            "route": "sustain",
            "request": frozen["request"],
            "parent": delivery["project"],
            "kernels": sustain_run.recipe(),
            "cycles_log": digest(dest / "cycles.log"),
        },
    )
    require("stage_receipt" not in delivery and not (root / "stage").exists(), "Derived stage")
    require(delivery["project"] != frozen["project"], "Reused Direct project")
    request, payload = direct.dispatch_run.plan(shot)
    matches(delivery, {"request": request})
    plan, build, observed = direct.check_build(root, shot, payload, delivery, False)
    require(observed == audit, "Different Forge audit or measured geometry")
    movie, sha = forge_design.read_hashed(dest / "result.json")
    path = dest / "movie.mp4"
    require(path.is_file() and not path.is_symlink(), "Invalid movie")
    matches(delivery, {"movie_receipt": sha, "movie": digest(path)})
    direct.check_take(root, shot, movie, plan, frozen["settings"])
    direct.check_clock(clock, delivery, build, movie)
    # Direct checked every worker field against the merged movie rows.
    # Require the new witnesses in the original Blender report as well.
    worker = read(dest / "worker.json")
    sustain_run.check_animation({**worker, "worker": movie["worker"]})
    matches(movie, {"settings": frozen["settings"]})
    volatile = {"project", "parent", "build_sha256", "audit_sha256"}
    matches(movie["job"], {k: v for k, v in frozen["job"].items() if k not in volatile})
    poses = [w["pose"] for w in movie["writes"]]
    matches(frozen, {"poses": poses})
    sink = movie["sink"]
    matches(sink, {"decoded_rgb_sha256": sink["rgb_sha256"], "movie_sha256": delivery["movie"]})
    return {
        **delivery,
        "clock": clock,
        "forge": build["timing"],
        "inventory": build["sha256"],
        "evidence": {k: movie[k + "_sha256"] for k in ("job", "worker", "plan")},
        "settings": movie["settings"],
        "job": movie["job"],
        "worker": movie["worker"],
        "invocations": movie["invocations"],
        "animation_s": movie["animation_s"],
        "movie_wall_s": movie["wall_s"],
        "driver_cpu_s": movie["driver_cpu_s"],
        "children_cpu_s": movie["children_cpu_s"],
        "archive": {k: v for k, v in sink.items() if not k.endswith("rgb_sha256")},
        "rgb_sha256": sink["rgb_sha256"],
        "poses": poses,
        "pose_sources": [r["pose_source"] for r in movie["writes"]],
    }, movie


def compare(base, series, shot, frozen):
    control = base / f"direct3-{shot}"
    original, reference, audit = direct.inspect(control, shot, frozen, frozen["settings"])
    matches(frozen, original)
    matches(reference, {"settings": frozen["settings"], "job": frozen["job"]})
    matches(frozen, {"poses": [r["pose"] for r in reference["writes"]]})
    original["diagnostics"] = diagnostics(control / "movie/cycles.log", reference)
    root, clocks = history(series, shot)
    charged = sum(c["wall_s"] for c in clocks)
    before = original["clock"]["wall_s"]
    result = {
        "control": original,
        "attempts": clocks,
        "charged_wall_s": charged,
        "baseline": {"route": "direct3", "wall_s": before},
        "status": clocks[-1]["status"],
    }
    if result["status"] == "failed":
        return result
    row, movie = inspect(root, shot, clocks[-1], frozen, audit)
    path, other = root / "movie/movie.mp4", control / "movie/movie.mp4"
    require(not path.samefile(other), "Shared archive")
    metrics = direct.score(verified(other, reference), verified(path, movie))
    result.update(row, **metrics, diagnostics=diagnostics(root / "movie/cycles.log", movie))
    elapsed = row["clock"]["wall_s"]
    result.update(
        speedup=before / elapsed, saved_s=before - elapsed, charged_speedup=before / charged
    )
    # The four serial phases leave interpreter startup, final receipt work
    # and exit in the residual. Encoding overlaps the worker inside one phase.
    phases = ("solve_s", "build_s", "render_archive_s", "readback_s")
    savings = {key: original[key] - row[key] for key in phases}
    savings["other_s"] = result["saved_s"] - sum(savings.values())
    result["phase_saved_s"] = savings
    key = "remaining_mean_to_sample_zero_s"
    old, new = original["diagnostics"], result["diagnostics"]
    if key in old and key in new:
        result["mean_to_sample_zero_saved_s"] = old[key] - new[key]
    if not metrics["quality"]["passed"]:
        result["status"] = "numerical_failure"
    elif charged < before:
        result["baseline"] = {"route": "sustain", "wall_s": charged}
    return result


def recheck(base, series, shot, row):
    control = base / f"direct3-{shot}"
    direct.recheck(control, row["control"])
    matches(row["control"]["diagnostics"], {"log_sha256": digest(control / "movie/cycles.log")})
    root, clocks = history(series, shot)
    matches(row, {"attempts": clocks})
    if row["status"] == "failed":
        return
    matches(row, {**direct3_run.bindings(root, shot), "kernels": sustain_run.recipe()})
    dest = root / "movie"
    matches(row, {"movie": digest(dest / "movie.mp4"), "cycles_log": digest(dest / "cycles.log")})
    matches(row["diagnostics"], {"log_sha256": row["cycles_log"]})
    for name, sha in row["inventory"].items():
        require(digest(root / name) == sha, "Changed Forge product")
    for name, sha in row["evidence"].items():
        require(digest(dest / f"{name}.json") == sha, "Changed worker evidence")


def study(base, series):
    start = perf_counter()
    frozen = controls()
    shots = {s: compare(base, series, s, frozen[s]) for s in sustain_run.SHOTS}
    seen = set()
    for shot, row in shots.items():
        recheck(base, series, shot, row)
        for run in [row["control"]] + ([] if row["status"] == "failed" else [row]):
            for key in ("project", "build_receipt", "movie_receipt"):
                require(run[key] not in seen, "Reused delivery artifact")
                seen.add(run[key])
    require(digest(DIRECT) == PIN, "Direct study changed during scoring")
    return {
        "scope": "Development only. Historical Direct controls. Independent visual review required.",
        "delivery_qualified": False,
        "direct_sha256": PIN,
        "scorer_sha256": digest(Path(__file__)),
        "direct_scorer_sha256": digest(Path(direct.__file__)),
        "shots": shots,
        "offline_s": perf_counter() - start,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("direct3", "series", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args(argv)
    if args.output.exists() or args.output.is_symlink():
        raise FileExistsError(args.output)
    result = study(args.direct3, args.series)
    write(args.output, result)
    for shot, row in result["shots"].items():
        print(shot, row["status"], "charged", row["charged_wall_s"], "baseline", row["baseline"])
    return int(any(row["status"] != "success" for row in result["shots"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
