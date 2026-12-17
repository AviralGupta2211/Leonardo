"""Deterministic shot compiler and single-attempt offline benchmark driver."""

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from functools import partial
from itertools import accumulate
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from experiments import (
    draft_panel,
    take_adaptive,
    take_aperture,
    take_bank,
    take_interaction,
    take_lattice,
    take_nature,
    take_product,
)
from leonardo.evaluation import ArtifactError
from leonardo.studio.images import observe
from leonardo.studio.runtime import Settings, cpu, read, run, write

ROOT = Path(__file__).resolve().parents[1]
CURVE = ROOT / "evidence/19-press/validation.json"
FILTER = ROOT / "evidence/20-studio/filter.json"
PHASE = ROOT / "evidence/21-atelier/phase.json"
APERTURE = ROOT / "evidence/22-foundry/directional.json"
BANKS = ("linear4", "phase4")
GATES = ("bilinear", "learned", "adaptive", "aperture", *BANKS)
MODES = ("legacy", "off", "on", "direct", *GATES, "probe")
DIRECTIONS = ("left", "right", "up", "down")


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def plan(brief, enabled):
    """All parsers see only the same text. Priority breaks ties."""
    choices = {}
    for name, module in (
        ("interaction", take_interaction),
        ("product", take_product),
        ("nature", take_nature),
    ):
        spec = module.plan(brief)
        if spec:
            choices[name] = spec
    if not choices:
        return None
    family = max(choices, key=lambda n: choices[n]["score"])
    spec = choices[family]
    if (
        enabled
        and family == "interaction"
        and spec["kind"] == "pad"
        and take_interaction.recovery_function(spec)[0] == "exponential"
        and spec["soft"] != "rubber"
    ):
        spec["recovery"] = read(CURVE)["results"]["offline"]["depths"][35:-1]
    return {
        "family": family,
        "spec": spec,
        "scores": {k: v["score"] for k, v in choices.items()},
    }


def settings(row, mode):
    sensor = row.get("sensor", "")
    if sensor and sensor not in DIRECTIONS:
        raise ValueError("Invalid sensor motion")
    if mode not in MODES or (mode != "probe" and bool(sensor) != (mode in ("direct", *GATES))):
        raise ValueError("Mismatch between workload and renderer")
    if not isinstance(row["brief"], str) or not 1 <= len(row["brief"]) <= 1600:
        raise ValueError("Invalid brief")
    quality = row.get("sensor_samples", 64)
    if type(quality) is not int or quality not in (64, 128):
        raise ValueError("Invalid optical sample count")
    return sensor, quality if sensor else 16


def inspect(folder, probes=False):
    indices = (1, 48, 96) if probes else range(1, 97)
    previous = None
    rows = []
    if not probes and len(list(folder.glob("frame_*.png"))) != 96:
        raise ValueError("Invalid sequence")
    for f in indices:
        path = folder / (f"probe_{f}.png" if probes else f"frame_{f:04d}.png")
        with Image.open(path, formats=["PNG"]) as img:
            if img.mode != "RGB" or img.size != ((320, 180) if probes else (640, 360)):
                raise ValueError("Unexpected output format")
            luma = img.convert("L")
        stats = ImageStat.Stat(luma)
        delta = ImageStat.Stat(ImageChops.difference(luma, previous)).mean[0] if previous else None
        rows.append(
            {
                "frame": f,
                "mean": stats.mean[0],
                "p95": next(
                    i
                    for i, n in enumerate(accumulate(luma.histogram()))
                    if n >= 0.95 * luma.width * luma.height
                )
                / 255,
                "sd": stats.stddev[0],
                "change": delta,
                "sha256": sha(path),
            }
        )
        previous = luma
    blank = [r["frame"] for r in rows if not 2 < r["mean"] < 253 or r["sd"] < 3]
    motion = max(r["change"] for r in rows[1:])
    return {
        "passed": not blank and motion > 0.01,
        "blank": blank,
        "peak_change": motion,
        "rows": rows,
    }


def meter(probes):
    """One deterministic correction from preview luminance, quantized to half-stops."""
    rows = probes["rows"]
    high = max(r["p95"] for r in rows)
    low = min(r["p95"] for r in rows)
    mean = min(r["mean"] for r in rows) / 255
    if high > 0.94:
        return -1.0
    if high < 0.85 and (low < 0.28 or mean < 0.09):
        ratio = max(0.30 / max(low, 0.01), 0.1 / max(mean, 0.01))
        return min(2.5, math.ceil(4 * math.log2(ratio)) * 0.5)
    return 0.0


@contextmanager
def phase(result, label):
    start, proc = time.perf_counter(), cpu()
    result["stage"] = label
    try:
        yield
    finally:
        result["seconds"][label] = time.perf_counter() - start
        result["cpu_seconds"][label] = cpu() - proc


def process(cmd, log, stop):
    with log.open("xb") as stream:
        subprocess.run(
            cmd,
            stdout=stream,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            check=True,
            timeout=max(0.1, stop - time.perf_counter()),
        )


def encode(folder, stop):
    movie = folder / "preview.mp4"
    process(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-n",
            "-framerate",
            "24",
            "-start_number",
            "1",
            "-i",
            str(folder / "frame_%04d.png"),
            "-frames:v",
            "96",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "15",
            "-movflags",
            "+faststart",
            str(movie),
        ],
        folder / "encode.log",
        stop,
    )
    probe = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-count_frames",
            "-show_entries",
            "stream=nb_read_frames,width,height,avg_frame_rate",
            "-of",
            "json",
            str(movie),
        ],
        timeout=max(0.1, stop - time.perf_counter()),
    )
    if json.loads(probe)["streams"] != [
        {"width": 640, "height": 360, "avg_frame_rate": "24/1", "nb_read_frames": "96"}
    ]:
        raise ValueError("Invalid preview")
    return sha(movie)


def attempt(row, out, asset, mode, blender, result, stop):
    sensor, samples = settings(row, mode)
    result.update(samples=samples, sensor=sensor)
    folder = out / "scene"
    shot = folder / "shot.blend"

    def invoke(label, arg):
        req = out / (label + ".json")
        write(req, arg)
        cmd = [
            str(blender),
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
        ]
        if label != "build":
            cmd.append(str(shot))
        script = label if label in ("build", "reopen") else "render"
        cmd.extend(
            [
                "--python",
                str(ROOT / "experiments" / f"take_{script}.py"),
                "--",
                str(req),
            ]
        )
        process(cmd, out / (label + ".log"), stop)

    if mode == "legacy":
        with phase(result, "legacy"):
            cfg = Settings(640, 96, samples, "METAL", asset)
            result["legacy"] = draft_panel.trial(
                out / "old",
                row["brief"],
                cfg,
                runner=partial(run, blender=str(blender)),
            )
        legacy = result["legacy"]
        if "selected" not in legacy:
            return legacy["status"]
        with phase(result, "adapt"):
            previous = out / "old" / legacy["selected"]
            folder.mkdir()
            for p in [
                *(previous / "frames").glob("frame_*.png"),
                previous / "preview.mp4",
                previous / "shot.blend",
            ]:
                shutil.copyfile(p, folder / p.name)
            result["project"] = sha(shot)
            result["movie"] = sha(folder / "preview.mp4")
            result["timeline"] = inspect(folder)
            result["pixels"] = observe(folder, 96, (640, 360))
            if (
                not result["timeline"]["passed"]
                or not result["pixels"]["passed"]
                or not legacy["geometry_pass"]
            ):
                return "frame check failed"
            return "awaiting review"
    with phase(result, "plan"):
        candidate = plan(row["brief"], mode == "on")
        result["plan"] = candidate
        if not candidate:
            return "unsupported"
        if sensor and candidate["family"] != "product":
            return "ineligible"
    initial = out / "initial"
    result["exposure_ev"] = 0.0
    with phase(result, "build"):
        invoke(
            "build",
            {
                **candidate,
                "dest": str(folder),
                "asset": asset,
                "samples": samples,
                "resources": str(ROOT / "src/leonardo/studio/resources"),
                "sensor": sensor,
            },
        )
        facts = result["facts"] = read(folder / "facts.json")
        result["project"] = sha(shot)
    with phase(result, "reopen"):
        invoke(
            "reopen",
            {
                "facts": facts,
                "samples": samples,
                "asset": asset,
                "output": str(out / "audit.json"),
            },
        )
        audit = read(out / "audit.json")
        result["audit"] = {
            "passed": audit["passed"],
            "failures": audit["failures"],
            "frames": len(audit["frames"]),
        }
        if (
            not audit["passed"]
            or audit["blend_sha256"] != result["project"]
            or len(audit["frames"]) != 96
        ):
            return "invalid project"
    with phase(result, "preview"):
        invoke("preview", {"dest": str(folder), "mode": "preview"})
        result["probes"] = inspect(folder, True)
        for f in (1, 48, 96):
            p = folder / f"probe_{f}.png"
            p.rename(out / p.name)
        if not result["probes"]["passed"]:
            return "preview rejected"
        if candidate["spec"]["unhandled"]:
            return "unresolved"
    if adjustment := meter(result["probes"]):
        with phase(result, "meter"):
            # Preserve every initial project, report and preview. Rebuild deterministically once.
            initial.mkdir()
            for f in list(out.iterdir()):
                if f != initial:
                    f.rename(initial / f.name)
            job = read(initial / "build.json")
            job["exposure_ev"] = result["exposure_ev"] = adjustment
            result["before"] = {k: result[k] for k in ("project", "audit", "probes")}
            invoke("build", job)
            result["project"] = sha(shot)
            if read(folder / "facts.json") != facts:
                raise ValueError("Meter changed scene facts")
            invoke("reopen", read(initial / "reopen.json"))
            audit = read(out / "audit.json")
            result["audit"] = {
                "passed": audit["passed"],
                "failures": audit["failures"],
                "frames": len(audit["frames"]),
            }
            if (
                not audit["passed"]
                or audit["blend_sha256"] != result["project"]
                or len(audit["frames"]) != 96
            ):
                return "invalid project"
            invoke("preview", read(initial / "preview.json"))
            result["probes"] = inspect(folder, True)
            for f in (1, 48, 96):
                p = folder / f"probe_{f}.png"
                p.rename(out / p.name)
            if not result["probes"]["passed"]:
                return "preview rejected"
    if mode == "probe":
        return "development"
    render = "bank" if mode in BANKS else "gate" if mode in GATES else "direct"
    with phase(result, render):
        invoke(render, {"dest": str(folder), "mode": render})
        meta = result["renderer"] = read(folder / (render + ".json"))
        if meta["samples"] != samples or not meta["adapter"]:
            raise ValueError("Unexpected render settings")
    if mode in BANKS:
        with phase(result, "reconstruct"):
            weights = read(PHASE)["weights"] if mode == "phase4" else None
            result["capture"] = []
            for n in range(4):
                src = folder / f"phase_{n}.png"
                result["capture"].append(sha(src))
                src.rename(out / src.name)
            take_bank.develop(out, folder, meta, weights)
    elif mode in GATES:
        with phase(result, "reconstruct"):
            weights = read(FILTER)["weights"] if mode != "bilinear" else None
            if mode == "aperture":
                weights = read(APERTURE)
                result["aperture_sha256"] = sha(APERTURE)
            result["capture"] = sha(folder / "capture.png")
            developer = {"adaptive": take_adaptive, "aperture": take_aperture}.get(
                mode, take_lattice
            )
            developer.develop(folder / "capture.png", folder, meta["offsets"], weights)
            (folder / "capture.png").rename(out / "capture.png")
    with phase(result, "check"):
        result["timeline"] = inspect(folder)
        result["pixels"] = observe(folder, 96, (640, 360))
        if not result["timeline"]["passed"] or sha(shot) != result["project"]:
            return "frame check failed"
    with phase(result, "encode"):
        result["movie"] = encode(folder, stop)
    return "awaiting review" if result["pixels"]["passed"] else "frame check failed"


def measure(row, out, asset, mode, blender):
    start, proc = time.perf_counter(), cpu()
    result = {
        "asset": asset,
        "mode": mode,
        "brief": row["brief"],
        "seconds": {},
        "cpu_seconds": {},
        "human_edits": 0,
        "status": "error",
        "stage": "start",
    }
    out.mkdir()
    try:
        result["status"] = attempt(row, out, asset, mode, blender, result, start + 900)
    except (
        OSError,
        ValueError,
        TypeError,
        RuntimeError,
        LookupError,
        ArithmeticError,
        ArtifactError,
        ImportError,
        subprocess.SubprocessError,
    ) as exc:
        result["failure"] = type(exc).__name__
        (out / "failure.log").write_text(str(exc))
    finally:
        result.update(wall_s=time.perf_counter() - start, cpu_s=cpu() - proc)
        write(out / "result.json", result)
    print(
        out.name,
        result["status"],
        result["stage"],
        round(result["wall_s"], 3),
        flush=True,
    )
    return result


def jobs(rows, modes, assets):
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a nonempty list")
    labels = set()
    for index, row in enumerate(rows):
        key = row["id"]
        if not re.fullmatch(r"[a-z][a-z0-9]{0,23}", key) or key in labels:
            raise ValueError("Invalid or duplicate label")
        labels.add(key)
        sensor = row.get("sensor")
        choices = modes or (
            ["direct", "bilinear", "learned"] if sensor else ["legacy", "off", "on"]
        )
        for i, asset in enumerate(assets):
            sequence = choices[::-1] if (index + i) % 2 else choices
            seen = None
            for mode in sequence:
                settings(row, mode)
                ident = f"{key}-{asset}-{mode}"
                equivalent = None
                if mode in ("off", "on"):
                    if seen and plan(row["brief"], True) == plan(row["brief"], False):
                        equivalent = seen
                    seen = ident
                yield row, asset, mode, ident, equivalent


def isolated(row, folder, asset, mode, blender, sensor_samples=64):
    """Charge interpreter startup and result serialization to every trial."""
    start, proc = time.perf_counter(), cpu()
    argv = [
        sys.executable,
        "-m",
        "experiments.take_run",
        "--one",
        json.dumps(
            {
                "brief": row["brief"],
                "sensor": row.get("sensor", ""),
                "sensor_samples": sensor_samples,
            }
        ),
        str(folder),
        asset,
        mode,
        str(blender),
    ]
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL, start_new_session=True) as child:
        try:
            child.wait(timeout=900)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait()
    return {
        "wall_s": time.perf_counter() - start,
        "cpu_s": cpu() - proc,
        "exit": child.returncode,
    }


def main():
    start = time.perf_counter()
    if sys.argv[1:2] == ["--one"]:
        raw, path, asset, mode, exe = sys.argv[2:]
        if asset not in ("procedural", "hybrid"):
            raise ValueError("Invalid asset")
        measure(json.loads(raw), Path(path), asset, mode, Path(exe))
        return
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("panel", type=Path)
    args.add_argument("dest", type=Path)
    args.add_argument("--blender", type=Path, required=True)
    args.add_argument(
        "--assets",
        choices=("procedural", "hybrid"),
        nargs="+",
        default=["procedural", "hybrid"],
    )
    args.add_argument("--modes", choices=MODES, nargs="+")
    args.add_argument("--sensor-samples", type=int, choices=(64, 128), default=64)
    cfg = args.parse_args()
    if len(set(cfg.assets)) != len(cfg.assets) or (
        cfg.modes and len(set(cfg.modes)) != len(cfg.modes)
    ):
        args.error("Duplicate mode or asset")
    queue = list(jobs(read(cfg.panel), cfg.modes, cfg.assets))
    if any(mode in GATES for _, _, mode, _, _ in queue):
        import numpy as np

        print("NumPy", np.__version__, flush=True)
    dest = cfg.dest.resolve()
    dest.mkdir(parents=True)
    write(
        dest / "schedule.json",
        {
            "panel": sha(cfg.panel),
            "filter": sha(FILTER),
            "sensor_samples": cfg.sensor_samples,
            "aperture": sha(APERTURE) if any(m == "aperture" for _, _, m, _, _ in queue) else None,
            "phase": sha(PHASE) if any(m == "phase4" for _, _, m, _, _ in queue) else None,
            "recovery": sha(CURVE),
            "jobs": [[ident, alias] for *_, ident, alias in queue],
        },
    )
    overhead = time.perf_counter() - start
    times = {}
    for row, asset, mode, ident, alias in queue:
        if not alias:
            times[ident] = isolated(
                row,
                dest / ident,
                asset,
                mode,
                cfg.blender.resolve(),
                cfg.sensor_samples,
            )
            write(dest / (ident + ".json"), times[ident])
    write(
        dest / "timing.json",
        {"wall_s": time.perf_counter() - start, "setup_s": overhead, "attempts": times},
    )


if __name__ == "__main__":
    main()
