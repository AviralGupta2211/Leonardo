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


def audit_trace(folder, expected_reuse):
    seen = read(folder / "check.json")
    traced = read(folder / "render.json")["traced"]
    needed = [1] + seen["visible"] if expected_reuse else list(range(1, 97))
    if traced != needed or seen["status"] != "pass":
        raise ValueError("Render schedule disagrees with reopened scene")
    clear = sha(folder / "frames/frame_0001.png")
    for frame in range(1, 97):
        if frame not in traced and sha(folder / f"frames/frame_{frame:04}.png") != clear:
            raise ValueError("Untraced frame differs from clear image")


def run(folder, cfg, blender=None, *, reuse_clear=False, particles=False):
    start, clock = time.perf_counter(), cpu()
    cfg.check()
    if particles not in (False, True, "fine"):
        raise ValueError("Expected a known particle treatment")
    if cfg.frames != 96 or cfg.assets != "procedural" or cfg.reuse or cfg.framing != 1:
        raise ValueError("Expected an unmodified 96-frame procedural configuration")
    folder = folder.resolve()
    folder.mkdir(parents=True)
    row = {"status": "error", "creative_acceptance": "incomplete", "human_edits_inside_loop": 0}
    stage = "setup"
    try:
        brief = read(Path(__file__).resolve().parents[1] / "evidence/11-drafts/third.json")["n2"]
        settings = dict(asdict(cfg), brief=brief, reuse_clear=reuse_clear)
        if particles:
            settings["particles"] = particles
        write(folder / "settings.json", settings)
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
        audit_trace(folder, reuse_clear)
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
        passed = (
            pixels["passed"]
            and air["status"] == "pass"
            and air["measurements"]["centroid_direction"] == "left"
        )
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


def compare_runs(reference, candidate, out):
    from .shot_pair import measure

    def validate(folder, enabled, row, settings):
        audit_trace(folder, enabled)
        air = read(folder / "air.json")
        if (
            row["status"] == "technical_pass"
            and air["measurements"].get("centroid_direction") != "left"
        ):
            raise ValueError("Leftward movement unconfirmed")

    return measure(
        reference,
        candidate,
        out,
        indicator="reuse_clear",
        witness="air",
        detector=sand_check.inspect,
        moving=False,
        validate=validate,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--device", choices=("CPU", "METAL"), default="CPU")
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--samples", type=int, default=8)
    parser.add_argument("--blender")
    parser.add_argument("--reuse-clear", action="store_true")
    particles = parser.add_mutually_exclusive_group()
    particles.add_argument("--particles", action="store_true")
    particles.add_argument("--fine-particles", dest="particles", action="store_const", const="fine")
    args = parser.parse_args()
    result = run(
        args.out,
        Settings(args.width, 96, args.samples, args.device),
        args.blender,
        reuse_clear=args.reuse_clear,
        particles=args.particles,
    )
    print(result)
    raise SystemExit(4 if result["status"] == "technical_pass" else 3)
