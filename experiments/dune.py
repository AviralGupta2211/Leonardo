"""Render the retired n2 dune brief and check the still camera and gust."""

import argparse
import time
from dataclasses import asdict
from pathlib import Path

from leonardo.blender.runner import locate_blender
from leonardo.evaluation import inspect_render
from leonardo.studio import images, sand_check
from leonardo.studio.runtime import HERE, Settings, cpu, launch, movie, read, sha, write

from .studio_evidence import verify_movie


def run(folder, cfg, blender=None):
    start, clock = time.perf_counter(), cpu()
    cfg.check()
    if cfg.frames != 96 or cfg.assets != "procedural" or cfg.reuse or cfg.framing != 1:
        raise ValueError("Expected an unmodified 96-frame procedural configuration")
    folder = folder.resolve()
    folder.mkdir(parents=True)
    row = {"status": "error", "creative_acceptance": "incomplete", "human_edits_inside_loop": 0}
    stage = "setup"
    try:
        brief = read(Path(__file__).resolve().parents[1] / "evidence/11-drafts/third.json")["n2"]
        write(folder / "settings.json", dict(asdict(cfg), brief=brief))
        fresh = [locate_blender(blender), "--background", "--factory-startup", "--disable-autoexec"]
        worker = ["--python-exit-code", "1", "--python", str(HERE / "dune_film.py"), "--"]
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
        pixels = images.observe(frames, 96, size, moving=False)
        air = sand_check.inspect(frames)
        write(folder / "pixels.json", pixels)
        write(folder / "air.json", air)
        stage = "movie"
        movie(folder)
        row["movie"] = verify_movie(folder / "preview.mp4", cfg)
        files = sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix != ".log")
        write(folder / "checksums.json", {str(p.relative_to(folder)): sha(p) for p in files})
        passed = pixels["passed"] and air["status"] == "pass"
        row.update(
            project=identity,
            manifest=sha(folder / "checksums.json"),
            defects=pixels["defects"],
            air=air["status"],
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
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--samples", type=int, default=8)
    parser.add_argument("--blender")
    args = parser.parse_args()
    result = run(args.out, Settings(args.width, 96, args.samples, args.device), args.blender)
    print(result)
    raise SystemExit(4 if result["status"] == "technical_pass" else 3)
