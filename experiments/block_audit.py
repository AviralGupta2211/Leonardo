"""Apply the literal local SSIM requirement to a frozen complete pair."""

import argparse
import time
from pathlib import Path

from leonardo.studio.runtime import Settings, cpu, read, sha, write

from .studio_evidence import collect
from .study import compare_runs


def replay(a, b, output):
    start, process = time.perf_counter(), cpu()
    identity, plans, settings = [], [], []
    for root in (a, b):
        report = read(root / "report.json")
        if report["status"] not in ("technical_pass", "unresolved"):
            raise ValueError("Incomplete shot")
        take = root / report["selected"]
        cfg = read(take / "settings.json")
        hashes = read(take / "checksums.json")
        Settings(**cfg).check()
        expected = {
            "geometry.json",
            "render.json",
            "plan.json",
            "settings.json",
            "pixels.json",
            "preview.mp4",
            "shot.blend",
        }
        expected.update(f"frames/frame_{i:04}.png" for i in range(1, cfg["frames"] + 1))
        if cfg.get("reuse"):
            expected.add("plate.png")
        if set(hashes) != expected or read(take / "plan.json") != report["plan"]:
            raise ValueError("Incomplete or mismatched evidence")
        cost = next(t for t in report["takes"] if t["take"] == take.name)
        if sha(take / "checksums.json") != cost["evidence"] or any(
            sha(take / f) != h for f, h in hashes.items()
        ):
            raise ValueError("Changed take")
        collect(root)
        identity.append(cost["evidence"])
        plans.append(read(take / "plan.json"))
        settings.append({"reuse": False, **cfg})
    changed = {k for k in settings[0] if settings[0][k] != settings[1].get(k)}
    if (
        plans[0] != plans[1]
        or settings[0].keys() != settings[1].keys()
        or changed not in ({"samples"}, {"reuse"})
    ):
        raise ValueError("Expected a matched single-variable comparison")
    w = cfg["width"]
    metrics = compare_runs(a, b, cfg["frames"], w, variable=min(changed))
    result = {
        "metrics": metrics,
        "hashes": identity,
        "variable": min(changed),
        "audit_s": time.perf_counter() - start,
        "cpu_s": cpu() - process,
    }
    write(output, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("control", "candidate", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    r = replay(args.control, args.candidate, args.out)
    print(r["metrics"]["protocol_passed"], r["metrics"]["min_block_ssim"])


if __name__ == "__main__":
    main()
