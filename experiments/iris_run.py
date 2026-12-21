"""Build a fresh Aster project from a mechanical recipe and reopen it before use."""

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path
from time import perf_counter, process_time

from . import interval_run, iris_model, paper_series, window_run
from .halo_run import digest, write
from .lathe_record import matches, read
from .lathe_schema import require


def recipe(shot):
    return json.dumps(
        iris_model.plan(shot), sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")


def source(shot):
    # The parent is the editable parametric source, not a previous Blender project.
    sha = hashlib.sha256(recipe(shot)).hexdigest()
    return {
        "shot": shot,
        "project": sha,
        "scene_sha256": sha,
        "mode": "build",
        "generators": {
            leaf: digest(Path(__file__).with_name(leaf))
            for leaf in ("iris_model.py", "iris_stage.py")
        },
    }


def check(stage, shot):
    result, worker = interval_run._read_worker(stage)
    matches(result, worker)
    matches(worker, {"job": source(shot), "derived": digest(stage / "interval.blend")})
    require((stage / "recipe.json").read_bytes() == recipe(shot), "Changed iris recipe")
    matches(read(stage / "reopen.json"), worker)
    require(result["audit_sha256"] == digest(stage / "reopen.json"), "Changed iris audit")
    require(
        result["worker"]["wall_s"] + result["audit"]["wall_s"] <= result["wall_s"]
        and result["audit"]["wall_s"] > 0,
        "Invalid iris timing",
    )
    window_run.inputs(stage)
    return result


def build(shot, dest, blender):
    start, cpu = perf_counter(), process_time()
    dest = dest.absolute()
    spec = source(shot)
    dest.mkdir(parents=True)
    path, project = dest / "job.json", dest / "interval.blend"
    (dest / "recipe.json").write_bytes(recipe(shot))
    write(path, {**spec, "dest": str(dest)})
    prefixes = [blender, "-b", "--factory-startup", "--disable-autoexec"]
    worker = Path(__file__).with_name("iris_stage.py")
    script = ["--python-exit-code", "1", "-P", worker, "--", path]
    times = {}
    for action, objects in (("build", []), ("reopen", [project])):
        with (dest / f"{action}.log").open("x+b") as log:
            times[action] = paper_series._timed(
                [*prefixes, *objects, *script, action], subprocess.DEVNULL, log, log
            )
    saved = read(dest / "worker.json")
    matches(saved, {"job": spec, "derived": digest(project)})
    require(read(dest / "reopen.json") == saved, "Iris changed on reopen")
    interval_run._save(
        dest,
        {
            **saved,
            "worker": times["build"],
            "audit": times["reopen"],
            "worker_sha256": digest(dest / "worker.json"),
            "job_sha256": digest(path),
            "audit_sha256": digest(dest / "reopen.json"),
        },
        start,
        cpu,
    )
    return check(dest, shot)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("shot", choices=("original", "edit"))
    p.add_argument("dest", type=Path)
    p.add_argument("--blender", default=os.getenv("BLENDER", "blender"))
    result = build(**vars(p.parse_args()))
    print(result["wall_s"], result["inventory"])
