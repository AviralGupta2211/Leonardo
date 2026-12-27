"""Compare per-frame world-from-local mesh transforms in Blender axes and metres."""

import csv
import json
import re
import stat
import sys
from decimal import Decimal, DecimalException, localcontext
from functools import lru_cache
from pathlib import Path

SHAPES = {"Forge": (96, 24, 4, 4), "Iris": (360, 174, 4, 4)}
HEADER = "frame,part,m00,m01,m02,m03,m10,m11,m12,m13,m20,m21,m22,m23"
NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", re.ASCII)
BOUND = 1_000_000
ROW_BYTES = 512
LIMIT = Decimal("0.00002")


def _no_links(path):
    path = path.absolute()
    if any(p.is_symlink() for p in (*reversed(path.parents), path)):
        raise ValueError("Pose paths must not contain symbolic links")


def write(path: Path, matrices) -> None:
    """Write the mesh slice once per stage, in frame then part order."""
    import numpy as np

    if (
        not isinstance(matrices, np.ndarray)
        or matrices.shape not in SHAPES.values()
        or matrices.dtype.kind not in "fiu"
        or not (-BOUND <= float(matrices.min()) and float(matrices.max()) <= BOUND)
        or not np.all(matrices[..., 3, :] == (0, 0, 0, 1))
    ):
        raise ValueError("Expected bounded, finite affine mesh transforms for Forge or Iris")
    _no_links(path)
    with path.open("x", encoding="ascii", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(HEADER.split(","))
        for frame, poses in enumerate(matrices, 1):
            rows = poses[:, :3].astype(float, copy=False).reshape(-1, 12)
            for part, row in enumerate(rows.tolist(), 1):
                writer.writerow((frame, f"Part{part:03}", *row))


@lru_cache(maxsize=4096)
def _number(s):
    if len(s) > 32 or not NUMBER.fullmatch(s):
        raise ValueError("Expected a decimal pose coefficient")
    value = Decimal(s)
    if abs(value) > BOUND or value.adjusted() < -324:
        raise ValueError("Pose coefficient out of range")
    return value


def _values(stream, frame, part):
    line = stream.readline(ROW_BYTES + 1)
    if len(line) > ROW_BYTES:
        raise ValueError(f"Oversize pose row at frame {frame} {part}")
    row = next(csv.reader([line], strict=True))
    if len(row) != 14 or row[:2] != [str(frame), part]:
        raise ValueError(f"Expected 12 coefficients for frame {frame} {part}")
    return tuple(map(_number, row[2:]))


def check(film: str, reference: Path, observed: Path) -> dict:
    """Raise on malformed evidence. Locate the largest error across both metrics."""
    if film not in SHAPES:
        raise ValueError("Expected Forge or Iris")
    frames, parts = SHAPES[film][:2]
    rows = frames * parts
    max_bytes = ROW_BYTES * (rows + 1)
    for path in (reference, observed):
        _no_links(path)
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > max_bytes:
            raise ValueError("Expected bounded regular pose CSVs without links")
    if reference.samefile(observed):
        raise ValueError("Expected distinct pose CSVs")

    zero = maximum = translation2 = peak = Decimal(0)
    worst = {}
    try:
        # Keep squared differences exact even at the inclusive limit with subnormal inputs.
        with (
            localcontext(prec=750),
            reference.open(encoding="ascii", newline="") as left,
            observed.open(encoding="ascii", newline="") as right,
        ):
            if any(s.readline(ROW_BYTES).rstrip("\r\n") != HEADER for s in (left, right)):
                raise ValueError("Expected the exact pose header")
            for frame in range(1, frames + 1):
                for index in range(1, parts + 1):
                    part = f"Part{index:03}"
                    x, y = _values(left, frame, part), _values(right, frame, part)
                    if x == y:
                        continue
                    delta = [zero if u == v else abs(u - v) for u, v in zip(x, y, strict=True)]
                    maximum = max(maximum, *delta)
                    translation2 = max(translation2, sum(d * d for d in delta[3::4]))
                    score = max(maximum * maximum, translation2)
                    if score > peak:
                        peak, worst = score, {"frame": frame, "part": part}
            if left.read(1) or right.read(1):
                raise ValueError("Extra pose rows")
    except (csv.Error, UnicodeError, DecimalException) as exc:
        raise ValueError("Malformed pose CSV") from exc
    return {
        "passed": peak <= LIMIT * LIMIT,
        "rows": rows,
        "max_matrix": float(maximum),
        "max_translation_m": float(translation2.sqrt()),
        "worst": worst,
    }


if __name__ == "__main__":
    try:
        if len(sys.argv) != 4:
            raise ValueError("Expected FILM REFERENCE.csv OBSERVED.csv")
        report = check(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
    except (OSError, ValueError) as exc:
        message = "Cannot read pose files" if isinstance(exc, OSError) else str(exc)
        print(json.dumps({"passed": False, "error": message}))
        sys.exit(2)
    print(json.dumps(report, allow_nan=False))
    sys.exit(0 if report["passed"] else 1)
