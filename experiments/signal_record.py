"""Ablate light reconstruction on the original and edited 1080p Forge scenes."""

import argparse
from pathlib import Path

from . import quota_record, relay_run, relay_shader, signal_shader
from .alloy_transfer import build
from .halo_run import write
from .lathe_schema import require


def schedules(budgets, variants):
    """Alternate the order of treatments across the two scenes."""
    for index, budget in enumerate(budgets):
        for shot in ("original", "edit"):
            reverse = bool(index % 2) ^ (shot == "edit")
            for variant in variants[::-1] if reverse else variants:
                yield budget, shot, variant


def kernels(table, dest, budgets, variants, generator, execute):
    for kernel in sorted({quota_record.BUDGETS[b][-1] for b in budgets}):
        calibrated = relay_shader.source(table, kernel)
        for variant in variants:
            path = dest / f"{kernel}-{variant}.metal"
            body = generator(calibrated, variant)
            if execute:
                with path.open("xb") as stream:
                    stream.write(body)
            require(path.read_bytes() == body, "Unexpected shader")


def profile(base, alloy, finish, dest, execute, budgets, variants, generator):
    table = build(alloy)
    if execute:
        dest.mkdir()
    kernels(table, dest, budgets, variants, generator, execute)
    cases = list(schedules(budgets, variants))
    if execute:
        for case in cases:
            relay_run.run(quota_record.arguments(base, finish, dest, *case))
    controls, hashes = quota_record.references(base)
    rows = []
    for case in cases:
        args = quota_record.arguments(base, finish, dest, *case)
        # All arms have uniform primary counts, including the ablations.
        row = quota_record.score(args, controls, "identity")
        print(
            row["name"],
            row["recurrent"],
            round(row["signed_mse"] * 1e6, 2),
            round(row["gpu_s"], 4),
            flush=True,
        )
        rows.append(row)
    require(len({r["device"] for r in rows}) == 1, "Mixed devices")
    kernels(table, dest, budgets, variants, generator, False)
    return {
        "settings": {b: quota_record.BUDGETS[b] for b in budgets},
        "reference_sha256": hashes,
        "results": rows,
    }


def arguments(description):
    p = argparse.ArgumentParser(description=description)
    for key in ("base", "alloy", "finish", "dest", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("--render", action="store_true")
    return p.parse_args()


if __name__ == "__main__":
    a = arguments(__doc__)
    results = profile(
        a.base,
        a.alloy,
        a.finish,
        a.dest,
        a.render,
        tuple(quota_record.BUDGETS),
        signal_shader.VARIANTS,
        signal_shader.source,
    )
    write(a.output, results)
