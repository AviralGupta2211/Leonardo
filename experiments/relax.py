"""Synthesize compact, monotone release laws. Execute all candidates inside Capsule."""

import hashlib
import itertools
import json
import math
import time
from pathlib import Path


def solve(columns, target):
    """Two passes of modified Gram-Schmidt. Reject near-dependent supports."""
    n = len(columns)
    q = []
    r = [[0.0] * n for _ in range(n)]

    def dot(a, b):
        return math.fsum(x * y for x, y in zip(a, b, strict=True))

    for j, column in enumerate(columns):
        v = list(column)
        for _ in range(2):
            for i, u in enumerate(q):
                a = dot(u, v)
                r[i][j] += a
                v = [x - a * y for x, y in zip(v, u, strict=True)]
        norm = math.sqrt(dot(v, v))
        if norm < 1e-8:
            return None
        r[j][j] = norm
        q.append([x / norm for x in v])
    result = [0.0] * n
    for i in reversed(range(n)):
        result[i] = (dot(q[i], target) - dot(r[i], result)) / r[i][i]
    return result


def term(power, rate):
    # All functions vanish at 0 and increase on x >= 0.
    block = ["x"] + ["x", "*"] * (power - 1)
    if rate:
        block += [1, rate, "x", "*", "+", "/"]
    return block


def propose(xs, ys, guide="neutral", weight="balanced", budget=192):
    """Fit the residual in reciprocal space using nonnegative coefficients.

    A and B emphasize pure powers and saturating terms respectively. C shares
    the neutral support order. No validation positions or errors enter this fit.
    """
    if (
        len(xs) != len(ys)
        or len(xs) < 4
        or any(not 0 <= x <= 4 for x in xs)
        or any(not 0 < y <= 1 for y in ys)
    ):
        raise ValueError("Invalid calibration points")
    if guide not in ("A", "B", "C", "neutral") or weight not in ("A", "B", "C", "balanced"):
        raise ValueError("Unknown prior")
    if not 1 <= budget <= 255:
        raise ValueError("Invalid search budget")
    basis = [(p, r) for p in range(1, 5) for r in (0, 0.125, 0.5, 1, 2, 4, 8)]

    def order(support):
        rates = sum(bool(r) for _, r in support)
        bias = {"A": rates, "B": len(support) - rates}.get(guide, 0)
        # Stable shuffling within complexity levels, independent of platform hashing.
        tie = hashlib.sha256(repr(support).encode()).hexdigest()
        return (len(support), bias, tie)

    amp = {"A": -0.5, "B": 0.5, "C": 0, "balanced": 0}[weight]
    w = [y * y * (1 + x) ** amp for x, y in zip(xs, ys, strict=True)]
    target = [(1 / y - 1) * z for y, z in zip(ys, w, strict=True)]
    cols = {b: [z * x ** b[0] / (1 + b[1] * x) for x, z in zip(xs, w, strict=True)] for b in basis}
    out = []
    examined = 0
    # Cover several expression sizes even with a small budget.
    for n, quota in [(1, 28), (2, 65), (3, 65), (4, 34)]:
        filled = 0
        for support in sorted(itertools.combinations(basis, n), key=order):
            examined += 1
            coeff = solve([cols[b] for b in support], target)
            if not coeff or not all(0 < c <= 1e5 for c in coeff):
                continue
            program = [1, 1]
            for a, (p, r) in zip(coeff, support, strict=True):
                program.extend([a, *term(p, r), "*", "+"])
            program.append("/")
            if len(program) > 63:
                continue
            out.append(program)
            filled += 1
            if len(out) >= budget:
                return out, examined
            if filled >= quota:
                break
    return out, examined


def path(release):
    if len(release) != 60:
        raise ValueError("Expected 60 recovery samples")

    def load(f):
        u = min(1, max(0, (f - 12) / 16))
        return u * u * (3 - 2 * u)

    return [load(f) for f in range(1, 37)] + list(release)


def metric(actual, expected):
    errors = [abs(a - b) for a, b in zip(actual, expected, strict=True)]
    return max(errors), math.sqrt(math.fsum(v * v for v in errors) / len(errors))


def fingerprint(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def select(box, xs, ys, guide, weight):
    tic = time.perf_counter()
    programs, tried = propose(xs, ys, guide, weight)
    if not programs:
        raise RuntimeError("No admissible candidates")
    fit = time.perf_counter() - tic
    curves = box.run(programs, xs)
    ranked = []
    trace = []
    for program, curve in zip(programs, curves, strict=True):
        worst, rms = metric(curve, ys)
        ops = sum(item in ("+", "-", "*", "/") for item in program)
        objective = worst + 0.25 * rms + ops * 0.00001
        ranked.append((objective, fingerprint(program), program))
        trace.append([fingerprint(program), worst, rms, ops])
    value, sha, winner = min(ranked)
    return {
        "basis": guide,
        "weight": weight,
        "examined": tried,
        "executed": len(programs),
        "trace": trace,
        "selection": winner,
        "sha256": sha,
        "objective": value,
        "fit_s": fit,
        "search_s": time.perf_counter() - tic,
    }


def discover(dest, hints=None):
    from .capsule import Capsule
    from .relaxation_check import calibration

    dest.mkdir(parents=True)
    xs, ys = calibration()
    policies = {"offline": ("neutral", "balanced")}
    if hints is not None:
        if hints["calibration"] != fingerprint([xs, ys]):
            raise ValueError("Different calibration for priors")
        basis = hints["deepseek"]["choice"]
        weight = hints["kimi"]["choice"]
        policies.update(
            deepseek=(basis, "balanced"), kimi=("neutral", weight), both=(basis, weight)
        )
    t = time.perf_counter()
    with Capsule() as box:
        proof = box.proof
        if not proof:
            raise ValueError("No isolation evidence")
        arms = {name: select(box, xs, ys, *policy) for name, policy in policies.items()}
    # The standard single relaxation fits its one constant on the calibration grid.
    k = min(
        (i / 1000 for i in range(1, 3001)),
        key=lambda k: metric([math.exp(-k * x) for x in xs], ys)[0],
    )
    record = {
        "arms": arms,
        "proof": proof,
        "single_rate": k,
        "calibration": fingerprint([xs, ys]),
        "hints": hints,
        "search_total_s": time.perf_counter() - t,
    }
    with (dest / "selected.json").open("x") as stream:
        json.dump(record, stream, sort_keys=True, allow_nan=False)
    return fingerprint(record)


def validate(dest, commitment):
    from .capsule import Capsule
    from .relaxation_check import audit, audit_path, calibration, validation_x

    start = time.perf_counter()
    selected = json.loads((dest / "selected.json").read_text())
    if (
        fingerprint(selected) != commitment
        or fingerprint(list(calibration())) != selected["calibration"]
    ):
        raise ValueError("Selection or public data changed")
    arms = selected["arms"]
    grid = validation_x()
    release = [n / 15 for n in range(1, 61)]
    programs = [a["selection"] for a in arms.values()]
    with Capsule() as box:
        if not box.proof:
            raise ValueError("No isolation evidence")
        ys = box.run(programs, grid)
        depths = box.run(programs, release)

    def check(samples, curve):
        trajectory = path(curve)
        score = audit(samples)
        sequence = audit_path(trajectory)
        return {
            "score": score,
            "path_score": sequence,
            "accepted": score["passed"] and sequence["passed"],
            "depths": trajectory,
        }

    results = {
        key: check(samples, curve) for key, samples, curve in zip(arms, ys, depths, strict=True)
    }
    results["instant"] = check([0.0] * len(grid), [0.0] * 60)

    def model(x):
        return math.exp(-selected["single_rate"] * x)

    results["single"] = check(list(map(model, grid)), list(map(model, release)))
    report = {"commitment": commitment, "results": results, "check_s": time.perf_counter() - start}
    with (dest / "validation.json").open("x") as stream:
        json.dump(report, stream, allow_nan=False, indent=2)
    return {
        k: [v["accepted"], v["score"]["rmse"], v["score"]["max_error"]] for k, v in results.items()
    }


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=["discover", "validate"])
    cli.add_argument("dest", type=Path)
    cli.add_argument("--seal")
    cli.add_argument("--hints", type=Path)
    args = cli.parse_args()
    if args.stage == "discover":
        print(discover(args.dest, json.loads(args.hints.read_text()) if args.hints else None))
    else:
        print(json.dumps(validate(args.dest, args.seal)))
