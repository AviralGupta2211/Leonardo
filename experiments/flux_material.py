"""Stress the nominal finishes of two open designs at the same incident angles."""

import argparse
import hashlib
import json
from pathlib import Path

from .finish_design import revised
from .flux_cases import score
from .flux_moments import corrected
from .flux_reference import integrate
from .flux_study import parameters, planar
from .halo_run import write


def sample(name):
    doc = revised(name)
    materials = json.loads(doc)["materials"]
    floor = {k: v["rough"] for k, v in materials.items()}
    results = {}
    for rough in sorted(set(floor.values())):
        cases = [(v, axis, r, rough) for v, axis, r, _ in parameters("transfer")]
        reference = [integrate(*args) for args in cases]
        results[str(rough)] = {
            "planar": score(reference, [planar(*args) for args in cases]),
            "moments8": score(reference, [corrected(*args) for args in cases]),
        }
    return {"design": hashlib.sha256(doc).hexdigest(), "roughness": floor, "results": results}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    a = p.parse_args()
    write(a.output, {k: sample(k) for k in ("Nightshift", "Satsuma")})
