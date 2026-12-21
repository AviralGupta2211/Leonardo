"""Stream native linear RGB, albedo and normal planes through a reusable OIDN device."""

import argparse
import ctypes as ct
import json
import os
import platform
import resource
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter, process_time

from PIL import Image

from .finish_project import memory
from .halo_run import digest, write
from .lathe_oidn import Denoiser
from .lathe_run import HERE, check, payload, sources
from .lathe_schema import load, require
from .lumen_run import frames


class Display:
    def __init__(self, library, table, w, h):
        self.lib = ct.CDLL(str(library.resolve(strict=True)))
        self.transform = self.lib.display
        self.transform.restype = ct.c_int
        self.transform.argtypes = [ct.c_void_p, ct.c_size_t] * 3
        with Image.open(table) as image:
            require(image.size == (65 * 65, 65) and image.mode == "RGB", "Invalid display table")
            self.table = image.convert("RGBA").tobytes()
        self.result = ct.create_string_buffer(w * h * 3)
        self.size = (w, h)

    def __call__(self, data):
        if self.transform(
            data, len(data), self.table, len(self.table), self.result, len(self.result)
        ):
            raise ValueError("Invalid linear frame")
        return Image.frombytes("RGB", self.size, self.result.raw)


def identities(a):
    code = sources(a)
    code["display"] = digest(a.display)
    code["finish_trace.metal"] = digest(HERE / "finish_trace.metal")
    if a.filter != "raw":
        require(a.oidn is not None, "Missing OIDN library")
        code["oidn"] = digest(a.oidn)
    return code


def linears(a, d, selected, w, h, send):
    cmd = [
        str(a.binary.resolve(strict=True)),
        str(HERE),
        *map(str, [w, h, a.samples, len(selected), 1, a.mode, a.seed]),
    ]
    size = w * h * 12
    with tempfile.TemporaryFile() as inp, tempfile.TemporaryFile() as log:
        start = perf_counter()
        inp.write(payload(d, selected, a.lut, True))
        inp.seek(0)
        prepare = perf_counter() - start
        tick = perf_counter()
        with subprocess.Popen(cmd, stdin=inp, stdout=subprocess.PIPE, stderr=log) as child:
            try:
                for f in selected:
                    planes = [child.stdout.read(size) for _ in range(3)]
                    if any(len(p) != size for p in planes):
                        log.seek(0)
                        raise ValueError(
                            "Truncated linear output: "
                            + log.read()[-1600:].decode(errors="replace")
                        )
                    send(f, *planes)
                    del planes
                require(child.stdout.read(1) == b"", "Extra linear output")
                _, status, cost = os.wait4(child.pid, 0)
                child.returncode = os.waitstatus_to_exitcode(status)
                require(child.returncode == 0, "Worker exited abnormally")
            finally:
                child.stdout.close()
        elapsed = perf_counter() - tick
        log.seek(0)
        rows = [json.loads(line) for line in log]
        check(rows, selected)
        return (
            prepare,
            rows,
            {
                "wall_s": elapsed,
                "includes_filter_and_png": True,
                "cpu_s": cost.ru_utime + cost.ru_stime,
                "peak_rss_bytes": cost.ru_maxrss,
            },
        )


def run(a):
    swap = memory()
    start, cpu = perf_counter(), process_time()
    a.dest.mkdir(parents=True)
    selected = frames(a.frames)
    w, h = a.height * 16 // 9, a.height
    identity = digest(a.scene)
    d = load(a.scene)
    code = identities(a)
    output = Display(a.display, a.lut, w, h)
    writes = []
    with ExitStack() as stack:
        denoise = None
        tick = perf_counter()
        if a.filter != "raw":
            denoise = stack.enter_context(Denoiser(a.oidn, w, h, guides=a.filter == "guided"))
        setup = perf_counter() - tick

        def send(frame, color, albedo, normal):
            t = perf_counter()
            if denoise:
                color = (
                    denoise.filter(color, albedo, normal)
                    if a.filter == "guided"
                    else denoise.filter(color)
                )
            filtered = perf_counter()
            image = output(color)
            displayed = perf_counter()
            dst = a.dest / f"frame_{frame:04d}.png"
            image.save(dst, compress_level=1)
            writes.append(
                {
                    "frame": frame,
                    "filter_s": filtered - t,
                    "display_s": displayed - filtered,
                    "sha256": digest(dst),
                    "png_s": perf_counter() - displayed,
                }
            )

        prepare, rows, worker = linears(a, d, selected, w, h, send)
        for record, detail in zip(writes, rows, strict=True):
            record["worker"] = detail
    require(identities(a) == code and digest(a.scene) == identity, "Source changed")
    data = {
        "scene_sha256": identity,
        "code": code,
        "size": [w, h],
        "frames": selected,
        "seed": a.seed,
        "samples": a.samples,
        "backend": "finish",
        "mode": a.mode,
        "filter": a.filter,
        "worker": worker,
        "device": rows[0]["device"],
        "writes": writes,
        "prepare_s": prepare,
        "filter_setup_s": setup,
        "gpu_s": sum(r["gpu_s"] for r in rows),
        **{k: sum(r[k] for r in writes) for k in ("filter_s", "display_s", "png_s")},
        "wall_s": perf_counter() - start,
        "driver_cpu_s": process_time() - cpu,
        "driver_high_water_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "python": platform.python_version(),
        "machine": platform.machine(),
        "swap_before": swap,
        "swap_after": memory(),
    }
    write(a.dest / "result.json", data)
    print(
        a.dest.name,
        {k: round(data[k], 4) for k in ("wall_s", "gpu_s", "filter_s", "display_s", "png_s")},
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("scene", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("binary", type=Path)
    p.add_argument("display", type=Path)
    p.add_argument("lut", type=Path)
    p.add_argument("--oidn", type=Path)
    p.add_argument("--height", type=int, choices=(360, 720, 1080), default=360)
    p.add_argument("--mode", type=int, choices=(4, 5, 6), default=4)
    p.add_argument("--filter", choices=("raw", "color", "guided"), default="guided")
    p.add_argument("--samples", type=int, default=8)
    p.add_argument("--seed", type=int, default=37)
    p.add_argument("--frames", default="1,48,96")
    if sys.platform != "darwin":
        p.error("The native driver uses Apple Metal")
    run(p.parse_args())
