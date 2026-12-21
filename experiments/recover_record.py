"""Verify a reconstruction against the anonymous mesh and the independent original render."""

import argparse
import math
import subprocess
import sys
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

from . import take_metrics
from .finish_record import validate_times
from .finish_run import identities
from .halo_run import digest, write
from .lathe_record import SUBJECTS, durations, matches, read
from .lathe_run import check
from .lathe_schema import load, require
from .lumen_run import frames
from .recover_scene import assemble, check_motion, reject_tests
from .recover_space import align
from .recover_verify import verify


def geometry(root, source, name):
    prefix = root / (name + "-extract.json")
    original = source / (name + ".json")
    blend = source / (name + ".blend")
    data = read(prefix)
    early = read(root / (name + "-recovery.json"))
    final = read(root / (name + "-alignment.json"))
    audit = source / (name + "-audit.json")
    matches(
        read(audit),
        {
            "passed": True,
            "frames_checked": 96,
            "blend_sha256": digest(blend),
            "source_sha256": digest(original),
        },
    )
    matches(data, {"blend_sha256": digest(blend)})
    unique = len(data["meshes"])
    total = len(data["objects"])
    matches(
        early,
        {
            "extraction": digest(prefix),
            "design": digest(original),
            "project": digest(blend),
            "route": "analytic",
            "verified_meshes": unique,
            "verified_objects": total,
            "instances": total,
            "audit": digest(audit),
            "candidate_sha256": digest(root / (name + ".json")),
        },
    )
    matches(
        final,
        {
            "source": digest(prefix),
            "design": digest(original),
            "candidate_sha256": digest(root / (name + "-local.json")),
        },
    )
    corrected = []
    for mesh, proposal, target in zip(
        data["meshes"], early["meshes"], final["meshes"], strict=True
    ):
        current = verify(mesh["vertices"], mesh["faces"], proposal["form"])
        require(current == proposal["certificate"], "Unverified source geometry")
        form, cert = align(mesh, proposal["form"], current["scale"])
        require(cert == target, "Unverified canonical geometry")
        corrected.append({"accepted": True, "form": form})
    for suffix, plans in (("", early["meshes"]), ("-local", corrected)):
        doc = assemble(load(original), plans, data["objects"], data["skipped_emitters"])
        require(
            doc == load(root / (name + suffix + ".json")), "Reconstructed pose or profile mismatch"
        )
    require(
        set(early["faults"]) == {"missing_face", "deformation", "reversed_winding"}
        and all(r["accepted"] is False for r in early["faults"].values()),
        "Negative controls failed",
    )
    for key, row in reject_tests(data["meshes"]).items():
        matches(early["faults"][key], {k: v for k, v in row.items() if not k.endswith("_s")})
    durations([row["wall_s"] for row in early["meshes"]], early["recovery_s"])
    durations([final["wall_s"]], final["wall_s"])
    return {
        "project": digest(blend),
        "design": digest(original),
        "extracted": digest(prefix),
        "meshes": unique,
        "objects": total,
        "vertices": sum(len(m["vertices"]) for m in data["meshes"]),
        "faces": sum(len(m["faces"]) for m in data["meshes"]),
        "max_relative_error": max(m["relative_error"] for m in final["meshes"]),
        "max_absolute_error": max(m["max_error"] for m in final["meshes"]),
        "recovery_s": early["recovery_s"],
        "realignment_s": final["wall_s"],
        "rejection": early["faults"],
        "poses": total * 96,
        "motion": check_motion(load(original), data["objects"]),
        "unaligned_sha256": early["candidate_sha256"],
        "aligned_sha256": final["candidate_sha256"],
    }


def arm(folder, scene, code, selected, h):
    path = folder / "result.json"
    r = read(path)
    matches(
        r,
        {
            "scene_sha256": digest(scene),
            "backend": "finish",
            "code": code,
            "samples": 8,
            "seed": 37,
            "filter": "color",
            "machine": "arm64",
            "mode": 4,
            "size": [h * 16 // 9, h],
            "frames": selected,
        },
    )
    require(
        math.isfinite(r["wall_s"]) and r["wall_s"] >= r["worker"]["wall_s"] > 0, "Bad render timing"
    )
    require(
        [row["frame"] for row in r["writes"]] == selected
        and {f.name for f in folder.glob("*.png")} == {f"frame_{i:04d}.png" for i in selected},
        "Frame set mismatch",
    )
    workers = [v["worker"] for v in r["writes"]]
    check(workers, selected)
    matches(r, {"device": workers[0]["device"]})
    validate_times(r)
    costs = [v["wall_s"] for v in workers]
    return {
        "device": r["device"],
        "frames": selected,
        "size": r["size"],
        "wall_s": r["wall_s"],
        "scene_sha256": r["scene_sha256"],
        "frame_s": costs,
        "receipt": digest(path),
        "hashes": [row["sha256"] for row in r["writes"]],
    }


def compare(control, candidate, source, reconstruction, code, selected, h):
    # Different scene files are intentional. The caller must have reverified
    # geometry(), including the complete assembly of the candidate trajectory.
    a = arm(control, source, code, selected, h)
    b = arm(candidate, reconstruction, code, selected, h)
    require(a["device"] == b["device"], "Different device")
    rows = []
    prev, last = None, 0
    for frame, h1, h2 in zip(selected, a["hashes"], b["hashes"], strict=True):
        imgs = []
        for folder, expected in ((control, h1), (candidate, h2)):
            p = folder / f"frame_{frame:04d}.png"
            require(digest(p) == expected, "Changed image")
            imgs.append(take_metrics._read(p, tuple(a["size"])))
        row, prev = take_metrics._measure(frame, *imgs, prev if frame == last + 1 else None)
        rows.append(row)
        last = frame
    summary = None
    if selected == frames("full"):
        summary = take_metrics._summary(rows, tuple(a["size"]))
        del summary["frame_metrics"]
    return {
        "reference": a,
        "candidate": b,
        "summary": summary,
        "worst_block": min(r["min_block_ssim"] for r in rows),
        "max_rgb_mae": max(r["rgb_mae"] for r in rows),
        "rows": rows,
    }


def pairs(edit):
    for prefix, h in [("", 360)] if edit else [("", 360), ("hd", 1080)]:
        for tag, suffix in (("color", ""), ("local", "-local")):
            yield prefix + "color", prefix + tag, suffix, h, "1,48,96"
    if not edit:
        yield "movie", "recovered", "-local", 1080, "full"


def collect(root, source, oidn, render=False):
    start = perf_counter()
    paths = SimpleNamespace(
        binary=source / "finish",
        display=source / "display.dylib",
        lut=source / "agx.png",
        oidn=oidn,
        filter="color",
    )
    code = identities(paths)
    projects, results = {}, {}
    for name, (_, edit) in SUBJECTS.items():
        projects[name] = geometry(root, source, name)
        for left, right, suffix, h, ids in pairs(edit):
            key = right + name
            doc = root / (name + suffix + ".json")
            if render:
                subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "experiments.finish_run",
                        doc,
                        root / key,
                        paths.binary,
                        paths.display,
                        paths.lut,
                        "--oidn",
                        oidn,
                        "--height",
                        str(h),
                        "--samples",
                        "8",
                        "--mode",
                        "4",
                        "--filter",
                        "color",
                        "--frames",
                        ids,
                    ],
                    check=True,
                )
            results[key] = compare(
                source / (left + name),
                root / key,
                source / (name + ".json"),
                doc,
                code,
                frames(ids),
                h,
            )
    return {
        "qualified": False,
        "projects": projects,
        "images": results,
        "code": code,
        "collector_includes_render": render,
        "collector_s": perf_counter() - start,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("source", type=Path)
    p.add_argument("oidn", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--render", action="store_true")
    a = p.parse_args()
    write(a.output, collect(a.root, a.source, a.oidn, a.render))
