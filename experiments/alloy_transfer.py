"""Substitute the calibrated radial response in a private copy of the Metal program."""

import argparse
import math
import struct
from pathlib import Path

from .halo_run import digest
from .lathe_record import matches, read
from .lathe_schema import require

HERE = Path(__file__).resolve().parent
SIZE = 16384
LOW = "            float t=length(q)*420;"
HIGH = "        }\n        if(!depth)"
LOOKUP = """            float t=clamp(length(q)*(16384.0f/1.25f)-0.5f,0.0f,16383.0f);
            uint k=uint(t);
            float noise=mix(float(ringTable[k]),float(ringTable[min(k+1,16383u)]),fract(t));
            rough=clamp(rough+0.12f*(noise-0.5f),0.08f,1.0f);
"""


def source(values):
    require(
        len(values) == SIZE and all(0 <= v <= 1 and math.isfinite(v) for v in values),
        "Invalid table",
    )
    text = (HERE / "alloy_trace.metal").read_text()
    require(text.count(LOW) == text.count(HIGH) == 1, "Unexpected trace shader")
    body = text[: text.index(LOW)] + LOOKUP + text[text.index(HIGH) :]
    lines = [", ".join(f"{x:.9f}h" for x in values[k : k + 8]) for k in range(0, SIZE, 8)]
    declaration = "constant half ringTable[16384]={\n" + ",\n".join(lines) + "\n};\n"
    return body.replace("constant float pi=", declaration + "constant float pi=")


def build(root):
    table = root / "polish" / "table.bin"
    r = read(table.with_name("receipt.json"))
    matches(
        r,
        {
            "bins": SIZE,
            "radius": [0, 1.25],
            "table_sha256": digest(table),
            "source_sha256": digest(root / "design" / "original.blend"),
            "extract_sha256": digest(HERE / "alloy_extract.py"),
            "script_sha256": digest(HERE / "alloy_polish.py"),
        },
    )
    require(
        r["checks"]["reverse_max_abs"] <= r["checks"]["tolerance"], "Reverse calibration failed"
    )
    return source(struct.unpack(f"<{SIZE}f", table.read_bytes())).encode()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    a = p.parse_args()
    with (a.root / "radial.metal").open("xb") as stream:
        stream.write(build(a.root))
