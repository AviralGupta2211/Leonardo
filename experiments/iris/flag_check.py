"""Measure a lighting objection inside the aperture, before any comparison edit."""

import argparse
import json
import re
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import flag, linked, pupil
from .finish import require, sha
from .temporal import _read


@lru_cache(maxsize=1)
def radii():
    y, x = np.ogrid[:1080, :1920]
    return np.hypot(x - 959.5, y - 539.5)


def sample(image, frame):
    radius = pupil.measure(image)["radius_px"]
    d = radii() / radius
    core = image[d < 0.9]
    ring = image[(d >= 1.2) & (d <= 1.7)]
    return {
        "radius_px": radius,
        "error": abs(radius / pupil.projected(frame, 0) - 1),
        "bright": float((core.max(axis=1) > 100 * 257).mean()),
        "surround": float(ring.mean() / 257),
    }


def compare(before, after):
    require(before["bright"] > 0 and before["surround"] > 0, "missing control or surround")
    change = after["bright"] / before["bright"]
    ratio = after["surround"] / before["surround"]
    return {
        "control": before,
        "variant": after,
        "bright_ratio": change,
        "surround_ratio": ratio,
        "ok": change <= 0.20 and after["error"] <= 0.03 and 0.8 <= ratio <= 1.2,
    }


def owners(root, identity, trial, alternate):
    for folder, signature in ((root, identity), (trial, alternate)):
        require(
            not folder.is_symlink() and sha(folder / "Scene.blend") == signature,
            "wrong scene",
        )
    control, variant = (json.loads((p / "scene.json").read_bytes()) for p in (root, trial))
    expected = dict(control, sha256=alternate, prior=identity, light=sha(Path(flag.__file__)))
    if "linked" in variant:
        link = variant["offset"]
        require(re.fullmatch("[a-f0-9]{64}", link) and link not in (identity, alternate), "offset")
        expected.update(
            linked=sha(Path(linked.__file__)), offset=link, objects=control["objects"] + 1
        )
    require(
        control["sha256"] == identity != alternate and variant == expected, "changed light test"
    )


def exposure(root, signature, frame):
    name = root / "Plates/03" / f"{frame:04}.png"
    row = json.loads(name.with_suffix(".json").read_bytes())
    require(
        (row["frame"], row["shot"], row["scene"], row["sha256"]) == (frame, 3, signature, sha(name))
        and 0 < row["seconds"] < 86400
        and row["hardware"],
        "wrong exposure",
    )
    return name, row


def check(root, identity, trial, alternate):
    owners(root, identity, trial, alternate)
    rows = []
    devices = set()
    for f in flag.CHECKS:
        readings = []
        for folder, scene in ((root, identity), (trial, alternate)):
            name, receipt = exposure(folder, scene, f)
            devices.add(receipt["hardware"])
            readings.append({**sample(_read(name), f), "sha256": receipt["sha256"]})
            require(sha(name) == receipt["sha256"], "changed exposure")
        rows.append({"frame": f, **compare(*readings)})
    owners(root, identity, trial, alternate)
    require(len(devices) == 1, "mixed render devices")
    return {
        "owner": identity,
        "alternate": alternate,
        "rows": rows,
        "met_target": all(item["ok"] for item in rows),
    }


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("identity")
    parser.add_argument("trial", type=Path)
    parser.add_argument("alternate")
    parser.add_argument("out", type=Path)
    return parser.parse_args()


if __name__ == "__main__":
    args = arguments()
    result = check(args.root, args.identity, args.trial, args.alternate)
    with args.out.open("x") as out:
        json.dump(result, out, indent=2, allow_nan=False)
        out.write("\n")
    print(result["met_target"])
