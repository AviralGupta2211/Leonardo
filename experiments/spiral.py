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


def run(folder, cfg, *, watts=0.13, basis=False, blender=None, turned=False):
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
        or type(turned) is not bool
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
        if turned:
            settings["turned"] = True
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
        stage = "responses"
        validate_basis(folder, basis, row, settings)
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


def validate_basis(folder, enabled, row, settings):
    recorded = row["render"]["basis"]
    if not enabled:
        if recorded is not None or (folder / "basis").exists():
            raise ValueError("Expected a full render")
        return
    files = read(folder / "checksums.json")
    paths = sorted((folder / "basis").glob("*.exr"))
    hashes = {p.relative_to(folder).as_posix(): sha(p) for p in paths}
    if (
        {p.name for p in paths} != {f"strip_{i:02}.exr" for i in range(7)}
        or any(p.is_symlink() or p.stat().st_size == 0 for p in paths)
        or not recorded
        or recorded["basis_count"] != 7
        or recorded["frame_count"] != 96
        or recorded["color_space"] != "Linear Rec.709"
        or recorded["width"] != settings["width"]
        or recorded["height"] != settings["width"] * 9 // 16
        or recorded["sigma"] != 0.82
        or recorded["energy"] != settings["watts"]
        or hashes != recorded["source_sha256"]
        or any(files.get(name) != digest for name, digest in hashes.items())
        or sum(p.stat().st_size for p in paths) != recorded["basis_bytes"]
    ):
        raise ValueError("Inconsistent strip responses")


def compare_runs(reference, candidate, out):
    from .shot_pair import measure

    return measure(
        reference,
        candidate,
        out,
        indicator="basis",
        witness="glint",
        detector=glint.inspect,
        moving=True,
        validate=validate_basis,
    )


def retained_power(skill):
    """Read only the scalar setting from a verified local repair directory."""
    from .strip_tune import verify

    saved = read(skill / "skill.json")
    report = read(skill / "tuning.json")
    repaired = skill / "repair"
    row, settings, cfg, _, _ = verify(repaired)
    expected = {
        "operation": "set_strip_power",
        "scope": "spiral",
        "watts": settings["watts"],
        "source": report["original"],
        "evidence": sha(repaired / "summary.json"),
        "measured_assets": cfg.assets,
    }
    if (
        row["status"] != "technical_pass"
        or report["status"] != "technical_pass"
        or report["selected"] != "repair"
        or report["repair"] != expected["evidence"]
        or report["proposed_watts"] != expected["watts"]
        or saved != expected
    ):
        raise ValueError("Saved strip setting disagrees with the verified repair")
    return expected["watts"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--device", choices=("CPU", "METAL"), default="CPU")
    parser.add_argument("--assets", choices=("procedural", "hybrid"), default="procedural")
    parser.add_argument("--width", type=int, choices=(640, 1280), default=640)
    parser.add_argument("--samples", type=int, default=12)
    parser.add_argument("--turned", action="store_true")
    power = parser.add_mutually_exclusive_group()
    power.add_argument("--skill", type=Path, help="Local strip_tune output folder")
    power.add_argument("--watts", type=float, default=0.13)
    parser.add_argument("--blender")
    parser.add_argument("--basis", action="store_true")
    args = parser.parse_args()
    started = time.perf_counter()
    watts = retained_power(args.skill) if args.skill else args.watts
    setup = time.perf_counter() - started
    result = run(
        args.out,
        Settings(args.width, 96, args.samples, args.device, args.assets),
        blender=args.blender,
        basis=args.basis,
        watts=watts,
        turned=args.turned,
    )
    if args.skill:
        write(
            args.out / "transfer.json",
            {
                "setup_s": setup,
                "skill": sha(args.skill / "skill.json"),
                "watts": watts,
                "total_s": time.perf_counter() - started,
            },
        )
    print(result)
    raise SystemExit(4 if result["status"] == "technical_pass" else 3)
