"""Build, validate and serialize an original Lathe design or its revised copy."""

import argparse
import json
from pathlib import Path
from time import perf_counter

from . import lathe_ceramic, lathe_vinyl
from .lathe_schema import validate

DESIGNS = {"vinyl": lathe_vinyl.build, "tea": lathe_ceramic.build}


def design(key, edit=False):
    d = validate(DESIGNS[key](edit))
    return (json.dumps(d, allow_nan=False, separators=(",", ":")) + "\n").encode()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("key", choices=DESIGNS)
    p.add_argument("file", type=Path)
    p.add_argument("--edit", action="store_true")
    a = p.parse_args()
    start = perf_counter()
    raw = design(a.key, a.edit)
    with a.file.open("xb") as out:
        out.write(raw)
    print(a.file.name, len(raw), "bytes", round(perf_counter() - start, 5), "s")
