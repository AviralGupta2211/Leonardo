"""Generate, inspect, deliberately misalign and repair on distinct Blender copies."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from time import perf_counter

from experiments.gear_clearance import certify
from leonardo.gear_check import inspect
from leonardo.transmission import design, inject, options, rephase

HERE = Path(__file__).resolve().parent
REQUESTS = HERE / "transmission/requests.json"


def save(path, record):
    data = json.dumps(record, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()
    with path.open("xb") as out:
        out.write(data + b"\n")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def repair(detected, authored):
    # A detection alone cannot authorize a topology or motion change.
    diagnosis = inspect(detected)
    if set(diagnosis["failures"]) != {"phase", "interference"}:
        raise ValueError("expected an observed phase slip and mesh interference")
    corrected = rephase(detected, inspect)
    result = json.loads(json.dumps(authored))
    result["wheels"][-1]["phase"] = corrected["wheels"][-1]["phase"]
    if not inspect(result)["passed"]:
        raise ValueError("unverified proposal")
    return result


def trial(out, blender, pilot=False):
    start = perf_counter()
    out.mkdir()
    requests = json.loads(REQUESTS.read_text())
    rows = {}
    plans = {}
    observed = {}

    def job(label, script, args, source=None):
        cmd = [blender, "-b", "--factory-startup", "--disable-autoexec"]
        if source is not None:
            cmd.append(source)
        cmd += ["--python-exit-code", "1", "--python", HERE / script, "--", *args]
        with (out / f"{label}.log").open("xb") as log:
            t = perf_counter()
            subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=True)
            return perf_counter() - t

    for key in ("original", "fault", "repair", "edit", "variation"):
        tick = perf_counter()
        parent = None
        if key == "fault":
            parent = "original"
            plan = inject(plans[parent])
        elif key == "repair":
            parent = "fault"
            plan = repair(observed[parent], plans[parent])
        else:
            plan = design(requests[key])
        plans[key] = plan
        row = {
            "plan_wall_s": perf_counter() - tick,
            "parent": parent,
            "counts": [w["teeth"] for w in plan["wheels"]],
            "alternatives": len(options(plan["goal"])),
        }
        src = out / f"{key}.json"
        save(src, plan)
        scene = out / f"{key}.blend"
        parent_path = out / f"{parent}.blend" if parent else None
        build_args = [src, scene] + (["--pilot"] if pilot else [])
        row["build_s"] = job("build-" + key, "gear_studio.py", build_args, parent_path)
        report = out / f"{key}-report.json"
        row["reopen_s"] = job("audit-" + key, "gear_reopen.py", [src, report], scene)
        audit = json.loads(report.read_text())
        measured = report.with_suffix(".measured.json")
        if (
            not audit["passed"]
            or audit["frames_checked"] != 96
            or audit["blend_sha256"] != digest(scene)
            or audit["plan_sha256"] != digest(src)
            or audit["measured_sha256"] != digest(measured)
        ):
            raise ValueError("inconsistent Blender audit")
        row["audit"] = audit
        observed[key] = json.loads(measured.read_text())
        tick = perf_counter()
        diagnosis = inspect(observed[key])
        row["geometry_s"] = perf_counter() - tick
        row["observed_geometry"] = diagnosis
        expected = {"phase", "interference"} if key == "fault" else set()
        if set(diagnosis["failures"]) != expected or diagnosis["passed"] != (not expected):
            save(out / f"{key}-unexpected.json", diagnosis)
            raise ValueError(f"unexpected diagnosis at {key}: {diagnosis['failures']}")
        tick = perf_counter()
        row["separation"] = certify(observed[key])
        row["separation_s"] = perf_counter() - tick
        if row["separation"]["passed"] != (not expected):
            save(out / f"{key}-gap.json", row["separation"])
            raise ValueError(f"unexpected clearance result at {key}")
        rows[key] = row
        if any(digest(out / f"{k}.blend") != v["audit"]["blend_sha256"] for k, v in rows.items()):
            raise ValueError("changed project")
    if plans["repair"] != plans["original"]:
        raise ValueError("phase repair changed other data")
    receipt = {
        "elapsed_s": perf_counter() - start,
        "requests_sha256": digest(REQUESTS),
        "all_inputs_preserved": True,
        "restored_plan": True,
        "projects": rows,
    }
    save(out / "trial.json", receipt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--blender", default="blender")
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    trial(args.dest.absolute(), args.blender, args.pilot)
