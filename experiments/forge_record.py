"""Verify the 1080p Forge pair, plus the controlled lighting follow-up."""

import argparse
from pathlib import Path

from . import forge_design
from .alloy_record import PAIRED, RADIAL, SHOTS, analyse, positive
from .alloy_relief import paired
from .alloy_transfer import build
from .halo_run import digest, write
from .lathe_record import matches, read
from .lathe_schema import require


def matrix(preset):
    require(preset in ("hero", "fill"), "Unknown lighting")
    yield "hd", 1080, False, (64, 0.02)
    yield "largepair", 1080, False, (8, 2, "paired", PAIRED)
    if preset == "fill":
        return
    yield "quick", 1080, False, (8, 0.05)
    yield "lean", 1080, False, (4, 0.05)
    yield "guide", 1080, False, (8, 2, "guided", RADIAL)
    yield "full", 1080, False, (16, 3, "guided", RADIAL)
    yield "fine", 1080, False, (64, 3, "guided", RADIAL)
    yield "plate", 1080, False, (8, 2, "color", RADIAL)
    yield "edge", 1080, False, (4, 1, "paired", PAIRED)
    yield "precise", 1080, False, (16, 3, "paired", PAIRED)
    yield "cycles", 1080, True, (8, 0.05)
    yield "movie", 1080, True, (8, 2, "paired", PAIRED)
    yield "sprint", 1080, True, (4, 1, "paired", PAIRED)


def material_cost(alloy):
    stored = read(alloy / "recheck.json")["checks"]
    matches(
        stored["polish"],
        {
            "source": digest(alloy / "design" / "original.blend"),
            "outputs": {"table.bin": digest(alloy / "polish" / "table.bin")},
        },
    )
    for k, f in (("alloy_transfer", RADIAL), ("alloy_relief", PAIRED)):
        matches(stored[k], {"shader": digest(alloy / f)})
    return positive(*(stored[k]["wall_s"] for k in ("polish", "alloy_transfer", "alloy_relief")))


def collect(assembly, alloy, finish, oidn):
    table = build(alloy)
    material = material_cost(alloy)
    report = {"calibration_s": material, "shots": {}}
    for preset in ("hero", "fill"):
        root = assembly / preset
        require(
            (root / RADIAL).read_bytes() == table and (root / PAIRED).read_bytes() == paired(table),
            "Wrong calibration",
        )
        require(digest(root / "alloy") == digest(alloy / "alloy"), "Unexpected renderer")
        forge_design.run(alloy / "design", root, preset)
        for name in SHOTS:
            subject = report["shots"].setdefault(name, {})
            receipt = read(root / "design" / (name + "-receipt.json"))
            summary = read(root / "design" / (name + "-report.json"))
            for stats in summary["wheels"].values():
                bounds = stats.pop("screen_bounds")
                require([p["frame"] for p in bounds] == list(range(1, 97)), "Incomplete framing")
                rects = [v["bounds"] for v in bounds]
                stats["frames_outside"] = sum(
                    a < 0 or b < 0 or c > 1 or d > 1 for a, b, c, d in rects
                )
            times = receipt["timing"]
            # The conventional path has no need for an instance export.
            common = positive(times["wall_s"] - times["extract_s"])
            extra = positive(times["extract_s"], material)
            runs = analyse(root, name, finish, oidn, list(matrix(preset)), common, extra)
            subject[preset] = {"build": receipt, "audit": summary, "runs": runs}
            print(name, preset, len(runs), flush=True)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("assembly", "alloy", "finish", "oidn", "output"):
        p.add_argument(k, type=Path)
    a = p.parse_args()
    write(a.output, collect(a.assembly, a.alloy, a.finish, a.oidn))
