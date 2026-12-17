"""An experimental procedural ball and fabric draft with independent verification."""

import argparse
import json
import re
import time
from dataclasses import asdict
from pathlib import Path

from ..blender.runner import locate_blender
from ..evaluation import inspect_render
from .flex import solve
from .images import observe
from .runtime import HERE, Settings, cpu, launch, movie, preserve, proposal, read, sha, write


def compile_drop(brief):
    if not isinstance(brief, str) or not 0 < len(brief) <= 4096:
        raise ValueError("Expected a short drop brief")
    words = set(re.findall("[a-z]+", brief.lower()))
    if not (
        words.intersection({"cloth", "fabric", "trampoline", "membrane"})
        and "ball" in words
        and words.intersection({"drop", "bounce", "bounces", "fall", "falls", "bouncing"})
    ):
        raise ValueError("Specify a ball dropping or bouncing on fabric")
    if words.intersection(
        {
            "two",
            "three",
            "multiple",
            "balls",
            "pan",
            "orbit",
            "track",
            "roll",
            "rolling",
            "not",
            "never",
        }
    ):
        raise ValueError("This study supports one vertical drop with a static camera")
    return {
        "brief": brief,
        "subject": "elastic_support",
        "ball": "yellow rubber",
        "sheet": "blue textile",
        "frame": "wood",
        "camera": "locked",
        "light_from": "left" if "left" in words and "right" not in words else "right",
        "fps": 24,
        "frames": 96,
        "status": "partial",
        "review": [
            "Fixed colors, scale, framing and response. Review any additional direction in the original text."
        ],
    }


def execute(path, plan, cfg, solution, exe):
    start, process = time.perf_counter(), cpu()
    path.mkdir()
    write(path / "settings.json", asdict(cfg))
    write(path / "plan.json", plan)
    write(path / "solution.json", solution)
    fresh = [exe, "--background", "--factory-startup", "--disable-autoexec"]
    script = ["--python-exit-code", "1", "--python"]
    launch([*fresh, *script, str(HERE / "soft_film.py"), "--", str(path)], path / "render.log")
    project = path / "shot.blend"
    identity = sha(project)
    size = cfg.width, cfg.width * 9 // 16
    if not inspect_render(path, cfg.frames, size=size, blend_name="shot.blend").passed:
        raise ValueError("Incomplete rendered output")
    launch(
        [
            *fresh,
            str(project),
            *script,
            str(HERE / "flex_observer.py"),
            "--",
            str(path / "check.json"),
        ],
        path / "check.log",
    )
    physics = read(path / "check.json")
    if sha(project) != identity:
        raise ValueError("Source changed while reopening")
    pixels = observe(path / "frames", cfg.frames, size, True)
    defects = list(pixels["defects"])
    if physics.get("status") != "pass":
        defects.append("motion")
    margin = physics.get("measurements", {}).get("min_camera_margin")
    if margin is not None and margin < 0.015:
        defects.append("framing")
    write(path / "pixels.json", pixels)
    movie(path)
    files = sorted(p for p in path.rglob("*") if p.is_file() and p.suffix != ".log")
    write(path / "checksums.json", {str(f.relative_to(path)): sha(f) for f in files})
    return {
        "take": path.name,
        "project": identity,
        "evidence": sha(path / "checksums.json"),
        "settings": asdict(cfg),
        "render": read(path / "render.json"),
        "physics": physics["status"],
        "defects": defects,
        "p95": pixels["p95"],
        "margin": margin,
        "wall_s": time.perf_counter() - start,
        "cpu_s": cpu() - process,
    }


def run(brief, out, cfg, *, repairs=1, blender=None):
    start, process = time.perf_counter(), cpu()
    plan = compile_drop(brief)
    cfg.check()
    if (
        cfg.frames != 96
        or cfg.assets != "procedural"
        or cfg.reuse
        or type(repairs) is not int
        or repairs not in (0, 1, 2)
    ):
        raise ValueError("Expected 96 procedural frames and at most two repairs")
    exe = locate_blender(blender)
    out = out.expanduser().resolve()
    out.mkdir(parents=True)
    report = {
        "status": "error",
        "plan": plan,
        "takes": [],
        "creative_acceptance": "incomplete",
        "selected": None,
        "human_edits_inside_loop": 0,
    }
    try:
        before = time.perf_counter()
        solution = solve()
        report["search_s"] = time.perf_counter() - before
        incumbent = None
        for i in range(repairs + 1):
            folder = out / f"take-{i:02}"
            row = execute(folder, plan, cfg, solution, exe)
            report["takes"].append(row)
            row["accepted"] = incumbent is None or set(row["defects"]) < set(incumbent["defects"])
            if not row["accepted"]:
                break
            incumbent = row
            report["selected"] = row["take"]
            if not row["defects"] or "motion" in row["defects"]:
                break
            new = proposal(cfg, row)
            if not new or new == cfg:
                break
            cfg = new
        for row in report["takes"]:
            preserve(out / row["take"], row)
        report["status"] = "unresolved" if incumbent["defects"] else "technical_pass"
    finally:
        report.update(total_s=time.perf_counter() - start, cpu_s=cpu() - process)
        write(out / "report.json", report)
    return report


def command(args):
    if args.plan_only:
        print(json.dumps(compile_drop(args.brief), indent=2))
        return 0
    if args.out is None:
        raise ValueError("Supply a fresh --out folder")
    report = run(
        args.brief,
        args.out,
        Settings(args.width, 96, args.samples, args.device, ev=args.ev),
        repairs=args.repairs,
        blender=args.blender,
    )
    print(json.dumps(report, indent=2))
    return 4 if report["status"] == "technical_pass" else 3


def add_command(commands):
    p = commands.add_parser("membrane", help="Experimental ball and fabric draft")
    p.add_argument("brief")
    p.add_argument("--plan-only", action="store_true")
    p.add_argument("--blender")
    p.add_argument("--device", choices=("CPU", "METAL"), default="CPU")
    p.add_argument("--width", type=int, default=640)
    p.add_argument("--samples", type=int, default=8)
    p.add_argument("--ev", type=float, default=0.0)
    p.add_argument("--out", type=Path)
    p.add_argument("--repairs", type=int, choices=range(3), default=1)
    p.set_defaults(func=command)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    add_command(parser.add_subparsers(required=True))
    raise SystemExit(command(parser.parse_args()))
