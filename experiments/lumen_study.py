"""Collect path-free Lumen measurements. No study or qualification verdict is inferred."""

import argparse
import json
from pathlib import Path
from statistics import fmean

from .lumen_risk import recommend
from .lumen_run import save, sha
from .lumen_score import _load

PAIRS = {
    "full12": ["fixed12", "preview", "grid12"],
    "target": ["full4", "full12", "full32", "seed96"],
    "hd_full": ["hd_dyn", "hd_fix", "hd_seed", "hd_grid", "fulladapt"],
    "fulladapt": ["gridadapt", "fixadapt"],
    "take-full": ["take-aligned", "take-fixed", "take-locked"],
    "brass-full": ["brass-grid"],
}


def collect(root):
    runs, scores, pilots = {}, {}, []
    for ref, comparisons in PAIRS.items():
        for name in [ref, *comparisons]:
            if name in runs:
                continue
            folder = root / name
            r = _load(folder)
            if (
                sha(root / ("brass.blend" if name.startswith("brass-") else "mark1.blend"))
                != r["project"]
            ):
                raise ValueError(f"Project changed for {name}")
            for frame in r["writes"]:
                if sha(folder / f"frame_{frame['frame']:04d}.png") != frame["sha256"]:
                    raise ValueError("Frame changed")
            receipt = sha(folder / "result.json")
            writes = r.pop("writes")
            r.update(
                result_sha256=receipt,
                mean_write_s=fmean(row["seconds"] for row in writes),
                frame_sha256=[row["sha256"] for row in writes],
            )
            if name.startswith("take-"):
                if r["frames"] != list(range(1, 97)):
                    raise ValueError("Truncated take")
                video = json.loads((folder / "delivery.json").read_text())
                if video["render_sha256"] != receipt or video["movie_sha256"] != sha(
                    folder / "Lumen.mp4"
                ):
                    raise ValueError("Mismatched movie")
                r["delivery"] = video
            runs[name] = r
        for test in comparisons:
            key = ref + "-" + test
            score = json.loads((root / (key + ".json")).read_text())
            if (
                score["reference_sha256"] != runs[ref]["result_sha256"]
                or score["candidate_sha256"] != runs[test]["result_sha256"]
            ):
                raise ValueError("Comparison changed")
            if ref == "target" and test.startswith("full"):
                pilots.extend(score["frames"])
            if score["full_take"]:
                del score["frames"]
            del score["diagnostics"]
            scores[key] = score
    return {
        "runs": runs,
        "scores": scores,
        "forecast": recommend(pilots, [4, 8, 12, 16, 24, 32, 48, 64, 96, 128]),
        "saved_frames": sum(len(r["frames"]) for r in runs.values()),
        "render_sum_s": sum(r["wall_s"] for r in runs.values()),
        "compare_sum_s": sum(s["wall_s"] for s in scores.values()),
        "export_sum_s": sum(r["delivery"]["export_s"] for r in runs.values() if "delivery" in r),
        "complete_delivery_qualified": False,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    save(args.out, collect(args.root))
