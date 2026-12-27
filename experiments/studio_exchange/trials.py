"""Try plausible but wrong returns on a trusted private replay. Never edit the job."""

import argparse
import csv
import json
import shutil
import tempfile
from decimal import Decimal
from pathlib import Path

from . import bundle, cameras, chart, layers, media, poses
from .stage import digest, require


def doubled(source, copy):
    with source.open(newline="") as a, copy.open("x", newline="") as b:
        rows = csv.DictReader(a)
        out = csv.DictWriter(b, fieldnames=rows.fieldnames, lineterminator="\n")
        out.writeheader()
        for row in rows:
            for key in ("focal_mm", "width_mm", "height_mm"):
                row[key] = str(2 * Decimal(row[key]))
            out.writerow(row)


def offset(source, copy, frame, part):
    with source.open(newline="") as a, copy.open("x", newline="") as b:
        rows = csv.DictReader(a)
        out = csv.DictWriter(b, fieldnames=rows.fieldnames, lineterminator="\n")
        out.writeheader()
        for row in rows:
            if row["frame"] == str(frame) and row["part"] == part:
                row["m03"] = str(Decimal(row["m03"]) + Decimal("0.001"))
            out.writerow(row)


def swap_layers(film, source, approved):
    plan = media.plan(film)
    rows = {
        name.as_posix(): digest(source / name)
        for name in media._paths(plan)
        if name.parts[0] in ("Sound", "Titles")
    }
    require(layers.fingerprint(film, rows) == approved, "unapproved layers")
    a, b = ["Sound/" + key for key in plan["audio"][1:3]]
    rows[a], rows[b] = rows[b], rows[a]
    require(layers.fingerprint(film, rows) != approved, "stem swap missed")
    rows[a], rows[b] = rows[b], rows[a]
    if plan["title"]:
        keys = sorted(key for key in rows if key.startswith("Titles/"))
        require(len({rows[key] for key in keys}) > 1, "missing title variation")
        for key in keys:
            rows[key] = rows[keys[0]]
        require(layers.fingerprint(film, rows) != approved, "frozen titles missed")
    return {"swapped": [a, b], "title_hold_rejected": True if plan["title"] else None}


def run(job, identity, card):
    media._directory(job)
    require(digest(job / "Result.json") == identity, "different job")
    result = media._receipt(job / "Result.json")
    require(result["passed"] is True, "incomplete job")
    film = result["scene"]["film"]
    handoff = job / "Handoff"
    proof = bundle.verify(film, handoff, result["bundle"]["manifest_sha256"])
    require(proof == result["bundle"], "changed bundle")
    stage = handoff / "Stage"
    media._directory(job / "Chart")
    require(digest(job / "Chart/Card.exr") == card, "wrong chart")
    require(chart.check(job / "Chart")["passed"], "wrong control")
    require(digest(job / "Cameras.csv") == result["cameras"]["sha256"], "wrong keys")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        doubled(job / "Cameras.csv", root / "Scaled.csv")
        scaled = cameras.compare(film, stage, root / "Scaled.csv")
        require(
            not scaled["passed"]
            and not scaled["optics"]["passed"]
            and scaled["source"]["passed"]
            and scaled["reopened"]["passed"],
            "expected the optics check alone to reject scaling",
        )
        last = result["scene"]["frames"]
        # Look for a part absent from BOTH sets of selected landmarks at the last tick.
        with (stage / "OriginalScene.csv").open(newline="") as file:
            visible = {r["part"] for r in csv.DictReader(file) if r["frame"] == str(last)}
        part = next(
            f"Part{i:03}"
            for i in range(1, result["scene"]["parts"] + 1)
            if f"Part{i:03}" not in visible
        )
        source = stage / "OriginalPoses.csv"
        offset(source, root / "Bad.csv", last, part)
        bad = poses.check(film, source, root / "Bad.csv")
        require(
            not bad["passed"] and bad["worst"] == {"frame": last, "part": part},
            "wrong part or clock",
        )
        trial = swap_layers(film, handoff, proof["layers_sha256"])
        folder = root / "Half"
        folder.mkdir()
        for name in ("Black.exr", "White.exr"):
            shutil.copyfile(job / "Chart" / name, folder / name)
        half = chart.native(job / "Chart", card, folder)
        require(
            not half["passed"]
            and half["channel_bits"] == dict.fromkeys(("Card.exr", "Black.exr", "White.exr"), 16)
            and all(x is not None and x <= chart.LIMIT for x in half["max_abs"].values()),
            "wrong precision control",
        )
    return {
        "passed": True,
        "wrong_optics": scaled,
        "offset_one_mm": bad,
        "layers": trial,
        "half_float_return": half,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    parser.add_argument("result_sha256")
    parser.add_argument("card_sha256")
    args = parser.parse_args()
    print(json.dumps(run(args.job, args.result_sha256, args.card_sha256), allow_nan=False))
