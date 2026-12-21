"""Build and verify a Forge pair, or check saved artifacts without running Blender.

python -m experiments.forge_design output/alloy/design NEW_ROOT --preset hero --blender PATH
python -m experiments.forge_design output/alloy/design ROOT --verify-existing

Builds save design/SHOT-receipt.json. Verification recomputes both checks, compares
any saved receipts and prints untimed JSON, including for pre-receipt pairs.
Stage, audit and extraction times include Blender startup and exit. Shot wall
time spans the plan copy through export validation, before pair readback.
"""

import argparse
import hashlib
import json
import math
import os
import subprocess
from pathlib import Path
from time import perf_counter

from leonardo.gear_check import inspect

from .alloy_extract import LAST, TRIANGLE, digest
from .forge_audit import read_plan
from .forge_stage import PRESETS, light_balance, motion
from .gear_clearance import certify
from .halo_run import write
from .lathe_schema import require, unique

HERE = Path(__file__).resolve().parent
SHOTS = {"original": "same", "edit": "opposite"}
STEPS = ("stage_s", "audit_s", "inspect_s", "certify_s", "extract_s")


def read_hashed(path):
    data = path.read_bytes()
    return json.loads(data, object_pairs_hook=unique), hashlib.sha256(data).hexdigest()


def validate_export(scene, triangles, blend_hash, plan, preset):
    require(scene["project"] == blend_hash, "Wrong exported project")
    require(scene["triangles"] == digest(triangles), "Wrong triangle hash")
    objects = scene["objects"]
    count = 0
    for obj in objects:
        require(obj["offset"] == count and obj["count"] > 0, "Invalid triangle range")
        count += obj["count"]
    require(
        1 <= len(objects) <= 256
        and count <= 2_000_000
        and triangles.stat().st_size == count * TRIANGLE.size,
        "Invalid geometry size",
    )
    width = (sum(w["teeth"] for w in plan["wheels"]) + 2) * plan["module"]
    require(len(scene["frames"]) == LAST, "Incomplete timeline")
    require(math.dist(scene["sky"], light_balance(preset)[0]) < 1e-5, "Wrong fill")
    for i, frame in enumerate(scene["frames"]):
        require(
            frame["frame"] == i + 1
            and len(frame["transforms"]) == len(objects)
            and len(frame["lights"]) == 4,
            "Invalid frame inventory",
        )
        eye = motion(i / (LAST - 1), width, preset)[0]
        require(math.dist(frame["camera"][:3], eye) < 1e-5, "Wrong camera preset")
    return count


def shot(root, name, payload, plan, preset, blender):
    design = root / "design"
    source = design / f"{name}.json"
    blend = design / f"{name}.blend"
    report = design / f"{name}-report.json"
    measured = report.with_suffix(".measured.json")
    export = root / f"export{name}"
    scene = export / "scene.json"
    triangles = export / "tri.bin"
    timing = {}

    def job(script, args, reopen=True):
        cmd = [blender, "-b", "--factory-startup", "--disable-autoexec"]
        if reopen:
            cmd.append(blend)
        cmd.extend(["--python-exit-code", "1", "-P", HERE / script, "--", *args])
        with (design / f"{name}-{script}.log").open("xb") as log:
            subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=True)

    def step(key, fn, *args):
        if blender is None:
            return fn(*args)
        start = perf_counter()
        result = fn(*args)
        timing[key] = perf_counter() - start
        return result

    if blender is not None:
        start = perf_counter()
        with source.open("xb") as stream:
            stream.write(payload)
        step("stage_s", job, "forge_stage.py", [source, blend, preset], False)
        step("audit_s", job, "forge_audit.py", [source, report])

    require(source.read_bytes() == payload, f"Changed {name} plan")
    audit, audit_hash = read_hashed(report)
    observed, measured_hash = read_hashed(measured)
    require(
        audit["passed"] is True
        and audit["failures"] == []
        and audit["blender"][:2] == [4, 5]
        and audit["frames_checked"] == LAST
        and audit["plan_sha256"] == hashlib.sha256(payload).hexdigest()
        and audit["blend_sha256"] == digest(blend)
        and audit["measured_sha256"] == measured_hash,
        f"Inconsistent {name} audit",
    )
    require(observed["goal"] == plan["goal"], "Wrong measured goal")
    geometry = step("inspect_s", inspect, observed)
    require(geometry["passed"] is True, f"{name} inspection failed: {geometry.get('failures')}")
    clearance = step("certify_s", certify, observed)
    require(clearance["passed"] is True, f"{name} clearance failed")
    if blender is not None:
        step("extract_s", job, "alloy_extract.py", [export])
    data, scene_hash = read_hashed(scene)
    count = validate_export(data, triangles, audit["blend_sha256"], plan, preset)
    hashes = {
        source: audit["plan_sha256"],
        blend: audit["blend_sha256"],
        report: audit_hash,
        measured: audit["measured_sha256"],
        scene: scene_hash,
        triangles: data["triangles"],
    }
    result = {
        "shot": name,
        "preset": preset,
        "blender": audit["blender"],
        "sha256": {str(path.relative_to(root)): value for path, value in hashes.items()},
        "frames_checked": audit["frames_checked"],
        "triangles": count,
        "geometry": geometry,
        "clearance": clearance,
    }
    if blender is not None:
        timing["wall_s"] = perf_counter() - start
        result["timing"] = timing
    return result


def check_receipt(path, result):
    saved, _ = read_hashed(path)
    timing = saved.get("timing", {})
    require(
        set(timing) == {*STEPS, "wall_s"}
        and all(type(t) in (float, int) and 0 < t < math.inf for t in timing.values())
        and sum(timing[k] for k in STEPS) <= timing["wall_s"],
        "Invalid timing",
    )
    if "timing" not in result:
        del saved["timing"]
    require(
        json.dumps(saved, sort_keys=True) == json.dumps(result, sort_keys=True),
        f"Receipt mismatch: {path}",
    )


def run(plans, root, preset="hero", blender=None):
    root = root.resolve()
    require(preset in PRESETS, "Unknown preset")
    sources = {name: plans / f"{name}.json" for name in SHOTS}
    payloads = {name: path.read_bytes() for name, path in sources.items()}
    inputs = {name: read_plan(data) for name, data in payloads.items()}
    for name, direction in SHOTS.items():
        require(inputs[name]["goal"]["direction"] == direction, f"Wrong {name} plan")
    design = root / "design"
    receipts = {name: design / f"{name}-receipt.json" for name in SHOTS}
    if blender is not None:
        for name in SHOTS:
            require(not os.path.lexists(root / f"export{name}"), "Expected fresh exports")
        design.mkdir(parents=True)
    results = {}
    for name in SHOTS:
        result = shot(root, name, payloads[name], inputs[name], preset, blender)
        if blender is not None:
            write(receipts[name], result)
        results[name] = result
    # Recheck both shots after the edit, including the original's saved inputs.
    recorded = blender is not None or any(os.path.lexists(p) for p in receipts.values())
    for name, result in results.items():
        require(sources[name].read_bytes() == payloads[name], "Input changed")
        for file, expected in result["sha256"].items():
            require(digest(root / file) == expected, f"Changed {file}")
        if recorded:
            check_receipt(receipts[name], result)
    return results


def main(argv=None):
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("plans", type=Path)
    p.add_argument("root", type=Path)
    p.add_argument("--preset", choices=PRESETS, default="hero")
    p.add_argument("--blender", default=os.getenv("BLENDER", "blender"))
    p.add_argument("--verify-existing", action="store_true")
    args = p.parse_args(argv)
    rows = run(args.plans, args.root, args.preset, None if args.verify_existing else args.blender)
    print(json.dumps(rows, allow_nan=False))


if __name__ == "__main__":
    main()
