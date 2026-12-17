"""Measure preserved partial drafts without interpreting a render as acceptance."""

import argparse
import hashlib
import json
import time
from pathlib import Path

from leonardo.studio import contacts, spatial
from leonardo.studio.draft import compile_brief
from leonardo.studio.runtime import Settings, cpu, preserve, read, run, write


def inspect(plan, geometry):
    if plan["family"] != "kinetic":
        return None
    effects = plan.get("effects", {})
    specialized = effects.get("hook") or effects.get("settle")
    return (spatial if specialized else contacts).audit(plan, geometry)


def trial(path, brief, cfg, *, repairs=0, runner=run):
    start, process = time.perf_counter(), cpu()
    result = {
        "brief": brief,
        "status": "unsupported",
        "creative_acceptance": "incomplete",
        "human_edits_inside_loop": 0,
    }
    try:
        draft = compile_brief(brief)
        result.update(status="error", draft=draft, planning_s=time.perf_counter() - start)
        report = runner(draft["plan"], path, cfg, repairs=repairs, draft=draft)
        take = next(t for t in report["takes"] if t["take"] == report["selected"])
        folder = path / take["take"]
        preserve(folder, take)
        geometry = read(folder / "geometry.json")
        audit = inspect(draft["plan"], geometry)
        result.update(
            status=report["status"],
            selected=take["take"],
            defects=take["defects"],
            geometry_pass=geometry["passed"],
            physics=audit,
            project=take["project"],
            checksums=take["evidence"],
            attempts=len(report["takes"]),
            render_s=sum(t["render"]["render_s"] for t in report["takes"]),
        )
    except ValueError as err:
        if result["status"] == "unsupported":
            result["reason"] = str(err)
        else:
            result["error"] = type(err).__name__
    except (RuntimeError, KeyError, OSError, StopIteration) as err:
        result.update(status="error", error=type(err).__name__)
    result.update(wall_s=time.perf_counter() - start, cpu_s=cpu() - process)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--briefs", type=Path, required=True)
    p.add_argument("--width", type=int, default=640)
    p.add_argument("--frames", type=int, default=12)
    p.add_argument("--samples", type=int, default=8)
    p.add_argument("--repairs", type=int, choices=range(5), default=0)
    p.add_argument("--device", choices=["CPU", "METAL"], default="CPU")
    p.add_argument(
        "--modes", nargs="+", choices=["procedural", "hybrid"], default=["procedural", "hybrid"]
    )
    args = p.parse_args()
    contents = args.briefs.read_bytes()
    briefs = json.loads(contents)
    if (
        not isinstance(briefs, dict)
        or not briefs
        or any(not k.isascii() or not k.isalnum() or type(v) is not str for k, v in briefs.items())
    ):
        raise ValueError("Expected an object of brief labels and text")
    if len(set(args.modes)) != len(args.modes):
        raise ValueError("Duplicate asset mode")
    args.out.mkdir(parents=True)
    start, process = time.perf_counter(), cpu()
    jobs = {}
    for name, brief in briefs.items():
        for mode in args.modes:
            key = f"{name}-{mode}"
            print(key, flush=True)
            cfg = Settings(args.width, args.frames, args.samples, args.device, mode)
            cfg.check()
            result = trial(args.out / key, brief, cfg, repairs=args.repairs)
            write(args.out / (key + ".json"), result)
            jobs[key] = result
    write(
        args.out / "summary.json",
        {
            "input_sha256": hashlib.sha256(contents).hexdigest(),
            "width": args.width,
            "frames": args.frames,
            "samples": args.samples,
            "repairs": args.repairs,
            "device": args.device,
            "jobs": jobs,
            "accepted": 0,
            "total_s": time.perf_counter() - start,
            "cpu_s": cpu() - process,
        },
    )


if __name__ == "__main__":
    main()
