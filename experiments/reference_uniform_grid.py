"""Verify the six 4096 pairs by reusing the original three grids and exporting three more."""

import argparse
import json
from pathlib import Path

from .lathe_record import read
from .lathe_schema import require
from .reference_grid import replay
from .reference_iv import SIZE, pinned
from .reference_pair import SEEDS
from .reference_uniform import COMPLEMENT, PRIOR
from .reference_witness import moments


def schedule(panel):
    require(panel["schema"] == "reference-uniform/1", "Wrong study")
    required = {(s, f) for s in PRIOR for f in (1, 48, 96)}
    seen = set()
    for pose in panel["uniform"]["poses"]:
        shot, frame = pose["shot"], pose["frame"]
        require(type(frame) is int and (shot, frame) in required - seen, "Unexpected 4096 view")
        seen.add((shot, frame))
        extra = frame in COMPLEMENT[shot]
        require(extra != (frame in PRIOR[shot]), "Ambiguous group")
        subset = panel["complement" if extra else "escalation"]
        require(pose in subset["poses"], "Different uniform pose")
        pins = []
        for seed in SEEDS[4096]:
            (pin,) = (
                w["sha256"]
                for r in panel["runs"]
                if (r["samples"], r["shot"], r["seed"]) == (4096, shot, seed)
                for w in r["writes"]
                if type(w["frame"]) is int and w["frame"] == frame
            )
            pins.append(pin)
        yield f"4096-{shot}-{frame:04}.json", extra, shot, frame, pins, pose["within"]["4096"]
    require(seen == required, "Incomplete grid")


def export(complement, report, dest):
    rows = list(schedule(report))
    dest.mkdir()
    for name, extra, shot, frame, pins, pair in rows:
        if not extra:
            continue
        paths = [
            complement / f"4096-{seed}-{shot}" / f"frame_{frame:04}.png" for seed in SEEDS[4096]
        ]
        a, b = (pinned(p, h, size=SIZE) for p, h in zip(paths, pins, strict=True))
        data = {
            "schema": "reference-grid/1",
            "size": list(SIZE),
            "sha256": pins,
            "moments": list(moments(a, b)),
        }
        replay(data, pins, pair)
        with (dest / name).open("x") as stream:
            json.dump(data, stream, sort_keys=True, separators=(",", ":"), allow_nan=False)
            stream.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("complement", "panel", "dest"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    export(args.complement, read(args.panel), args.dest)
