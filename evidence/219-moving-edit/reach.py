"""How much of Signal 2 does a moved cut leave alone when its cameras belong to its shots? With all of them on.

    python evidence/219-moving-edit/reach.py previs/films/signal-2/polish.json

The same count as evidence/217-selective-edit/reach.py: each of the 22 cuts between two takes moves by three
frames, one at a time. First the plan is converted, and every picture of the untouched film must have the
same camera as before, to the bit. Every picture that does not stay is counted under its cause. This is a
count on the plan, not on pictures. The takes are not public and are taken to be 1920 x 1080 with handles.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "previs/finish"))
import polish
import recut

TAKE = (1920, 1080)


def light(piece, n: int) -> float:
    rise, fall = piece.fade
    dim = min(1.0, (n + 1) / (rise + 1) if rise else 1.0, (piece.frames - n) / (fall + 1) if fall else 1.0)
    return dim * dim * (3 - 2 * dim)


def names(piece, jolts: list, fps: float, size: tuple) -> dict:
    """What decides each picture of a piece, by its number in the film."""
    near = polish.near(piece, jolts, fps)
    return {piece.start + n: {"source picture": (piece.take, piece.source_frame(n)), "look": repr(piece.look),
                              "fade": light(piece, n),
                              "camera": polish.stands(piece, near, n, fps, TAKE, size).tobytes()}
            for n in range(piece.frames)}


def film(plan: dict, folder: Path, only: tuple | None = None) -> dict:
    path = folder / "plan.json"
    path.write_text(json.dumps(plan))
    plan, pieces = polish.read_plan(path)
    fps, out = float(plan["fps"]), {}
    for n, piece in enumerate(pieces, 1):
        if piece.take and (only is None or n in only):
            out |= names(piece, plan.get("jolts", []), fps, tuple(plan["size"]))
    return out


def study(path: Path, by: int = 3) -> dict:
    old = json.loads(path.read_text("utf-8"))
    answer = {}
    with TemporaryDirectory() as folder:
        folder = Path(folder)
        new = recut.convert(path)
        before = film(old, folder)
        answer["pictures"] = len(before)
        answer["same_after_conversion"] = sum(before[n] == one for n, one in film(new, folder).items())
        for title, plan in (("camera on the piece", old), ("camera on the take", new)):
            total = kept = 0
            why, cuts = Counter(), []
            for cut in range(1, len(plan["pieces"])):
                left, right = plan["pieces"][cut - 1:cut + 1]
                if not (left.get("take") and right.get("take")) or right["frames"] <= by:
                    continue
                first = film(plan, folder, (cut, cut + 1))
                after = film(recut.roll(plan, cut, by), folder, (cut, cut + 1))
                stay = 0
                for n, one in after.items():
                    changed = [key for key in one if one[key] != first[n][key]]
                    stay += not changed
                    why.update([" and ".join(changed)] if changed else [])
                cuts.append({"cut": cut, "pictures": len(after), "stay": stay})
                total, kept = total + len(after), kept + stay
            answer[title] = {"cuts": len(cuts), "compared": total, "stay": kept, "share": round(kept / total, 4),
                             "changed_by": dict(why), "each": cuts}
    return answer


if __name__ == "__main__":
    print(json.dumps(study(Path(sys.argv[1])), indent=1))
