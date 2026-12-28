"""Put native crops and single frames side by side for review.

python -m experiments.gear_reveal.boards APPROVED_DIR REVISED_DIR OUT [--changes CHANGES_DIR]
"""

import argparse
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FORGE = ROOT / "evidence" / "44-forge" / "reference.png"
# Crops of 480 by 270 pixels. Flanks and hub come from the wide shot, where they are as large
# as Forge's. The bearing only opens up in the close-up, where it is much larger.
CLOSE = {
    "tooth flanks": ((930, 800), (1, 1190, 590)),
    "hub": ((1130, 480), (1, 1110, 400)),
    "bearing": ((1090, 600), (52, 430, 740)),
}
COVER = range(52, 61)


def board(rows, dest, size):
    """Rows of (picture, left, top) crops or (picture,) whole frames, all shown at one size."""
    inputs, chains, places = [], [], []
    for y, row in enumerate(rows):
        for x, (path, *corner) in enumerate(row):
            crop = f"crop={size[0]}:{size[1]}:{corner[0]}:{corner[1]}" if corner else "null"
            fit = f"scale={size[0]}:{size[1]}:flags=area"
            n = len(places)
            inputs += ["-i", str(path)]
            chains.append(f"[{n}]{crop},{fit},format=rgb24[p{n}]")
            places.append(f"{x * size[0]}_{y * size[1]}")
    joined = "".join(f"[p{n}]" for n in range(len(places)))
    chains.append(f"{joined}xstack=inputs={len(places)}:layout={'|'.join(places)}")
    command = ["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(chains)]
    subprocess.run([*command, "-frames:v", "1", "-q:v", "2", str(dest)], check=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("approved", type=Path)
    p.add_argument("revised", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--changes", type=Path, help="also stack the maps that changes.py made")
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)

    def frame(take, number):
        return take / "frames" / f"{number:04d}.png"

    pairs = [[(FORGE, *old), (frame(a.approved, new[0]), *new[1:])] for old, new in CLOSE.values()]
    board(pairs, a.out / "forge-crops.png", (480, 270))
    steps = [[(frame(take, n),) for n in COVER] for take in (a.approved, a.revised)]
    board(steps, a.out / "cover-steps.jpg", (320, 180))
    if a.changes:
        maps = [[(path,)] for path in sorted(a.changes.glob("change-*.png"))]
        board(maps, a.out / "change-map.jpg", (1920, 360))
