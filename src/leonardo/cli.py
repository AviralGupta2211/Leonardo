"""Command-line interface for Leonardo."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys

from . import __version__
from .backends.blender import BlenderBackend
from .blender.runner import BlenderNotFoundError, locate_blender
from .learning.skill_store import SkillExperiment, SkillStore
from .planner import BriefPlanner
from .schemas import ScenePlan


def _version(exe):
    if not exe:
        return "not found"
    try:
        result = subprocess.run(
            [exe, "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return (result.stdout or result.stderr).splitlines()[0]
    except (OSError, subprocess.SubprocessError, IndexError):
        return "found, version unavailable"


def doctor(args):
    try:
        blender = locate_blender(args.blender)
    except BlenderNotFoundError:
        blender = None
    ffmpeg = shutil.which("ffmpeg")
    print(
        json.dumps(
            {
                "leonardo_version": __version__,
                "python": sys.version.split()[0],
                "platform": sys.platform,
                "blender": _version(blender),
                "blender_path": blender,
                "ffmpeg": ffmpeg,
                "ffmpeg_available": bool(ffmpeg),
            },
            indent=2,
        )
    )
    return 0


def plan(args):
    scene_plan = BriefPlanner().plan(
        args.brief,
        width=args.width,
        height=args.height,
        fps=args.fps,
        duration=args.duration,
        samples=args.samples,
    )
    print(f"Saved scene plan: {scene_plan.save(args.out)}")
    print(
        f"Components: {len(scene_plan.components)} | "
        f"Duration: {scene_plan.render.duration_seconds}s"
    )
    return 0


def render(args):
    if bool(args.plan) == bool(args.brief):
        raise ValueError("Provide exactly one creative brief or --plan.")
    scene_plan = (
        ScenePlan.load(args.plan)
        if args.plan
        else BriefPlanner().plan(
            args.brief,
            width=args.width,
            height=args.height,
            fps=args.fps,
            duration=args.duration,
            samples=args.samples,
        )
    )
    result = BlenderBackend(args.blender).execute(scene_plan, args.out)
    print(json.dumps(result.metadata, indent=2))
    return 0


def run_improvement(args):
    from .benchmarks import challenge
    from .improve import improve

    plan = (
        ScenePlan.load(args.plan)
        if args.plan
        else challenge(args.case, args.width, args.frames, args.samples)
    )
    report = improve(
        plan,
        args.out,
        memory=args.memory,
        limit=args.limit,
        blender=args.blender,
        use_memory=not args.cold,
        learn=not args.frozen,
        batch=not args.serial,
    )
    print(
        json.dumps({k: report[k] for k in ("status", "selected", "remaining", "totals")}, indent=2)
    )
    return 0 if report["status"] == "passed" else 3


def parser():
    parser_instance = argparse.ArgumentParser(
        prog="leonardo",
        description="Leonardo autonomous graphics intelligence prototype",
    )
    parser_instance.add_argument(
        "--version",
        action="version",
        version=__version__,
    )
    subparsers = parser_instance.add_subparsers(dest="command", required=True)

    from .recut import command as recut
    from .studio import softshot
    from .studio.runtime import add_command

    recut.add_command(subparsers)
    softshot.add_command(subparsers)

    add_command(subparsers)
    doctor_parser = subparsers.add_parser("doctor")
    doctor_parser.add_argument("--blender")
    doctor_parser.set_defaults(func=doctor)

    def common(command_parser):
        command_parser.add_argument("--out", default="output/scene")
        command_parser.add_argument("--width", type=int, default=960)
        command_parser.add_argument("--height", type=int, default=540)
        command_parser.add_argument("--fps", type=int, default=24)
        command_parser.add_argument("--duration", type=float, default=4)
        command_parser.add_argument("--samples", type=int, default=24)

    plan_parser = subparsers.add_parser("plan")
    plan_parser.add_argument("brief")
    common(plan_parser)
    plan_parser.set_defaults(func=plan)

    render_parser = subparsers.add_parser("render")
    render_parser.add_argument("brief", nargs="?")
    render_parser.add_argument("--plan")
    common(render_parser)
    render_parser.add_argument("--blender")
    render_parser.set_defaults(func=render)

    loop = subparsers.add_parser("improve", help="Verify and repair a First Light mechanical shot")
    source = loop.add_mutually_exclusive_group()
    source.add_argument("--plan")
    source.add_argument(
        "--case",
        choices=["studio", "original", "reverse", "transfer", "uneven", "train", "jolt"],
        default="studio",
    )
    loop.add_argument("--out", required=True)
    loop.add_argument("--memory", help="SQLite database to persist and reuse repair parameters")
    loop.add_argument("--cold", action="store_true", help="Disable both recall and learning")
    loop.add_argument("--frozen", action="store_true", help="Recall without recording outcomes")
    loop.add_argument("--serial", action="store_true", help="Disable combined proposals")
    loop.add_argument("--width", type=int, default=640)
    loop.add_argument("--frames", type=int, default=24)
    loop.add_argument("--samples", type=int, default=8)
    loop.add_argument("--limit", type=int, default=6)
    loop.add_argument("--blender")
    loop.set_defaults(func=run_improvement)

    from .coordination import command as coordinate
    from .create import command

    coordinate.register(subparsers)
    command.register(subparsers)

    skill_parser = subparsers.add_parser("skill-record")
    skill_parser.add_argument("--db", default="output/skills.sqlite3")
    skill_parser.add_argument("--name", required=True)
    skill_parser.add_argument("--variant", required=True)
    skill_parser.add_argument("--quality", type=float, required=True)
    skill_parser.add_argument("--seconds", type=float, required=True)
    skill_parser.add_argument("--compute", type=float, default=0)
    skill_parser.add_argument("--notes", default="")

    def record(args):
        experiment_id = SkillStore(args.db).record(
            SkillExperiment(
                args.name,
                args.variant,
                args.quality,
                args.seconds,
                args.compute,
                args.notes,
            )
        )
        print(f"Recorded experiment {experiment_id}")
        return 0

    skill_parser.set_defaults(func=record)

    skills_parser = subparsers.add_parser("skills")
    skills_parser.add_argument("--db", default="output/skills.sqlite3")
    skills_parser.add_argument("--name")
    skills_parser.add_argument("--rank", action="store_true")

    def skills(args):
        store = SkillStore(args.db)
        rows = store.ranked(args.name) if args.rank and args.name else store.experiments(args.name)
        print(json.dumps(rows, indent=2))
        return 0

    skills_parser.set_defaults(func=skills)
    return parser_instance


def main():
    args = parser().parse_args()
    try:
        raise SystemExit(args.func(args))
    except (ValueError, RuntimeError, BlenderNotFoundError) as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(2)


if __name__ == "__main__":
    main()
