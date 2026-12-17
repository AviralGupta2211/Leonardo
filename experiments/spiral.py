"""Render the retired soap brief under a seven-strip reflection sweep."""

import argparse
import math
import time
from dataclasses import asdict
from pathlib import Path

from leonardo.blender.runner import locate_blender
from leonardo.evaluation import inspect_render
from leonardo.studio import glint, images
from leonardo.studio.runtime import HERE, Settings, cpu, launch, movie, read, sha, write

from .studio_evidence import verify_movie


def run(folder, cfg, *, watts=0.13, basis=False, blender=None):
    start, clock = time.perf_counter(), cpu()
    cfg.check()
    if (
        cfg.frames != 96
        or cfg.width not in (640, 1280)
        or cfg.reuse
        or cfg.framing != 1
        or not math.isfinite(watts)
        or not 0.0001 <= watts <= 3
        or type(basis) is not bool
    ):
        raise ValueError(
            "Expected a 96-frame 640 or 1280 study and finite positive lamp power up to 3 W"
        )
    folder = folder.resolve()
    folder.mkdir(parents=True)
    row = {"status": "error", "creative_acceptance": "incomplete", "human_edits_inside_loop": 0}
    stage = "setup"
    try:
        brief = read(Path(__file__).resolve().parents[1] / "evidence/11-drafts/third.json")["p2"]
        settings = dict(asdict(cfg), brief=brief, basis=basis, watts=watts)
        if cfg.assets == "hybrid":
            settings["wood_sha256"] = sha(HERE / "resources/wood.jpg")
        write(folder / "settings.json", settings)
        fresh = [locate_blender(blender), "--background", "--factory-startup", "--disable-autoexec"]
        worker = ["--python-exit-code", "1", "--python", str(HERE / "tin_film.py"), "--"]
        stage = "render"
        launch([*fresh, *worker, "render", str(folder)], folder / "render.log")
        project = folder / "shot.blend"
        identity = sha(project)
        size = cfg.width, cfg.width * 9 // 16
        row["render"] = read(folder / "render.json")
        if not inspect_render(folder, 96, size=size, blend_name="shot.blend").passed:
            raise ValueError("Incomplete project or sequence")
        stage = "reopen"
        launch([*fresh, str(project), *worker, "check", str(folder)], folder / "check.log")
        if sha(project) != identity or read(folder / "check.json")["status"] != "pass":
            raise ValueError("Reopen failed")
        stage = "pixels"
        frames = folder / "frames"
        pixels = images.observe(frames, 96, size, moving=True)
        local = glint.inspect(frames)
        write(folder / "pixels.json", pixels)
        write(folder / "glint.json", local)
        stage = "movie"
        movie(folder)
        row["movie"] = verify_movie(folder / "preview.mp4", cfg)
        files = sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix != ".log")
        write(folder / "checksums.json", {str(p.relative_to(folder)): sha(p) for p in files})
        passed = pixels["passed"] and local["status"] == "pass"
        row.update(
            project=identity,
            manifest=sha(folder / "checksums.json"),
            defects=pixels["defects"],
            glint=local["status"],
            status="technical_pass" if passed else "unresolved",
        )
    except Exception as exc:
        row.update(error=type(exc).__name__, failed_stage=stage)
        raise
    finally:
        row.update(total_s=time.perf_counter() - start, cpu_s=cpu() - clock)
        write(folder / "summary.json", row)
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--device", choices=("CPU", "METAL"), default="CPU")
    parser.add_argument("--assets", choices=("procedural", "hybrid"), default="procedural")
    parser.add_argument("--width", type=int, choices=(640, 1280), default=640)
    parser.add_argument("--samples", type=int, default=12)
    parser.add_argument("--watts", type=float, default=0.13)
    parser.add_argument("--blender")
    parser.add_argument("--basis", action="store_true")
    args = parser.parse_args()
    result = run(
        args.out,
        Settings(args.width, 96, args.samples, args.device, args.assets),
        blender=args.blender,
        basis=args.basis,
        watts=args.watts,
    )
    print(result)
    raise SystemExit(4 if result["status"] == "technical_pass" else 3)
