"""Optionally compare pinned shake_data.py lines 11–18 as text. Never import the upstream module."""

import hashlib
import re
import sys
from pathlib import Path

COPY = Path(__file__).resolve().parents[2] / "experiments/iris/closeup.csv"
EXPECTED = "7e432604e4458c1d133256310cb93f2e03488db9ca579506b4bc29513df7c0b6"


def extract(lines):
    if (
        len(lines) != 8
        or lines[0].strip() != '"THE_CLOSEUP": ("The Closeup", 24.0, {'
        or lines[-1].strip() != "}),"
    ):
        raise ValueError("wrong data section")
    channels = []
    for i, row in enumerate(lines[1:7]):
        field = "location" if i < 3 else "rotation_euler"
        head = f"('{field}', {i % 3}): ["
        text = row.strip()
        if not text.startswith(head) or not text.endswith(", ],"):
            raise ValueError("wrong channel or layout")
        points = text[len(head) : -4].split("), (")
        if len(points) != 439 or not points[0].startswith("(") or not points[-1].endswith(")"):
            raise ValueError("wrong point count or shape")
        points[0], points[-1] = points[0][1:], points[-1][:-1]
        channel = []
        for index, pair in enumerate(points, -1):
            match = re.fullmatch(r"(-?[0-9]+), (-?0\.[0-9]{6})", pair)
            if not match or match[1] != str(index):
                raise ValueError("unexpected token or index")
            value = int(match[2].replace(".", ""))
            if abs(value) >= 100000:
                raise ValueError("unsafe range")
            if 0 <= index < 80:
                channel.append(value)
        channels.append(channel)
    rows = ["x,y,z,rx,ry,rz", *(",".join(map(str, row)) for row in zip(*channels, strict=True))]
    return ("\n".join(rows) + "\n").encode("ascii")


def main():
    source = Path(sys.argv[1])
    if source.is_symlink() or not source.is_file() or source.stat().st_size > 4_000_000:
        raise ValueError("expected a regular local text file")
    with source.open(encoding="utf-8") as stream:
        section = [next(stream) for _ in range(18)][10:18]
    raw = extract(section)
    if hashlib.sha256(raw).hexdigest() != EXPECTED or raw != COPY.read_bytes():
        raise ValueError("motion differs")
    print("All 480 integers match", EXPECTED)


if __name__ == "__main__":
    main()
