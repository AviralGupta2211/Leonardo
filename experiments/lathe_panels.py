"""Present paired 360p renders without method labels or file metadata."""

import argparse
import json
import random
from pathlib import Path

from PIL import Image

from .halo_run import digest, write

SUBJECTS = ("Satsuma", "Trio", "Nightshift", "Single")


def plates(root, dest, seed, left, right):
    dest.mkdir()
    rng = random.Random(seed)
    manifest = {}
    for name in SUBJECTS:
        order = [left, right]
        rng.shuffle(order)
        panel = Image.new("RGB", (1280, 1080))
        for x, label in enumerate(order):
            source = root / (label + name)
            records = json.loads((source / "result.json").read_bytes())["writes"]
            if [row["frame"] for row in records] != [1, 48, 96]:
                raise ValueError("Expected three development probes")
            for y, row in enumerate(records):
                frame = source / f"frame_{row['frame']:04d}.png"
                if row["sha256"] != digest(frame):
                    raise ValueError("Corrupted render")
                with Image.open(frame) as im:
                    if im.size != (640, 360):
                        raise ValueError("Unexpected dimensions")
                    panel.paste(im, (640 * x, 360 * y))
        target = dest / f"{name}.png"
        panel.save(target)
        manifest[name] = {"left": order[0], "right": order[1], "sha256": digest(target)}
    return manifest


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("seed", type=int)
    p.add_argument("left")
    p.add_argument("right")
    args = p.parse_args()
    write(args.dest.with_suffix(".json"), plates(**vars(args)))
