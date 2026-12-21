"""Recheck Interval controls and spatial differences on three distinct poses per layout."""

import argparse
from pathlib import Path
from types import SimpleNamespace

from . import alloy_control, interval_run, take_metrics
from .halo_run import digest, write
from .lathe_record import durations, matches
from .lathe_schema import require

MODES = (
    "native",
    "full",
    "fixed",
    "track",
    "slide",
    "interval",
    "repeat",
    "uniform",
    "uniform-track",
)


def configuration(label, library):
    require(label in MODES, "Unknown arm")
    mode = {"repeat": "full", "uniform": "full", "uniform-track": "track"}.get(label, label)
    return SimpleNamespace(
        mode=mode,
        height=1080,
        seed=37,
        samples=8,
        frames="1,48,96",
        adaptive=0.0 if label.startswith("uniform") else 0.05,
        oidn=library,
        penalty=None,
    )


def difference(root, left, right):
    scores = []
    for frame in (1, 48, 96):
        a, b = (
            take_metrics._read(root / key / f"frame_{frame:04d}.png", (1920, 1080))
            for key in (left, right)
        )
        # No temporal score on nonconsecutive frames.
        record, _ = take_metrics._measure(frame, a, b, None)
        scores.append(record)
    return scores


def shot(design, root, name, library):
    stage = root / "stage"
    build, worker = interval_run._read_worker(stage)
    matches(worker["job"], {"mode": "build", **alloy_control.inputs(design, name)})
    matches(build, {"derived": digest(stage / "interval.blend")})
    arms = {}
    for label in MODES:
        job = interval_run._build_job(configuration(label, library), stage)
        data = interval_run.checked(root / label)
        matches(data, {"job": job, "unique_rgb": 3})
        durations(
            [data["plan_s"], *(row["seconds"] for row in data["writes"])], data["worker"]["wall_s"]
        )
        arms[label] = data
    records = []
    for label, data in arms.items():
        reference = "uniform" if label.startswith("uniform") else "full"
        record = interval_run.compare(arms[reference], data)
        record["label"] = label
        record["linear_control"] = reference
        record["probes_vs_control"] = difference(root, reference, label)
        if reference == "full":
            record["probes_vs_native"] = difference(root, "native", label)
        record["writes"] = data["writes"]
        record["worker"] = data["worker"]
        record["plan_s"] = data["plan_s"]
        record["result_sha256"] = digest(root / label / "result.json")
        records.append(record)
        print(
            name,
            label,
            round(record["wall_s"], 4),
            round(record["fraction"], 3),
            record["matched_linear_and_rgb"],
            round(min(m["min_block_ssim"] for m in record["probes_vs_control"]), 6),
            flush=True,
        )
    return {
        "shot": name,
        "source": worker["job"]["project"],
        "project": build["derived"],
        "build_s": build["wall_s"],
        "native": arms["native"]["settings"],
        "external": arms["full"]["settings"],
        "oidn_sha256": digest(library),
        "arms": records,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("design", "root", "library", "output"):
        p.add_argument(key, type=Path)
    a = p.parse_args()
    write(a.output, {n: shot(a.design, a.root / n, n, a.library) for n in ("original", "edit")})
