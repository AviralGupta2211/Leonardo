"""Time Prism against Window from a saved Interval stage. See prism_crop.md."""

import argparse
import json
import os
import resource
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, process_time

from . import prism_cycles, stream_sink, window_film, window_run
from .alloy_cycles import digest, write
from .lathe_schema import require


def arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument(
        "--check-against",
        type=Path,
        metavar="NATIVE",
        help="Only compare a finished delivery against a matching Window native directory",
    )
    parser.add_argument("--frames", choices=("pilot", "full"), default="pilot")
    parser.add_argument("--height", type=int, choices=(1080,), default=1080)
    parser.add_argument("--samples", type=int, choices=(8,), default=8)
    parser.add_argument("--transport", choices=("tga",), default="tga")
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--margin", type=int, default=24, help="Minimum extra context per side")
    parser.add_argument("--context", type=int, default=40, help="Target extra context per side")
    parser.add_argument("--blender", default=os.getenv("BLENDER", "blender"))
    parser.set_defaults(
        adaptive=0.05,
        mode="interval",
        grid=32,
        seed=37,
        keep_frames=False,
    )
    args = parser.parse_args(argv)
    require(16 <= args.margin <= args.context <= args.height, "Invalid context limits")
    return args


def make_job(source, args):
    return dict(window_run.make_job(source, args), support="prism", context=args.context)


def verify_plan(dest, data):
    job = data["job"]
    require(
        job["support"] == "prism"
        and window_run.read(dest / "plan.json") == prism_cycles.schedule(job, data["geometry"]),
        "Inconsistent Prism plan",
    )


def checked(stage, dest, *, redecode=False):
    data = window_run.checked(stage, dest, redecode=redecode)
    verify_plan(dest, data)
    return data


def compare(args):
    """Run only after delivery. Verify the same stage, settings, pixels and poses."""
    from . import window_record

    native = args.check_against
    control = window_run.checked(args.stage, native)
    data = checked(args.stage, args.dest)
    job = data["job"]
    for key in ("size", "frames", "samples", "adaptive", "seed", "transport", "save_png", "movie"):
        require(control["job"][key] == job[key], f"Unmatched {key}")
    require(
        control["job"]["mode"] == "native"
        and control["settings"] == data["settings"]
        and job["size"] == [1920, 1080]
        and job["transport"] == "tga"
        and job["samples"] == 8
        and control["unique_rgb"] == data["unique_rgb"] == len(job["frames"]),
        "Expected matched native and Prism deliveries",
    )
    for take in (control, data):
        window_record.costs(take)
    metrics = window_record.compare(
        window_record.verified(native, control),
        window_record.verified(args.dest, data),
        job["movie"],
    )
    return {
        "native_s": control["wall_s"],
        "candidate_s": data["wall_s"],
        "plan_s": data["plan_s"],
        "fraction": data["fraction"],
        "runs": job["runs"],
        "margin": job["margin"],
        "context": job["context"],
        **metrics,
    }


def render(args):
    """Window's saved-stage clock with a distinct worker and geometry replay."""
    start, cpu = perf_counter(), process_time()
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    project, source = window_run.inputs(args.stage)
    job = make_job(source, args)
    dest = args.dest.absolute()
    dest.mkdir(parents=True)
    result = {}
    with TemporaryDirectory(prefix=".prism-", dir=dest) as temp:
        scratch = Path(temp)
        request = {**job, "dest": str(dest), "scratch": str(scratch)}
        path = dest / "job.json"
        write(path, request)
        cmd = [
            args.blender,
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            project,
            "--python-exit-code",
            "1",
            "-P",
            Path(prism_cycles.__file__).resolve(),
            "--",
            path,
        ]

        def validate():
            require(
                result
                and window_run.inputs(project) == (project, source)
                and window_run.read(path) == request
                and digest(dest / "plan.json") == result["plan_sha256"]
                and digest(dest / "worker.json") == result["worker_sha256"],
                "Changed delivery inputs",
            )
            verify_plan(dest, result)

        prep_s = perf_counter() - start
        sink = None
        with closing(window_run.produce(cmd, dest, scratch, job, result)) as frames:
            if job["movie"]:
                sink = stream_sink.encode(
                    frames, dest / "movie.mp4", tuple(job["size"]), validate=validate
                )
                require(
                    sink["decoded_rgb_sha256"]
                    == sink["rgb_sha256"]
                    == [r["rgb_sha256"] for r in result["writes"]],
                    "Movie does not match the assembled take",
                )
            else:
                for _ in frames:
                    pass
                validate()
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    result.update(
        job_sha256=digest(path),
        sink=sink,
        prep_s=prep_s,
        sky_rgb=list(window_film.SKY),
        trim=window_film.TRIM,
        driver_cpu_s=process_time() - cpu,
        children_cpu_s=(after.ru_utime + after.ru_stime) - (before.ru_utime + before.ru_stime),
        wall_s=perf_counter() - start,
    )
    write(dest / "result.json", result)
    return result


def main(argv=None):
    options = arguments(argv)
    if options.check_against is not None:
        print(json.dumps(compare(options), allow_nan=False, indent=2))
        return
    result = render(options)
    keys = (
        "wall_s",
        "plan_s",
        "fraction",
        "planned_fraction",
        "size_runs",
        "rect_runs",
        "unique_rgb",
    )
    print(json.dumps({k: result[k] for k in keys}, allow_nan=False))


if __name__ == "__main__":
    main()
