"""Emit an immutable Metal run, optional scene-linear probes and stage-level timing."""

import argparse
import math
from pathlib import Path
from tempfile import TemporaryFile
from time import perf_counter

from . import continuation_shader, relay_run
from .alloy_run import pack
from .halo_run import digest, write
from .lathe_record import read
from .lathe_schema import require
from .lumen_run import frames

DEPTHS = {"shallow": 1, "full": 2, "deep": 3, "uniform": 2, "adaptive": 2, "tiered": 2}
FIXED = frozenset(("shallow", "full", "deep"))


def validate_timing(row):
    spans = [row[k] for k in ("trace_s", "reconstruction_span_s", "display_s")]
    require(
        all(type(v) in (float, int) and math.isfinite(v) and v >= 0 for v in spans)
        and spans[0] > 0
        and spans[2] > 0
        and type(row["gpu_s"]) in (float, int)
        and math.isclose(sum(spans), row["gpu_s"], abs_tol=1e-8),
        "Invalid stage breakdown",
    )


def run(
    *,
    build: Path,
    finish: Path,
    dest: Path,
    scene="hero",
    name="original",
    selected="1,48,96",
    height=1080,
    samples=4,
    seed=37,
    policy="full",
    probability=0.5,
    coin_seed=101,
    stratum=0,
    capture=False,
):
    """Batches are serial. Worker timings exclude raw probe writes from the GPU interval."""
    start = perf_counter()
    require(scene in ("hero", "fill") and name in ("original", "edit"), "Unknown scene")
    require(type(samples) is int and 1 <= samples <= 256, "Invalid sample count")
    require(type(seed) is int and 0 <= seed < 2**31 and type(capture) is bool, "Invalid settings")
    require(type(height) is int and height in (360, 1080), "Invalid height")
    require(policy in DEPTHS, "Unknown policy")
    width = height * 16 // 9
    chosen = frames(selected)
    mode = DEPTHS[policy]
    root = build / scene
    info = read(build / "build.json")
    frozen = build / "fusion.metal"
    require(
        info["profile"] == 2
        and info["transfer"] == "shared"
        and digest(frozen) == info["sha256"]["fusion.metal"]
        and digest(root / "relay") == info["sha256"]["relay"],
        "Unverified worker",
    )
    source = continuation_shader.source(
        frozen.read_bytes(),
        "full" if policy in FIXED else policy,
        probability,
        coin_seed,
        stratum=stratum,
    )
    dest.mkdir(mode=0o700)
    shader = dest / "trace.metal"
    shader.write_bytes(source)
    data, code = relay_run.inputs(root, name, finish, shader)
    triangles = root / ("export" + name) / "tri.bin"
    command = [(root / "relay").absolute(), shader.absolute(), "2"]
    if capture:
        command.append(dest.absolute())
    with TemporaryFile() as inp, TemporaryFile() as log:
        pack(inp, data, triangles, width, height, chosen, samples, mode, seed)
        relay_run.append_lut(inp, finish / "agx.png")
        preparation = perf_counter() - start
        outputs, worker = relay_run.render(command, inp, log, dest, (width, height), chosen)
    wall = perf_counter() - start
    require(relay_run.inputs(root, name, finish, shader) == (data, code), "Changed input")
    for i, result in enumerate(outputs, 1):
        validate_timing(result["worker"])
        if capture:
            raw = dest / f"probe-{i}.f32"
            require(raw.stat().st_size == width * height * 24, "Invalid probe size")
            result["raw_sha256"] = digest(raw)
    receipt = {
        "schema": "continuation/1",
        "scene": scene,
        "name": name,
        "project": data["project"],
        "triangles": data["triangles"],
        "code": code,
        "build": digest(build / "build.json"),
        "frames": chosen,
        "size": [width, height],
        "samples": samples,
        "mode": mode,
        "seed": seed,
        "policy": policy,
        "probability": None if policy in FIXED else probability,
        "coin_seed": None if policy in FIXED else coin_seed,
        "stratum": stratum,
        "profile": 2,
        "capture": capture,
        "setup_s": preparation,
        "wall_s": wall,
        "worker": worker,
        "writes": outputs,
    }
    write(dest / "result.json", receipt)
    print(dest.name, len(chosen), "frames", round(wall, 4), "seconds", flush=True)
    return receipt


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("build", type=Path)
    p.add_argument("finish", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("--scene", choices=("hero", "fill"), default="hero")
    p.add_argument("--name", choices=("original", "edit"), default="original")
    p.add_argument("--selected", default="1,48,96")
    for name, default in [("height", 1080), ("samples", 4), ("seed", 37), ("coin-seed", 101)]:
        p.add_argument("--" + name, type=int, default=default)
    p.add_argument("--policy", choices=tuple(DEPTHS), default="full")
    p.add_argument("--stratum", type=int, choices=range(4), default=0)
    p.add_argument("--probability", type=float, default=0.5)
    p.add_argument("--capture", action="store_true")
    run(**vars(p.parse_args()))


if __name__ == "__main__":
    main()
