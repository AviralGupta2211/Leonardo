"""Compare Z-up meters and top-left pixels for every landmark in both edits."""

import csv
import json
import math
import re
import sys
from bisect import bisect_right
from decimal import ROUND_UP, Context, Decimal, DecimalException, localcontext
from pathlib import Path

from .media import plan

FIELDS = ("edit", "frame", "lens", "part", "vertex", "x_m", "y_m", "z_m", "u_px", "v_px")
LIMITS = {"world_m": Decimal("0.00002"), "screen_px": Decimal("0.1")}
NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", re.ASCII)


def _samples(stream, spec, source):
    reader = csv.reader(stream, strict=True)
    if next(reader, None) != list(FIELDS):
        raise ValueError(f"{source} requires the exact landmark header")
    width, height = spec["size"]
    last = 24 if spec["film"] == "Forge" else 174
    parts = {f"Part{i:03}" for i in range(1, last + 1)}
    for edit, cuts in (("Original", spec["cuts"]), ("Revision", spec["revised"])):
        for frame in range(1, spec["frames"] + 1):
            lens = f"Lens{bisect_right(cuts, frame):02}"
            seen = set()
            for _ in range(8):
                where = f"{source} row {reader.line_num + 1}"
                row = next(reader, [])
                if len(row) != len(FIELDS) or row[:3] != [edit, str(frame), lens]:
                    raise ValueError(f"{where} expected ten fields for {edit} {frame} {lens}")
                part, vertex = row[3:5]
                if part not in parts or not re.fullmatch(r"0|[1-9][0-9]*", vertex):
                    raise ValueError(f"{where} invalid part or vertex")
                point = part, int(vertex)
                if point in seen:
                    raise ValueError(f"{where} duplicate landmark")
                seen.add(point)
                if not all(NUMBER.fullmatch(s) for s in row[5:]):
                    raise ValueError(f"{where} expected decimal coordinates")
                coords = tuple(map(Decimal, row[5:]))
                if not all(map(math.isfinite, coords)):
                    raise ValueError(f"{where} nonfinite coordinate")
                u, v = coords[3:]
                if source == "reference" and not (0 <= u <= width and 0 <= v <= height):
                    raise ValueError(f"{where} outside the reference image")
                yield (edit, frame, lens, *point), coords
    if next(reader, None) is not None:
        raise ValueError(f"{source} has extra rows")


def check(film: str, reference: Path, observed: Path) -> dict:
    """Raise ValueError for invalid evidence. Report both maxima even when a limit fails."""
    spec = plan(film)
    for path in (reference.absolute(), observed.absolute()):
        if any(p.is_symlink() for p in (*reversed(path.parents), path)) or not path.is_file():
            raise ValueError("Expected regular CSV files without symlinks")
    if reference.samefile(observed):
        raise ValueError("Expected distinct reference and observed files")

    maxima = dict.fromkeys(LIMITS, Decimal(0))
    worst = {}
    rows = 0
    try:
        # Enough digits to square differences across the binary64 CSV range (1e-324 to
        # 1e308). Round away from zero so smaller residuals cannot hide a failed limit.
        with (
            localcontext(Context(prec=1400, rounding=ROUND_UP)),
            reference.open(encoding="utf-8", newline="") as left,
            observed.open(encoding="utf-8", newline="") as right,
        ):
            baseline = _samples(left, spec, "reference")
            measured = _samples(right, spec, "observed")
            for (key, a), (match, b) in zip(baseline, measured, strict=True):
                rows += 1
                if key != match:
                    raise ValueError(f"Landmark identity mismatch at row {rows + 1}")
                squares = [(x - y) ** 2 for x, y in zip(a, b, strict=True)]
                for name, squared in (
                    ("world_m", sum(squares[:3])),
                    ("screen_px", sum(squares[3:])),
                ):
                    if squared > maxima[name]:
                        maxima[name] = squared
                        worst[name] = dict(zip(FIELDS[:5], key, strict=True))
            passed = all(maxima[k] <= limit**2 for k, limit in LIMITS.items())
            distances = {k: float(squared.sqrt()) for k, squared in maxima.items()}
    except (csv.Error, UnicodeError, DecimalException) as error:
        raise ValueError("Malformed landmark CSV or numeric value") from error
    if not all(map(math.isfinite, distances.values())):
        raise ValueError("Landmark distance exceeds float range")
    return {"rows": rows, **distances, "passed": passed, "worst": worst}


def main():
    try:
        if len(sys.argv) != 4:
            raise ValueError("Expected FILM REFERENCE.csv OBSERVED.csv")
        report = check(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
    except (OSError, ValueError) as error:
        message = "Cannot read landmark files" if isinstance(error, OSError) else str(error)
        print(json.dumps({"passed": False, "error": message}))
        return 2
    print(json.dumps(report, allow_nan=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
