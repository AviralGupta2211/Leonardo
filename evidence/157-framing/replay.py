"""Reopen both public traffic-light takes with an explicit red-lens framing requirement."""

import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image

from leonardo.create.loop import Job, run_take

FIXTURE = Path(__file__).resolve().parents[1] / "79-create/jobs/space-2"
ORIGINALS = {
    "program-1.py": "890b7c79b33eaedac9eb45a95bea245b4746e59816af1ef2c8923f0e9956e63c",
    "program-2.py": "65d989878ceef74cd97c9eff206b03dc451bcad84b6c36b9d467ed895eb6dbfc",
    "settings.json": "461fa8f314178ae8923a21cfaa1a46c4a6b709f3ac0d1cde032b0cf18411ec8d",
    "requirements.json": "70d0f54ee6cbfd3c372451e057f6f37e00a9c4ac8f409cf16b4cb0e762eb3a29",
}


def probes(root, take):
    """Hash decoded RGB only. Blender stores paths and times in the PNG envelope."""
    hashes = {}
    for number in (1, 32, 64, 96):
        path = root / f"take-{take}/probes/{number:04d}.png"
        with Image.open(path) as frame:
            if frame.size != (480, 270):
                raise ValueError("Unexpected probe size")
            hashes[str(number)] = hashlib.sha256(frame.convert("RGB").tobytes()).hexdigest()
    return hashes


def replay(root, blender):
    files = {name: (FIXTURE / name).read_bytes() for name in ORIGINALS}
    if any(hashlib.sha256(data).hexdigest() != ORIGINALS[name] for name, data in files.items()):
        raise ValueError("Original inputs changed")
    root.mkdir(parents=True, exist_ok=False)
    job = Job(**json.loads(files["settings.json"])["job"])
    needs = json.loads(files["requirements.json"])
    needs["checks"].append({"check": "framed", "object": "Red lens", "when": "always"})
    rows = []
    for take in (1, 2):
        source = files[f"program-{take}.py"].decode()
        report = run_take(root, job, take, source, needs, blender=blender)
        if report["stage"] != "complete":
            raise RuntimeError(report.get("error", report["stage"]))
        (lens,) = (row for row in report["checks"] if row["check"] == "framed")
        (visible,) = (
            row
            for row in report["checks"]
            if row["check"] == "visible" and row["object"] == "Traffic light"
        )
        rows.append(
            {
                "take": take,
                "source": report["program_sha256"],
                "blender": report["blender"],
                "timeline_frames": job.frames,
                "measure_s": report["measure"]["wall_s"],
                "probe_rgb_sha256": probes(root, take),
                "visible": visible["passed"],
                "lens": lens,
                "all_checks": report["passed"],
                "other_failures": [
                    c["check"] for c in report["checks"] if c is not lens and not c["passed"]
                ],
            }
        )
    print(json.dumps(rows, indent=2))
    if not (
        all(r["visible"] and not r["other_failures"] for r in rows)
        and not rows[0]["lens"]["passed"]
        and rows[1]["lens"]["passed"]
    ):
        raise RuntimeError("Traffic light controls did not separate")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--blender")
    args = parser.parse_args()
    replay(args.out.resolve(), args.blender)
