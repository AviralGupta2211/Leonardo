"""Recompute development comparisons from the private render folders."""

import argparse
import json
from pathlib import Path

from experiments import assembly_pilot, take_metrics
from experiments.meridian import N
from experiments.meridian_run import digest, frame_digest, summarize

ASSEMBLIES = ("case", "case-edit", "other", "other-edit")
CANDIDATES = {"dolly-4": (4, 37, False), "alt-12": (12, 193, False), "gpu-12": (12, 37, True)}


def read(path):
    return json.loads(path.read_text())


def verify_receipt(root, folder, project, *, probe=False):
    path = root / folder
    data = read(path / "receipt.json")
    meta = read(path / "render.json")
    for key, value in summarize(meta, data["process_wall_s"]).items():
        if data[key] != value:
            raise ValueError(f"Invalid timing {folder} {key}")
    if data["project_sha256"] != digest(root / project / "shot.blend"):
        raise ValueError(f"Project mismatch for {folder}")
    if any(data[k] != v for k, v in meta.items() if k != "times"):
        raise ValueError(f"Metadata mismatch for {folder}")
    if data["height"] != 360 or data["probe"] != probe or data["moving"] != (project != "still"):
        raise ValueError(f"Invalid setup for {folder}")
    config = CANDIDATES.get(folder, (8 if project in ASSEMBLIES else 12, 37, False))
    if (data["samples"], data["seed"], meta.get("gpu_denoise_requested")) != config:
        raise ValueError(f"Configuration mismatch for {folder}")
    if data.get("frames_digest") != frame_digest(path, meta["times"]):
        raise ValueError(f"Frame digest mismatch for {folder}")
    size = sum((path / f"frame_{i:04d}.png").stat().st_size for i, _ in meta["times"])
    if data["frame_bytes"] != size:
        raise ValueError(f"Byte count mismatch for {folder}")
    return data


def verify_audit(root, name, audit, receipt):
    if audit.get("project_sha256") != receipt["project_sha256"] or audit.get(
        "plan_sha256"
    ) != digest(root / f"{name}.json"):
        raise ValueError(f"Stale assembly audit for {name}")


def report(root):
    project = "dolly"
    ref = "dolly-12"
    renders = {ref: verify_receipt(root, ref, project)}
    comparisons = {}
    for name in CANDIDATES:
        record = renders[name] = verify_receipt(root, name, project)
        if any(record[k] != renders[ref][k] for k in ("blender", "device", "project_sha256")):
            raise ValueError("Different reference conditions")
        data = take_metrics.compare(root / ref, root / name)
        rows = data.pop("frame_metrics")
        data["frames_below_block_floor"] = sum(
            row["min_block_ssim"] < data["thresholds"]["min_ssim"] for row in rows
        )
        data["raw_wall_ratio"] = renders[ref]["process_wall_s"] / record["process_wall_s"]
        comparisons[name] = data
    renders["fixed-probe"] = verify_receipt(root, "fixed-probe", "still", probe=True)
    audits = {}
    for name in ASSEMBLIES:
        plan = read(root / f"{name}.json")
        expected = assembly_pilot.scene(name.split("-")[0], name.endswith("-edit"))
        if plan != expected:
            raise ValueError(f"Stale plan for {name}")
        audit = read(root / f"{name}-audit.json")
        if audit["passed"] and (
            audit["frames_checked"] != N
            or audit["materials"] != {p["id"]: [p["finish"]] for p in plan["parts"]}
        ):
            raise ValueError(f"Invalid audit or material assignment for {name}")
        audits[name] = audit
        renders[name] = verify_receipt(root, name + "-probe", name, probe=True)
        verify_audit(root, name, audit, renders[name])
    return {
        "scope": "development only, cache state unmeasured, no end-to-end or final score",
        "renders": renders,
        "comparisons": comparisons,
        "assemblies": audits,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    print(json.dumps(report(parser.parse_args().root), allow_nan=False, indent=2))
