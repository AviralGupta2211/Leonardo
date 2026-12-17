"""Counterbalanced timing runs and additional unseen cases. Requires trained ledger."""

import argparse
from pathlib import Path

from leonardo.benchmarks import challenge
from leonardo.improve import digest, improve, write


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--memory", type=Path, required=True)
    opts = parser.parse_args()
    fingerprint = digest(opts.memory)
    opts.out.mkdir(parents=True)
    table = []
    trials = [
        ("transfer", "cold"),
        ("transfer", "warm"),
        ("transfer", "warm"),
        ("transfer", "cold"),
        ("transfer", "serial"),
        ("reverse", "warm"),
        ("reverse", "cold"),
        ("uneven", "warm"),
    ]
    for index, (case, mode) in enumerate(trials, 1):
        name = f"{index:02d}-{case}-{mode}"
        plan = challenge(case, 640, 24, 8)
        result = improve(
            plan,
            opts.out / name,
            memory=opts.memory,
            learn=False,
            use_memory=mode != "cold",
            batch=mode != "serial",
            refine=False,  # preserve the published stage 3 baseline
        )
        if digest(opts.memory) != fingerprint:
            raise RuntimeError("Training ledger was mutated during the comparison")
        chosen = next(t for t in result["takes"] if t["id"] == result["selected"])
        table.append(
            {
                "trial": name,
                "status": result["status"],
                "initial_plan": result["takes"][0]["plan"],
                "selected": chosen["id"],
                "quality": chosen["measurements"],
                "remaining": result["remaining"],
                "takes": len(result["takes"]),
                "totals": result["totals"],
            }
        )
        write(opts.out / "trials.json", table)
        print(name, result["status"], result["totals"]["elapsed_s"], flush=True)


if __name__ == "__main__":
    main()
