"""Collect public receipts after a frozen take study. No editing or model inference."""

import argparse
import hashlib
import json
from pathlib import Path

from experiments.take_run import read, sha, write


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def ordered(rows):
    return len(rows) == 96 and all(
        type(r["frame"]) is int and r["frame"] == n for n, r in enumerate(rows, 1)
    )


def verify_evidence(path, result):
    """Replay the frame manifest against all files and the independent project readback."""
    scene = path / "scene"
    if result["mode"] == "legacy":
        old = path / "old" / result["legacy"]["selected"]
        audit = read(old / "geometry.json")
        project = sha(old / "shot.blend")
    else:
        audit = read(path / "audit.json")
        project = audit["blend_sha256"]
    rows = result["timeline"]["rows"]
    if not (
        audit["passed"]
        and ordered(audit["frames"])
        and ordered(rows)
        and sha(scene / "shot.blend") == project == result["project"]
        and result["pixels"]["frames"] == 96
    ):
        raise ValueError("Incomplete audit or altered project")
    for r in rows:
        frame = scene / f"frame_{r['frame']:04d}.png"
        if not frame.is_file() or frame.is_symlink() or sha(frame) != r["sha256"]:
            raise ValueError("Frame digest mismatch")
    return {"checked": len(rows), "observations": digest(audit["frames"])}


def record(path, outer):
    if outer["exit"] != 0:
        return {"timing": outer, "status": "controller error"}
    result = read(path / "result.json")
    row = {
        "timing": outer,
        "status": result["status"],
        "stage": result["stage"],
        "stage_s": result["seconds"],
        "human_edits": result["human_edits"],
        "samples": result["samples"],
    }
    for label in ("failure", "project", "audit", "movie", "capture", "exposure_ev"):
        if label in result:
            row[label] = result[label]
    if "before" in result:
        row["preserved_initial_project"] = result["before"]["project"]
    if p := result.get("plan"):
        spec = p["spec"]
        row["compiled"] = {
            "family": p["family"],
            "subject": spec["subject"],
            "misses": spec["unhandled"],
            "plan_sha256": digest(p),
        }
    if "legacy" in result:
        old = result["legacy"]
        row["old"] = {
            k: old[k]
            for k in ("status", "geometry_pass", "render_s", "defects", "planning_s", "error")
            if k in old
        }
        if draft := old.get("draft"):
            row["old"].update(
                coverage=draft["coverage"],
                subjects=draft["plan"]["subjects"],
                plan_sha256=digest(draft["plan"]),
            )
    if "facts" in result:
        row["scene"] = {
            k: result["facts"][k]
            for k in ("external", "recovery_source", "framing", "optical_direction")
            if k in result["facts"]
        }
        row["scene"].update(
            heroes=len(result["facts"]["hero"]), animated=len(result["facts"]["animated"])
        )
    if "renderer" in result:
        row["renderer"] = {k: v for k, v in result["renderer"].items() if k != "offsets"}
    for label in ("probes", "timeline", "pixels"):
        if label not in result:
            continue
        data = result[label]
        row[label] = {k: v for k, v in data.items() if k != "rows"}
        if "rows" in data:
            row[label].update(
                frames=len(data["rows"]),
                sequence_sha256=digest([r["sha256"] for r in data["rows"]]),
            )
    if "movie" in row:
        row["verified"] = verify_evidence(path, result)
        for label, name in (("movie", "preview.mp4"), ("project", "shot.blend")):
            if sha(path / "scene" / name) != row[label]:
                raise ValueError("Delivery changed")
    return row


def collect(study, panel):
    schedule = read(study / "schedule.json")
    if sha(panel) != schedule["panel"]:
        raise ValueError("Panel mismatch")
    times = read(study / "timing.json")
    attempts = times.pop("attempts")
    rows = {}
    for name, alias in schedule["jobs"]:
        if alias:
            if alias not in attempts or alias not in rows or name in attempts:
                raise ValueError("Ambiguous alias")
            rows[name] = {"same_as": alias}
        else:
            rows[name] = record(study / name, attempts[name])
    if set(attempts) != {k for k, row in rows.items() if "same_as" not in row}:
        raise ValueError("Missing or extra attempt")
    return {
        "sources": {k: v for k, v in schedule.items() if k != "jobs"},
        "timing": times,
        "physical_runs": len(attempts),
        "policy_runs": len(rows),
        "results": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("study", "panel", "out"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    write(args.out, collect(args.study, args.panel))


if __name__ == "__main__":
    main()
