"""Build revised copies. Preserve the four initial designs and their motions."""

import argparse
import json
from pathlib import Path

from .lathe_design import design
from .lathe_record import SUBJECTS
from .lathe_refine import refine
from .lathe_schema import validate


def revised(name):
    d = json.loads(design(*SUBJECTS[name]))
    r = validate(refine(d))
    return (json.dumps(r, allow_nan=False, separators=(",", ":")) + "\n").encode()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("name", choices=SUBJECTS)
    p.add_argument("path", type=Path)
    a = p.parse_args()
    data = revised(a.name)
    with a.path.open("xb") as f:
        f.write(data)
    print(a.name, len(data), len(json.loads(data)["objects"]))
