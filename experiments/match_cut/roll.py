"""Trusted handoff for a new lens and two alternative edits of the same live action."""

import argparse
import hashlib
import math
from pathlib import Path

from experiments.contact_film import stock
from experiments.contact_film.plate import digest, need, physical, read

from . import direct

HERE = Path(__file__).resolve().parent


def detail_sources():
    linked = stock.sources(
        ("bench", "metal", "movement", "plate", "jewel", "stock"),
        ("scene", "barrel", "diaphragm", "delivery"),
    )
    linked.update({k: digest(HERE / (k + ".py")) for k in ("shoot", "direct", "studio")})
    return linked


def identify(root, owner):
    physical(root, folder=True)
    need(
        {f.name for f in root.iterdir()} == {"Detail.blend", "take.json", "Pictures"},
        "unexpected owner paths",
    )
    manifest = root / "take.json"
    need(digest(manifest) == owner, "wrong close-up")
    doc = read(manifest)
    need(
        doc["project"] == digest(root / "Detail.blend") and doc["code"] == detail_sources(),
        "wrong scene",
    )
    need(
        type(doc["width"]) is int
        and doc["width"] == 1920
        and type(doc["blender"]) is str
        and bool(doc["blender"].strip())
        and type(doc["count"]) is int
        and doc["count"] > 0
        and all(type(v["f"]) is int for v in doc["projection"])
        and type(doc["samples"]) is int
        and 8 <= doc["samples"] <= 512
        and [v["f"] for v in doc["projection"]] == list(range(1, direct.DETAIL + 1)),
        "exposures",
    )
    for record in doc["projection"]:
        _, eye, stroke, _ = direct.movement(record["f"])
        need(
            math.dist(record["eye"], eye) < 0.01 and abs(record["angle"] + 9 - stroke * 29) < 0.001,
            "eyeline",
        )
    return doc


def review(root, owner, expected=None):
    doc = identify(root, owner)
    folder = physical(root / "Pictures", folder=True)
    fingerprint = hashlib.sha256()
    costs = []
    devices = set()
    for f in range(1, direct.DETAIL + 1):
        path = folder / f"{f:04}.png"
        record = path.with_suffix(".json")
        row = read(record)
        need(
            set(row) == {"take", "frame", "image", "seconds", "device"}
            and row["take"] == owner
            and type(row["frame"]) is int
            and row["frame"] == f
            and digest(path) == row["image"],
            "exposure",
        )
        stock.picture(path, 1920, 2)
        seconds = row["seconds"]
        need(
            type(seconds) in (float, int)
            and 0 < seconds < 3600
            and type(row["device"]) is str
            and row["device"].strip(),
            "exposure details",
        )
        devices.add(row["device"])
        costs.append(seconds)
        fingerprint.update(bytes.fromhex(digest(record)))
    need(
        len(devices) == 1 and len(list(folder.iterdir())) == direct.DETAIL * 2,
        "mixed or extra exposures",
    )
    seal = fingerprint.hexdigest()
    need(expected is None or expected == seal, "receipt ledger")
    need(identify(root, owner) == doc, "changed during read")
    return {
        "scene": owner,
        "receipts": seal,
        "hardware": devices.pop(),
        "width": doc["width"],
        "samples": doc["samples"],
        "count": direct.DETAIL,
        "seconds": sum(costs),
    }


def measure(root, owner, version, expected=None):
    need(type(expected) is str and len(expected) == 64, "external receipt digest required")
    if version == "After":
        return review(root, owner, expected)
    need(version == "Before", "version")
    evidence = stock.camera(root, owner, expected=expected)
    need(evidence["turn"] == 1, "wrong mechanism")
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("owner")
    args = parser.parse_args()
    print("LEDGER", review(args.root.absolute(), args.owner)["receipts"])
