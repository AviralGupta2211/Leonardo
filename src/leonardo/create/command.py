"""Command line for building a shot from an open brief."""

from __future__ import annotations

import json
from pathlib import Path

from .loop import CommandAuthor, FileAuthor, Job, Waiting, advance, film, reopen, start


def register(subparsers):
    p = subparsers.add_parser("create", help="Build a checked, editable shot from any brief")
    p.add_argument("out", type=Path, help="Job folder. Run again with only this to continue")
    p.add_argument("--brief", help="What the shot should show. Needed for a new job")
    p.add_argument("--author", help="Command that reads a prompt on stdin and prints an answer")
    p.add_argument("--seconds", type=float, default=4.0)
    p.add_argument("--fps", type=int, default=24)
    p.add_argument("--seed", type=int, default=41)
    p.add_argument("--takes", type=int, default=4, help="Most scene programs to try")
    p.add_argument(
        "--looks", type=int, help="Reviews of test frames. Default 1, or 0 with --author"
    )
    p.add_argument("--device", choices=["CPU", "METAL", "OPTIX", "CUDA", "HIP"], default="CPU")
    p.add_argument("--blender")
    p.add_argument("--film", metavar="WIDTHxHEIGHT", help="Also render every frame at this size")
    p.add_argument("--samples", type=int, default=32, help="Samples for --film")
    p.set_defaults(func=run)


def run(args):
    if args.brief:
        looks = args.looks if args.looks is not None else (0 if args.author else 1)
        job = Job(
            args.brief, args.seconds, args.fps, args.seed, args.takes, looks, device=args.device
        )
        start(args.out, job)
    else:
        reopen(args.out)
    author = CommandAuthor(args.author) if args.author else FileAuthor()
    try:
        result = advance(args.out, author, blender=args.blender)
    except Waiting as need:
        print(json.dumps({"status": "waiting", "read": str(need.request), "write": str(need.path)}))
        return 4
    print(json.dumps(result, indent=2))
    if args.film and result["project"]:
        width, height = (int(v) for v in args.film.lower().split("x"))
        print(json.dumps(film(args.out, width=width, height=height, samples=args.samples,
                              blender=args.blender)))  # fmt: skip
    return 0 if result["status"] == "checked" else 3
