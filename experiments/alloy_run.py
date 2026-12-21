"""Stream a rigid Nocturne project through the instance renderer and a persistent filter."""

import argparse
import json
import os
import struct
import subprocess
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryFile
from time import perf_counter

from .alloy_relief import paired, restore
from .alloy_transfer import build
from .finish_run import Display
from .halo_run import digest, write
from .lathe_oidn import Denoiser
from .lathe_record import durations, matches, read
from .lathe_run import check
from .lathe_schema import require
from .lumen_run import frames

HERE = Path(__file__).resolve().parent


def inputs(root, name, finish, oidn, shader):
    export = root / ("export" + name)
    scene = read(export / "scene.json")
    project = root / "design" / (name + ".blend")
    report = root / "design" / (name + "-report.json")
    triangles = export / "tri.bin"
    identity = digest(project)
    matches(scene, {"project": identity, "triangles": digest(triangles)})
    matches(read(report), {"blend_sha256": identity, "passed": True, "frames_checked": 96})
    paths = [
        finish / "display.dylib",
        finish / "agx.png",
        oidn,
        root / "alloy",
        shader,
        report,
        export / "scene.json",
    ]
    return scene, {f.name: digest(f) for f in paths}


def pack(stream, scene, triangles, w, h, selected, samples, mode, seed):
    objects = scene["objects"]
    offset = 0
    for mesh in objects:
        require(mesh["offset"] == offset and mesh["count"] > 0, "Invalid triangle range")
        offset += mesh["count"]
    n = len(objects)
    require(
        1 <= n <= 256 and 1 <= offset <= 2000000 and triangles.stat().st_size == offset * 128,
        "Wrong film geometry",
    )
    stream.write(struct.pack("<8I", w, h, len(selected), n, offset, samples, mode, seed))
    stream.write(struct.pack(f"<{n}I", *(o["count"] for o in objects)))
    stream.write(triangles.read_bytes())
    require([f["frame"] for f in scene["frames"]] == list(range(1, 97)), "Expected full animation")
    for frame in selected:
        shot = scene["frames"][frame - 1]
        require(len(shot["transforms"]) == n and len(shot["lights"]) == 4, "Invalid inventory")
        for t in shot["transforms"]:
            stream.write(struct.pack("<12f", *t))
        for row in (shot["camera"], *shot["lights"]):
            stream.write(struct.pack("<16f", *row))
        stream.write(struct.pack("<4f", *scene["sky"], 0.0))
    stream.seek(0)


def run(args):
    start = perf_counter()
    if args.filter == "paired":
        calibration = args.calibration or args.root
        require(args.shader.read_bytes() == paired(build(calibration)), "Unsupported detail kernel")
    else:
        require(args.shader.name != "paired.metal", "Signed output requires paired processing")
    h = args.height
    w = h * 16 // 9
    selected = frames(args.frames)
    args.dest.mkdir()
    scene, code = inputs(args.root, args.name, args.finish, args.oidn, args.shader)
    data = args.root / ("export" + args.name) / "tri.bin"
    outputs = []
    with ExitStack() as scope:
        inp = scope.enter_context(TemporaryFile())
        log = scope.enter_context(TemporaryFile())
        pack(inp, scene, data, w, h, selected, args.samples, args.mode, args.seed)
        display = Display(args.finish / "display.dylib", args.finish / "agx.png", w, h)
        guided = args.filter == "guided"
        denoiser = None
        if args.filter != "raw":
            denoiser = scope.enter_context(Denoiser(args.oidn, w, h, guides=guided))
        setup = perf_counter() - start
        command = [args.root / "alloy", args.shader]
        begin = perf_counter()
        with subprocess.Popen(command, stdin=inp, stderr=log, stdout=subprocess.PIPE) as child:
            try:
                for f in selected:
                    buffers = [child.stdout.read(w * h * 12) for _ in range(3)]
                    if any(len(b) != w * h * 12 for b in buffers):
                        log.seek(0)
                        raise RuntimeError(log.read()[-3500:].decode(errors="replace"))
                    tick = perf_counter()
                    image = buffers[0]
                    if denoiser:
                        image = denoiser.filter(*buffers) if guided else denoiser.filter(image)
                    if args.filter == "paired":
                        image = restore(image, buffers[1])
                    filtered = perf_counter()
                    name = args.dest / f"frame_{f:04d}.png"
                    display(image).save(name, compress_level=1)
                    sha = digest(name)
                    outputs.append(
                        {
                            "frame": f,
                            "sha256": sha,
                            "filter_s": filtered - tick,
                            "display_png_s": perf_counter() - filtered,
                        }
                    )
                    del image, buffers
                require(not child.stdout.read(1), "Extra film")
                _, status, cost = os.wait4(child.pid, 0)
                child.returncode = os.waitstatus_to_exitcode(status)
                require(child.returncode == 0, "Alloy renderer failed")
            finally:
                child.stdout.close()
        elapsed = perf_counter() - begin
        log.seek(0)
        rows = [json.loads(line) for line in log]
        check(rows, selected)
        durations([r["wall_s"] for r in rows], elapsed)
        for record, detail in zip(outputs, rows, strict=True):
            record["worker"] = detail
    wall = perf_counter() - start
    require(
        inputs(args.root, args.name, args.finish, args.oidn, args.shader) == (scene, code),
        "Input changed",
    )
    result = {
        "backend": "alloy",
        "code": code,
        "triangles": scene["triangles"],
        "project": scene["project"],
        "device": rows[0]["device"],
        "frames": selected,
        "size": [w, h],
        "mode": args.mode,
        "samples": args.samples,
        "seed": args.seed,
        "filter": args.filter,
        "setup_s": setup,
        "wall_s": wall,
        "worker": {
            "wall_s": elapsed,
            "cpu_s": cost.ru_utime + cost.ru_stime,
            "peak_rss_bytes": cost.ru_maxrss,
        },
        "writes": outputs,
    }
    write(args.dest / "result.json", result)
    print(args.dest.name, round(wall, 4), round(sum(r["gpu_s"] for r in rows), 4), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("name", choices=("original", "edit", "variation"))
    p.add_argument("dest", type=Path)
    p.add_argument("finish", type=Path)
    p.add_argument("oidn", type=Path)
    p.add_argument("--shader", type=Path, default=HERE / "alloy_trace.metal")
    p.add_argument("--calibration", type=Path, help="Shared radial texture calibration root")
    p.add_argument("--frames", default="1,48,96")
    p.add_argument("--height", type=int, choices=[360, 1080], default=360)
    p.add_argument("--mode", type=int, choices=[0, 1, 2, 3], default=2)
    p.add_argument("--samples", type=int, default=8)
    p.add_argument("--filter", choices=["raw", "color", "guided", "paired"], default="color")
    p.add_argument("--seed", type=int, default=37)
    run(p.parse_args())
