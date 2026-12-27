"""Apply the preregistered rotor comparison to a new pair of studio takes.

Inputs are trusted receipts from our own shoot and the two maps in original, new
order. Each map must have been sampled from the corresponding scene. The crossing
statistic describes projected motion, independent of image quality or preference.
"""

import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

from . import focus_check, rail_check, visible
from .finish import require, sha


def evaluate(pictures, projected):
    ring = focus_check.run(pictures)
    ribs = rail_check.run(pictures, projected)
    require(ring["frames_bgr16_le_sha256"] == ribs["frames_bgr16_le_sha256"], "different pictures")
    require(ring["ok"], "unable to verify the scale")
    return {
        "focus": ring["result"],
        "rails": {k: v for k, v in ribs.items() if k != "observations"},
    }


def assess(before, after):
    old, new = before["rails"], after["rails"]
    return {
        "control": old["above_half_pitch"] > 0,
        "sample_count": new["total"] >= 0.95 * old["total"] > 0,
        "below_half_pitch": new["above_half_pitch"] == 0 and new["peak_cycles"] < 0.49,
        "visible_alignment": before["focus"]["ok"] and after["focus"]["ok"],
    }


def one(folder, record, coordinates):
    for path in (folder, folder / "Pictures", folder / "Delivery"):
        require(path.is_dir() and not path.is_symlink(), "untrusted folder")
    result = {}
    with tempfile.TemporaryDirectory() as scratch:
        plates = Path(scratch) / "Plates"
        plates.mkdir()
        digest = hashlib.sha256()
        for i in range(1, 73):
            path = folder / "Pictures" / f"{i:04}.png"
            signature = sha(path)
            digest.update(signature.encode("ascii"))
            if 5 <= i <= 69:
                copied = plates / f"{i + 60:04}.png"
                shutil.copyfile(path, copied)
                require(sha(copied) == signature, "copy changed")
        require(digest.hexdigest() == record["pictures_sha256"], "frame set changed")
        result["pictures"] = evaluate(plates, coordinates)
        movie = folder / "Delivery" / "Iris.mp4"
        require(sha(movie) == record["mp4_sha256"], "different preview")
        decoded = Path(scratch) / "Preview"
        visible.extract(movie, decoded, 5, 69, offset=60)
        result["decoded"] = evaluate(decoded, coordinates)
        require(sha(movie) == record["mp4_sha256"], "changed preview")
    return result


def run(take, receipt, original, retimed):
    doc = take / "proof.json"
    require(not take.is_symlink() and sha(doc) == receipt, "incorrect shoot record")
    report = json.loads(doc.read_text())
    require(
        report["sources_preserved"]
        and report["replaced"] == list(range(71, 109))
        and report["restored_frames"] == report["frames"] == 72
        and report["lost_samples"] == 0
        and report["samples_per_channel"] == 144000
        and sha(take / "Mix.wav") == report["mix_sha256"]
        and sha(original) != sha(retimed),
        "incomplete shoot or duplicate map",
    )
    results = {
        name: one(take / name, report["deliveries"][name], path)
        for name, path in (("Original", original), ("Retimed", retimed))
    }
    checks = {
        key: assess(results["Original"][key], results["Retimed"][key])
        for key in ("pictures", "decoded")
    }
    require(sha(doc) == receipt, "shoot record changed")
    return {
        "receipt": receipt,
        "results": results,
        "checks": checks,
        "ok": all(all(v.values()) for v in checks.values()),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("take", type=Path)
    parser.add_argument("receipt", help="Approved SHA-256 of proof.json")
    parser.add_argument("original_map", type=Path)
    parser.add_argument("new_map", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    require(not args.report.resolve().is_relative_to(args.take.resolve()), "save outside the trial")
    value = run(args.take, args.receipt, args.original_map, args.new_map)
    with args.report.open("x") as file:
        json.dump(value, file, indent=2, allow_nan=False)
        file.write("\n")
    print(json.dumps(value["checks"]))
    if not value["ok"]:
        raise SystemExit("Inspect the new motion and control.")
