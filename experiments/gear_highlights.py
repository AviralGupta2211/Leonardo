"""Compare pre- and post-adjustment highlight counts in the original data."""

import argparse
import json
from pathlib import Path

from experiments import take_metrics
from experiments.gear_trial import digest, save
from experiments.meridian_run import frame_digest


def describe(folder):
    trial = json.loads((folder / "trial.json").read_text())
    rows = {}
    probes = [1, 48, 96]
    for key, row in trial["projects"].items():
        p = folder / (key + "-probe")
        render = json.loads((p / "receipt.json").read_text())
        if (
            row["audit"]["blend_sha256"] != render["project_sha256"]
            or digest(folder / f"{key}.blend") != render["project_sha256"]
            or render["frames_digest"] != frame_digest(p, [(f, None) for f in probes])
            or not render["probe"]
            or render["samples"] != 16
        ):
            raise ValueError("inconsistent probe")
        rows[key] = render
    highlights = []
    for frame in probes:
        name = folder / "repair-probe" / f"frame_{frame:04d}.png"
        y = take_metrics._read(name, (640, 360)).convert("L")
        highlights.append(sum(y.histogram()[250:]) / (640 * 360))
    return {
        "trial_sha256": digest(folder / "trial.json"),
        "project_s": trial["elapsed_s"],
        "probes": rows,
        "probe_s": sum(v["process_wall_s"] for v in rows.values()),
        "repair_luma_at_least_250_fraction": highlights,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pilot", type=Path)
    parser.add_argument("final", type=Path)
    parser.add_argument("output", type=Path)
    a = parser.parse_args()
    save(a.output, {"pilot": describe(a.pilot), "final": describe(a.final)})
