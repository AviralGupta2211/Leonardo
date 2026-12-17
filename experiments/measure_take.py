"""Time one fresh Studio command, including planning, startup, retries and shutdown.

Run serially. os.times includes wrapper and waited child user + system CPU, so
unrelated concurrent work in this process would contaminate the measurement.
The selected take's independent contact audit runs after the timing interval.
"""

import json
import math
import os
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path

from leonardo.studio import motion
from leonardo.studio.language import interpret, validate
from leonardo.studio.runtime import Settings


def _run(argv):
    with subprocess.Popen(
        argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    ) as child:
        if not hasattr(os, "wait4") or sys.platform not in ("darwin", "linux"):
            return child.wait(), None
        _, status, usage = os.wait4(child.pid, 0)
        # wait4 reaped the process. Tell Popen so it won't wait for it again.
        child.returncode = os.waitstatus_to_exitcode(status)
        unit = 1 if sys.platform == "darwin" else 1024
        return child.returncode, usage.ru_maxrss * unit


def _collect(out, record):
    report = json.loads((out / "report.json").read_text())
    plan = validate(report["plan"])
    # The original brief, raw device names, logs and diagnostics stay local.
    record["plan"] = {k: v for k, v in plan.items() if k != "brief"}
    takes = report["takes"]
    costs = [take["render"]["render_s"] for take in takes]
    if any(type(s) not in (float, int) or not math.isfinite(s) or s < 0 for s in costs):
        raise ValueError("Invalid render cost")
    record["render_s"] = math.fsum(costs)
    record["take_count"] = len(takes)
    if report["status"] == "error":
        # Rendering can succeed before the observer or encoder fails. Keep
        # the measured subtotal even if the next attempted cost is unknown.
        record["known_render_s"] = record["render_s"]
        record["render_s"] = None
        partial = out / f"take-{len(takes):02}"
        if partial.is_dir():
            record["take_count"] += 1
            cost = json.loads((partial / "render.json").read_text())["render_s"]
            if type(cost) in (float, int) and math.isfinite(cost) and cost > 0:
                record["render_s"] = record["known_render_s"] = math.fsum([*costs, cost])
        return

    selected = report["selected"]
    if any(t["take"] != f"take-{i:02}" for i, t in enumerate(takes)):
        raise ValueError("Invalid take names")
    take = {t["take"]: t for t in takes}[selected]
    cfg = Settings(**take["settings"])
    cfg.check()
    defects = take["defects"]
    if not isinstance(defects, list) or not set(defects) <= {
        "blank",
        "dark",
        "bright",
        "temporal",
        "frozen",
        "framing",
    }:
        raise ValueError("Invalid defects")
    record.update(selected=selected, settings=asdict(cfg), defects=defects)

    if plan["family"] == "kinetic":
        start = time.perf_counter()
        geometry = json.loads((out / selected / "geometry.json").read_text())
        physics = motion.audit(plan, geometry)
        record["audit_s"] = time.perf_counter() - start
        json.dumps(physics, allow_nan=False)
        record["physics"] = physics

    passed = not defects
    draft = "draft" in report
    if draft:
        if report.get("creative_acceptance") != "incomplete" or report["draft"]["plan"] != plan:
            raise ValueError("Inconsistent draft record")
        record["creative_acceptance"] = "incomplete"
    expected = "technical_pass" if passed else "unresolved"
    if (
        record["returncode"] == ((4 if draft else 0) if passed else 3)
        and report["status"] == expected
        and take["technical_pass"] is passed
    ):
        record["status"] = expected


def measure(
    out: Path,
    brief: str,
    *,
    assets: str,
    device: str,
    frames: int,
    width: int,
    samples: int,
    repairs: int = 0,
    extra: tuple[str, ...] = (),
) -> dict:
    """Return a portable study record. Only Studio writes inside out.

    render_s sums completed renders including rejected repairs. status describes
    Studio's result. physics reports the separate audit, including inconclusive
    findings. RSS is the OS-reported high-water mark for the waited PID
    (bytes on Darwin, KiB converted to bytes on Linux). It cannot measure
    simultaneous memory across the process tree.
    """
    start = time.perf_counter()
    cpu = sum(os.times()[:4])
    record = {
        "status": "error",
        "selected": None,
        "returncode": None,
        "human_edits_inside_loop": 0,
        "human_intervention_s": 0,
        "peak_rss_bytes": None,
        "peak_rss_scope": "wait4 ru_maxrss of the Studio child, including OS-accounted descendants",
        "settings": None,
        "repairs": repairs,
        "plan": None,
        "defects": None,
        "render_s": None,
        "take_count": 0,
        "physics": None,
        "audit_s": None,
    }
    try:
        out = out.expanduser()
        if out.exists() or out.is_symlink():
            return record  # Never attribute a stale report to a new command.
        out.parent.mkdir(parents=True, exist_ok=True)
        if assets in ("hybrid", "procedural") and device in ("CPU", "METAL"):
            record["settings"] = asdict(Settings(width, frames, samples, device, assets))
        argv = [
            sys.executable,
            "-c",
            "import sys; from leonardo.cli import main; sys.exit(main())",
            "studio",
            *extra,
            "--out",
            str(out),
            "--assets",
            assets,
            "--device",
            device,
            "--frames",
            str(frames),
            "--width",
            str(width),
            "--samples",
            str(samples),
            "--repairs",
            str(repairs),
            "--",
            brief,
        ]
        record["returncode"], record["peak_rss_bytes"] = _run(argv)
    except (OSError, ValueError, subprocess.SubprocessError):
        return record
    finally:
        record["wall_s"] = time.perf_counter() - start
        record["cpu_s"] = sum(os.times()[:4]) - cpu

    try:
        _collect(out, record)
    except FileNotFoundError:
        # Exit 2 also covers setup failures. Recheck only the deterministic
        # language rejection, outside the interval, without exporting stderr.
        if record["returncode"] == 2 and not out.exists():
            try:
                if "--draft" in extra:
                    from leonardo.studio.draft import compile_brief

                    compile_brief(brief)
                elif "--directed" in extra:
                    from leonardo.studio.intent import parse

                    validate(parse(brief, strict=True))
                else:
                    interpret(brief)
            except ValueError:
                record["status"] = "unsupported"
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError):
        pass  # Keep the independent timings even for a damaged or partial report.
    return record
