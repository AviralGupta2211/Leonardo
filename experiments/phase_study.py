"""Score frozen image-only decisions against preregistered labels."""

import argparse
import json
from math import remainder, tau
from pathlib import Path
from time import perf_counter

from . import phase_observer as observer
from . import take_metrics
from .meridian_run import frame_digest
from .phase_batch import HERE, save, sha
from .phase_challenge import CASES

PROBE = [1, 48, 96]
FULL = list(range(1, 97))


def load(path):
    return json.loads(path.read_text())


def require(value):
    if not value:
        raise ValueError("mismatched study inputs")


def score(rows, truth):
    result = []
    require(set(truth) == {r["wheel"] for r in rows})
    for row in rows:
        offset = truth[row["wheel"]]
        expected = "aligned" if offset == 0 else "slip"
        if row["decision"] == "unknown":
            outcome = "abstain"
        elif row["decision"] == expected:
            outcome = "correct"
        else:
            outcome = "miss" if expected == "slip" else "false_alarm"
        error = None if row["error"] is None else remainder(row["error"] - offset, 1)
        result.append({**row, "true_shift": offset, "inference_error": error, "result": outcome})
    return result


def summarize(entries):
    data = [r for entry in entries for r in entry["decisions"]]
    return {
        "checks": len(data),
        "positive": sum(r["true_shift"] != 0 for r in data),
        **{
            k: sum(r["result"] == k for r in data)
            for k in ("correct", "miss", "false_alarm", "abstain")
        },
        "max_wrapped_error": max(
            (abs(r["inference_error"]) for r in data if r["inference_error"] is not None),
            default=None,
        ),
        "min_amplitude": min(r["amplitude"] for r in data),
    }


def study(gear, root):
    start = perf_counter()
    audits = load(gear / "trial.json")["projects"]
    trials = root / "cases"
    generated = load(trials / "batch.json")
    require(generated["cases"] == {k: list(v) for k, v in CASES.items()})
    require(generated["worker_sha256"] == sha(HERE / "phase_challenge.py"))
    report = {
        "batch": generated,
        "renders": {},
        "calibrations": {},
        "sources": {},
        "observer_sha256": sha(HERE / "phase_observer.py"),
        "camera_sha256": sha(HERE / "phase_camera.py"),
    }
    cameras = {}
    specs = {}
    for key in ("repair", "variation", "edit"):
        calibration = root / f"{key}.json"
        record = load(calibration)
        require(
            record["blend_sha256"]
            == audits[key]["audit"]["blend_sha256"]
            == sha(gear / f"{key}.blend")
        )
        require(record["frames"] == FULL and len(record["matrices"]) == 96)
        cameras[key] = record["matrices"]
        report["calibrations"][key] = sha(calibration)
        source = gear / f"{key}.json"
        require(sha(source) == audits[key]["audit"]["plan_sha256"])
        specs[key] = observer.compact(load(source))
        report["sources"][key] = sha(source)

    groups = {
        "development": [],
        "transfer_clean": [],
        "held_out_cases": [],
        "clean_motion": [],
        "one_frame_late": [],
    }
    observe_s = 0.0

    def inspect(label, folder, project, expected_hash, group, shift=None):
        nonlocal observe_s
        full = group == "clean_motion"
        frames = FULL if full else PROBE
        size = (1920, 1080) if full else (640, 360)
        info = load(folder / "receipt.json")
        require(
            info["project_sha256"] == expected_hash
            and info["probe"] == (not full)
            and info["frame_count"] == len(frames)
            and info["height"] == size[1]
            and info["samples"] == (32 if full else 16)
            and info["seed"] == 37
            and info["gpu_denoise_requested"]
        )
        require(info["frames_digest"] == frame_digest(folder, [(f, None) for f in frames]))
        report["renders"][label] = info
        spec = specs[project]
        truth = {w["id"]: 0 for w in spec["wheels"]}
        if shift:
            truth[shift[0]] = shift[1]
        for frame in frames:
            image = take_metrics._read(folder / f"frame_{frame:04d}.png", size)
            matrix = cameras[project][frame - 1]

            def run(target, bucket, actual, image=image, matrix=matrix, frame=frame):
                nonlocal observe_s
                tick = perf_counter()
                rows = observer.observe(image, matrix, spec, target)
                observe_s += perf_counter() - tick
                groups[bucket].append(
                    {
                        "sample": label,
                        "frame": frame,
                        "target": target,
                        "decisions": score(rows, actual),
                    }
                )

            run(frame, group, truth)
            if full and frame < 96:
                # Keep the RGB and camera aligned, change only the motion requested.
                late = {w["id"]: -w["omega"] * w["teeth"] / (95 * tau) for w in spec["wheels"]}
                run(frame + 1, "one_frame_late", late)
        require(info["frames_digest"] == frame_digest(folder, [(f, None) for f in frames]))

    for name in ("original", "fault", "repair", "edit", "variation"):
        project = "repair" if name in ("original", "fault") else name
        group = "development" if name in ("original", "fault") else "transfer_clean"
        expected = audits[name]["audit"]["blend_sha256"]
        require(expected == sha(gear / f"{name}.blend"))
        inspect(
            name,
            gear / (name + "-probe"),
            project,
            expected,
            group,
            ("output", 0.5) if name == "fault" else None,
        )

    for letter, (project, wheel, change) in CASES.items():
        row = generated["rows"][letter]
        require(row["source_sha256"] == audits[project]["audit"]["blend_sha256"])
        require(row["copy_sha256"] == sha(trials / f"{letter}.blend"))
        inspect(
            letter, trials / letter, project, row["copy_sha256"], "held_out_cases", (wheel, change)
        )
    inspect(
        "motion",
        gear / "motion",
        "repair",
        audits["repair"]["audit"]["blend_sha256"],
        "clean_motion",
    )
    report["groups"] = groups
    report["summary"] = {name: summarize(rows) for name, rows in groups.items()}
    report["observe_s"] = observe_s
    report["study_s"] = perf_counter() - start
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gear", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    a = parser.parse_args()
    result = study(a.gear, a.root)
    save(a.out, result)
    print(json.dumps(result["summary"], indent=2))
