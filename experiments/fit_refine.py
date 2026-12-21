"""Replay two post-freeze defects against their original compiled plans."""

import argparse
import json
from pathlib import Path
from time import perf_counter

from experiments.fit_panel import ROOT, save
from leonardo import closure, curved_mount, face_audit, fitting


def refine(source, dest):
    start = perf_counter()
    dest.mkdir()
    records = {}
    for key in (2, 3):
        brief = (ROOT / f"transfer/{key:02d}.fit").read_text()
        original = fitting.solve(brief)
        if original["plan"] != json.loads((source / f"transfer{key}.json").read_text()):
            raise ValueError("changed original")
        audit = face_audit.inspect(brief, original)
        if key == 2:
            label = "vise"
            # These two postconditions translate the motion requirement, not the placement.
            goals = [
                closure.Close("pad_a", "blank", "left"),
                closure.Close("pad_b", "blank", "right"),
            ]
            before = closure.inspect(original["plan"], goals)
            after = closure.solve(brief, goals)
            if not face_audit.inspect(brief, after)["passed"]:
                raise ValueError("closure lost a face contact")
        else:
            label = "clock"
            before = audit["gaps"]
            after = curved_mount.repair(brief, original)
        if after["status"] != "verified":
            raise ValueError("unresolved repair")
        digest = save(dest / f"{label}.json", after.pop("plan"))
        records[label] = {
            "original_face_audit": audit,
            "before": before,
            "after": after,
            "plan_sha256": digest,
        }
    records["wall_s"] = perf_counter() - start
    save(dest / "repair.json", records)
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    refine(args.source, args.dest)
