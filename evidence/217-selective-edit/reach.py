"""How much of a real film would a moved cut leave alone? Counted on a plan, without its takes.

    python evidence/217-selective-edit/reach.py previs/films/signal-2/polish.json

Every cut between two takes is moved by three frames, one at a time, and the rest of the film stays
where it is. A picture stays if its take, its frame, its camera, its look and its light are the same.
The takes are not public, so they are assumed to be 1920 x 1080 and to have the three frames to spare.
"""

from __future__ import annotations

import copy
import sys
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "previs/finish"))
import polish

TAKE = (1920, 1080)


def names(piece, jolts: list, fps: float, size: tuple) -> dict:
    """What decides each picture of a piece, by its number in the film."""
    felt, out = polish.near(piece, jolts, fps), {}
    for n in range(piece.frames):
        rise, fall = piece.fade
        dim = min(1.0, (n + 1) / (rise + 1) if rise else 1.0, (piece.frames - n) / (fall + 1) if fall else 1.0)
        out[piece.start + n] = (piece.take, piece.source_frame(n), repr(piece.look), dim,
                                polish.stands(piece, felt, n, fps, TAKE, size).tobytes())
    return out


def main() -> None:
    plan, pieces = polish.read_plan(Path(sys.argv[1]))
    size, fps, jolts = tuple(plan["size"]), float(plan["fps"]), plan.get("jolts", [])
    for title, change in (("as planned", {}), ("without handheld movement", {"hand": 0}),
                          ("without push-ins", {"view": [[1.04, 0.5, 0.5]]}),
                          ("without both", {"hand": 0, "view": [[1.04, 0.5, 0.5]]})):
        total = kept = cuts = 0
        for left, right in pairwise(pieces):
            if not (left.take and right.take) or right.frames < 4:
                continue
            old = [copy.copy(left), copy.copy(right)]
            for piece in old:
                for key, value in change.items():
                    setattr(piece, key, value)
            new = [copy.copy(p) for p in old]
            new[0].frames += 3
            new[1].start, new[1].first, new[1].frames = right.start + 3, right.source_frame(3), right.frames - 3
            before, after = ({k: v for p in pair for k, v in names(p, jolts, fps, size).items()} for pair in (old, new))
            cuts += 1
            total += len(after)
            kept += sum(before[n] == after[n] for n in after)
        print(f"{title:26} {cuts} cuts, {total} pictures in the pieces they touch, {kept} stay ({kept / total:.0%})")


if __name__ == "__main__":
    main()
