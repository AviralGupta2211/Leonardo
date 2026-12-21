"""Reopen all delivered Interval projects without rendering. Run before rescoring.

    export PYTHONPATH=src
    R=output/delivery/studio1
    python -m experiments.studio_audit "$R" "$R-audits" --blender "${BLENDER:-blender}"
    python -m experiments.studio_record "$R" "$R-reviewed.json" --audits "$R-audits"

Use the original Blender 4.5 executable and a fresh audit directory. Each worker
reads the delivered stage, checks the evaluated train, records all 96 poses and
reprojects support. Its wait4 clock is separate from the existing delivery clock.
"""

import argparse
import os
import subprocess
from pathlib import Path

from . import paper_series, studio_record, studio_reopen, studio_run
from .forge_design import read_hashed
from .halo_run import write
from .lathe_schema import require


def audit(root, output, blender, routes):
    require(
        routes and len(routes) == len(set(routes)) and set(routes) <= set(studio_run.ROUTES),
        "Expected distinct Studio routes",
    )
    root = root.resolve(strict=True)
    output = output.resolve()
    require(not output.is_relative_to(root), "Use an audit folder outside the measured tree")
    output.mkdir(parents=True)
    rows = []
    for shot in studio_run.SHOTS:
        for route in routes:
            name = f"{route}-{shot}"
            arm, dest = root / name, output / name
            movie, row, _ = studio_record.inspect(arm, shot, route)
            rows.append(row)
            studio_record.check_independent(rows)
            dest.mkdir()
            report = dest / "report.json"
            command = [
                blender,
                "-b",
                "--factory-startup",
                "--disable-autoexec",
                arm / "stage/interval.blend",
                "--python-exit-code",
                "1",
                "-P",
                Path(studio_reopen.__file__).resolve(),
                "--",
                arm,
                report,
            ]
            with (dest / "blender.log").open("x+b") as log:
                timing = paper_series._timed(command, subprocess.DEVNULL, log, log)
            data, sha = read_hashed(report)
            motion = studio_record.validate_audit(arm, movie, row, data)
            studio_record.recheck(arm, row)
            write(
                dest / "receipt.json",
                {
                    **timing,
                    "delivery": row["clock"]["receipt"],
                    "report_sha256": sha,
                    "motion_sha256": motion,
                },
            )
            print(name, "verified 96 frames", timing["wall_s"], flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--blender", default=os.getenv("BLENDER", "blender"))
    parser.add_argument("--routes", nargs="+", choices=studio_run.ROUTES, default=studio_run.ROUTES)
    audit(**vars(parser.parse_args(argv)))


if __name__ == "__main__":
    main()
