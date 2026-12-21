"""Profile scalar lobe error, isolating distribution, weighting and integration costs."""

import argparse
import math
from pathlib import Path
from statistics import median
from time import perf_counter

from .flux_boundary import mass
from .flux_cases import cases, score
from .flux_moments import corrected
from .flux_reference import integrate
from .halo_run import write
from .lathe_disc import disk_lobe


def planar(v, axis, radius, rough):
    if axis[2] <= -radius:
        return 0.0
    return disk_lobe(radius * radius, math.dist((-v[0], -v[1], v[2]), axis) ** 2, 4 * rough**4)


def parameters(group):
    return [(r["v"], r["axis"], r["radius"], r["rough"]) for r in cases(group)]


def measure(fn, items, reps=5):
    result = [fn(*row) for row in items]
    if not all(math.isfinite(x) for x in result):
        raise ValueError("Non-finite lobe")
    times = []
    for _ in range(reps):
        start = perf_counter()
        repeat = [fn(*row) for row in items]
        times.append(perf_counter() - start)
        if result != repeat:
            raise ValueError("Inconsistent evaluation")
    return result, {"times_s": times, "median_s": median(times)}


def group_report(group):
    items = parameters(group)
    ref, timing = measure(integrate, items)
    results = {}
    for name, fn in [
        ("planar", planar),
        ("slope_mass", mass),
        ("moments4", lambda *args: corrected(*args, order=4)),
        ("moments8", corrected),
        ("moments16", lambda *args: corrected(*args, order=16)),
    ]:
        observed, cost = measure(fn, items)
        results[name] = {**cost, "score": score(ref, observed), "values": observed}
    return {"cases": cases(group), "reference": ref, "timing": timing, "results": results}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file", type=Path)
    a = p.parse_args()
    write(a.file, {k: group_report(k) for k in ("tune", "transfer")})
