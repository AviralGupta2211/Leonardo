"""Time one Aster glint from immutable inputs through a verified lossless movie."""

import argparse
import hashlib
import os
import resource
import subprocess
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

from . import (
    cards_movie,
    iris_run,
    paper_series,
    retake_stage,
    stream_sink,
    window_film,
    window_plan,
    window_record,
    window_run,
)
from .alloy_cycles import digest, write
from .alloy_record import positive
from .lathe_record import durations, matches, read
from .lathe_schema import require
from .retake_stage import CUE, FRAMES
from .stream_relay import SIZE, rgb_frames

MODES = ("full", "native", "fixed", "interval")
FILES = (
    "source.json",
    "edit.json",
    "glint.blend",
    "job.json",
    "reopen.json",
    "plan.json",
    "worker.json",
)


def inputs(root, mode):
    stage = root / "stage"
    original = iris_run.check(stage, "original")
    project, source = window_run.inputs(stage)
    binding = {"source": source, "mode": mode, "cue_watts": [list(pair) for pair in CUE.items()]}
    prior = None
    if mode != "full":
        folder = root / f"film-{mode}"
        prior, receipt = window_record.audit(stage, folder, "original", mode, True)
        binding.update(
            prior_receipt=receipt["receipt_sha256"], prior_movie=prior["sink"]["movie_sha256"]
        )
    binding["blender"] = original["blender"]
    return project, binding, prior


def render_job(binding, edited):
    mode = binding["mode"]
    args = window_run.parser().parse_args(
        [
            "stage",
            "dest",
            "native" if mode == "full" else mode,
            "--frames",
            "full",
            "--transport",
            "tga",
        ]
    )
    job = window_run.make_job(binding["source"], args)
    job["project"] = edited
    if mode != "full":
        job["frames"] = list(CUE)
    return job


def decoded(folder, sink):
    """Bounded decode, including the four old frames that must be discarded."""
    path = folder / "movie.mp4"
    probe, _ = cards_movie._probe(path, SIZE, threads=0)
    matches(sink, {"probe": probe, "movie_bytes": path.stat().st_size})
    with ThreadPoolExecutor(max_workers=1) as pool:
        rd, wr = os.pipe()
        with os.fdopen(rd, "rb") as reader:

            def decode():
                with os.fdopen(wr, "wb") as writer:
                    return cards_movie._decode(path, writer)

            task = pool.submit(decode)
            pixels = rgb_frames(reader, SIZE, len(FRAMES))
            for frame, rgb, sha in zip(FRAMES, pixels, sink["rgb_sha256"], strict=True):
                require(hashlib.sha256(rgb).hexdigest() == sha, f"Decoded RGB mismatch at {frame}")
                yield rgb
            task.result()
    require(digest(path) == sink["movie_sha256"], "Changed movie")


def splice(previous, fresh, hashes):
    """Only matching indices can pass through. Require exact exhaustion of both streams."""
    for frame, rgb in zip(FRAMES, previous, strict=True):
        if frame in CUE:
            item = next(fresh, None)
            require(item and item[0] == frame, f"Missing or reordered render at {frame}")
            require(item[1] != rgb, f"No visible RGB change at {frame}")
            rgb = item[1]
        hashes.append(hashlib.sha256(rgb).hexdigest())
        yield rgb
    require(next(fresh, None) is None, "Extra render")


def command(blender, project, path, action):
    return [
        blender,
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        project,
        "--python-exit-code",
        "1",
        "-P",
        Path(retake_stage.__file__).resolve(),
        "--",
        path,
        action,
    ]


def timed(cmd, path):
    with path.open("x+b") as log:
        return paper_series._timed(cmd, subprocess.DEVNULL, log, log)


def partial(cmd, dest, scratch, job, result, folder, prior):
    # The first part of the old movie can be decoded and encoded during startup.
    # Four closed TGAs fit in scratch. Only the full control needs streaming stills.
    with ThreadPoolExecutor(max_workers=1) as pool:
        worker = pool.submit(timed, cmd, dest / "cycles.log")

        def replacements():
            result["worker"] = worker.result()
            plan = read(dest / "plan.json")
            require(plan == read(folder / "plan.json"), "Changed Window support")
            writes = []
            for frame in job["frames"]:
                pixels, row = window_run._finish(frame, job, plan, scratch, dest)
                writes.append(row)
                yield frame, pixels
            result["writes"] = writes

        result["rgb_sha256"] = []
        with closing(decoded(folder, prior["sink"])) as previous:
            yield from splice(previous, replacements(), result["rgb_sha256"])


def guard(rect, bands):
    x, y, r, b = rect
    cuts = {"left": x, "right": SIZE[0] - r, "top": y, "bottom": SIZE[1] - b}
    require(set(bands) == {k for k, v in cuts.items() if v}, "Wrong cut witnesses")
    for g in bands.values():
        require(
            0 <= g["retained"] <= g["edge"] <= g["max"] <= window_film.MAX_CORNER
            and g["retained"] <= window_film.MAX_INNER
            and g["edge"] <= window_film.MAX_EDGE,
            "Failed Window guard",
        )


def artifacts(dest):
    return {name: digest(dest / name) for name in FILES}


def verify(dest, binding, prior, result):
    """Check actual renderer work separately from the 96 output exposures."""
    require(read(dest / "source.json") == binding["source"], "Changed source request")
    edited = digest(dest / "glint.blend")
    original = binding["source"]["project"]
    require(edited != original, "Unedited project")
    edit, audit = read(dest / "edit.json"), read(dest / "reopen.json")
    common = {"project": edited, "blender": binding["blender"]}
    matches(edit, {**common, "source": original})
    matches(audit, common)
    before, after = edit["before"], audit["after"]
    retake_stage.check_rows(before, False)
    retake_stage.check_rows(after, True, before)
    job = render_job(binding, edited)
    request = read(dest / "job.json")
    request.pop("dest")
    request.pop("scratch")
    plan, worker = read(dest / "plan.json"), read(dest / "worker.json")
    require(request == worker["job"] == job, "Wrong render request")
    require(
        plan == window_plan.schedule(job, plan["bounds"])
        and worker["plan_sha256"] == digest(dest / "plan.json"),
        "Wrong render plan",
    )
    require(worker["settings"]["blender"] == binding["blender"], "Different Blender")
    elapsed = result["worker"]["wall_s"]
    if binding["mode"] == "full":
        require(prior is None, "Control cannot reuse frames")
        window_run.check_worker(job, plan, worker, elapsed)
        expected = [None] * len(FRAMES)
    else:
        # Window's original 96-frame receipt already passed check_worker in audit().
        matches(worker, {"settings": prior["settings"]})
        require(
            [r["pose"] for r in prior["writes"]] == [r["pose"] for r in before],
            "Original poses differ",
        )
        require(plan["rects"] == [r["rect"] for r in prior["writes"]], "Different windows")
        expected = list(prior["sink"]["rgb_sha256"])
    durations([worker["plan_s"], *(r["seconds"] for r in worker["writes"])], elapsed)
    for frame, row, finish in zip(job["frames"], worker["writes"], result["writes"], strict=True):
        positive(row["seconds"])
        require(
            frame == row["frame"] == finish["frame"]
            and row["pose"] == after[frame - 1]["pose"]
            and row["rect"] == plan["rects"][frame - 1],
            f"Wrong exposure {frame}",
        )
        if binding["mode"] == "full":
            matches(finish, row)
        guard(row["rect"], finish["guard"])
        durations([finish["read_s"], finish["finish_s"]], result["assembly_wall_s"])
        sha = finish["rgb_sha256"]
        require(sha != expected[frame - 1], f"Stale exposure {frame}")
        expected[frame - 1] = sha
    require(
        expected == result["rgb_sha256"] and len(set(expected)) == len(FRAMES),
        "Wrong assembled timeline",
    )
    return worker


def check_clock(result):
    sink = result["sink"]
    for key in ("edit", "worker"):
        cost = result[key]
        positive(cost["wall_s"], cost["cpu_s"], cost["peak_rss_bytes"])
    positive(result["driver_cpu_s"], result["children_cpu_s"], sink["verify_s"])
    worker = result["worker"]["wall_s"]
    durations([worker], result["assembly_wall_s"])
    # Partial mode cannot open replacement TGAs until worker.result() returns.
    # Full mode consumes finished TGAs while the renderer is still running.
    parts = [t[k] for t in result["writes"] for k in ("read_s", "finish_s")]
    if result["binding"]["mode"] != "full":
        parts.append(worker)
    durations(parts, result["assembly_wall_s"])
    durations([result["assembly_wall_s"]], sink["encode_s"])
    durations([sink["encode_s"], sink["verify_s"]], sink["wall_s"])
    durations([result["edit"]["wall_s"]], result["prep_s"])
    durations([result["prep_s"], sink["wall_s"]], result["wall_s"])
    require(
        sink["rgb_sha256"] == sink["decoded_rgb_sha256"] == result["rgb_sha256"],
        "Movie differs from timeline",
    )


def run(root, dest, mode, blender):
    start, cpu = perf_counter(), process_time()
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    root, dest = root.resolve(strict=True), dest.resolve()
    require(not dest.is_relative_to(root), "Keep the immutable original directory separate")
    project, binding, prior = inputs(root, mode)
    dest.mkdir(parents=True)
    result = {"binding": binding}
    source = dest / "source.json"
    write(source, binding["source"])
    result["edit"] = timed(command(blender, project, source, "edit"), dest / "edit.log")
    edited = dest / "glint.blend"
    job = render_job(binding, digest(edited))
    with TemporaryDirectory(prefix=".retake-", dir=dest) as temp:
        scratch = Path(temp)
        path = dest / "job.json"
        write(path, {**job, "dest": str(dest), "scratch": temp})
        cmd = command(blender, edited, path, "reopen")

        def produce():
            begin = perf_counter()
            if mode == "full":
                full = {}
                yield from window_run.produce(cmd, dest, scratch, job, full)
                result.update(
                    worker=full["worker"],
                    writes=full["writes"],
                    rgb_sha256=[r["rgb_sha256"] for r in full["writes"]],
                )
            else:
                yield from partial(cmd, dest, scratch, job, result, root / f"film-{mode}", prior)
            result["assembly_wall_s"] = perf_counter() - begin
            result["files"] = artifacts(dest)
            verify(dest, binding, prior, result)

        def validate():
            require(
                inputs(root, mode)[1] == binding and result["files"] == artifacts(dest),
                "Changed inputs before publication",
            )

        result["prep_s"] = perf_counter() - start
        with closing(produce()) as frames:
            result["sink"] = stream_sink.encode(frames, dest / "movie.mp4", SIZE, validate=validate)
    end = resource.getrusage(resource.RUSAGE_CHILDREN)
    result.update(
        driver_cpu_s=process_time() - cpu,
        children_cpu_s=end.ru_utime + end.ru_stime - usage.ru_utime - usage.ru_stime,
        peak_driver_rss_bytes=cards_movie._driver_peak_rss(),
        wall_s=perf_counter() - start,
    )
    check_clock(result)
    write(dest / "result.json", result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Immutable Aster original directory")
    parser.add_argument("output", type=Path, help="Parent of fresh per-mode directories")
    parser.add_argument("mode", choices=MODES, help="full renders all 96 natively")
    parser.add_argument("--blender", default=os.getenv("BLENDER", "blender"))
    args = parser.parse_args(argv)
    data = run(args.root, args.output / args.mode, args.mode, args.blender)
    print(args.mode, data["wall_s"], "seconds,", len(data["writes"]), "rendered")


if __name__ == "__main__":
    main()
