"""Exploratory resolution limit using the actual encoded Nocturne movie."""

import argparse
import hashlib
import subprocess
from math import remainder, tau
from pathlib import Path
from time import perf_counter

from PIL import Image

from . import phase_observer as observer
from .phase_batch import HERE, save, sha
from .phase_study import FULL, load, require, score, summarize


def classify(rows, spec, frame):
    clean = score(rows, {w["id"]: 0 for w in spec["wheels"]})
    if frame == 96:
        return clean, []
    # Reuse the same RGB measurement and evaluate the next requested phase.
    # It moves every wheel more than .16 of a pitch in this study.
    shifts = {w["id"]: -w["omega"] * w["teeth"] / (95 * tau) for w in spec["wheels"]}
    expected = []
    for row in rows:
        target = row["nominal"] - shifts[row["wheel"]]
        delta = None if row["measured"] is None else remainder(row["measured"] - target, 1)
        verdict = row["decision"]
        if verdict != "unknown":
            verdict = "slip" if abs(delta) > observer.TOLERANCE else "aligned"
        expected.append({**row, "nominal": target % 1, "error": delta, "decision": verdict})
    return clean, score(expected, shifts)


def measure(movie, spec, matrices, height):
    start = perf_counter()
    size = height * 16 // 9, height
    width = size[0]
    command = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-xerror",
        "-i",
        movie,
        "-map",
        "0:v:0",
        "-vf",
        f"scale={width}:{height}:flags=area",
        "-fps_mode",
        "passthrough",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    raw_hash = hashlib.sha256()
    clean = []
    late = []
    with subprocess.Popen(command, stdout=subprocess.PIPE) as p:
        try:
            for frame in FULL:
                raw = p.stdout.read(width * height * 3)
                require(len(raw) == width * height * 3)
                raw_hash.update(raw)
                image = Image.frombytes("RGB", size, raw)
                rows = observer.observe(image, matrices[frame - 1], spec, frame)
                a, b = classify(rows, spec, frame)
                clean.append({"frame": frame, "decisions": a})
                if b:
                    late.append({"frame": frame, "decisions": b})
            require(not p.stdout.read(1))
        finally:
            p.stdout.close()
    require(p.returncode == 0)

    def compact(entries):
        info = summarize(entries)
        info["unresolved"] = {
            verdict: [sum(r["result"] == verdict for r in e["decisions"]) for e in entries]
            for verdict in ("abstain", "miss", "false_alarm")
            if info[verdict]
        }
        return info

    return {
        "height": height,
        "wall_s": perf_counter() - start,
        "rgb_sha256": raw_hash.hexdigest(),
        "clean": compact(clean),
        "late": compact(late),
    }


def main(gear, root):
    movie = gear / "verified/Nocturne.mp4"
    receipt = load(gear / "verified/media.json")
    require(receipt["movie_sha256"] == sha(movie))
    calibration = load(root / "repair.json")
    require(calibration["blend_sha256"] == receipt["renders"]["motion"]["project_sha256"])
    require(calibration["frames"] == FULL and len(calibration["matrices"]) == 96)
    source = gear / "repair.json"
    require(sha(source) == load(gear / "trial.json")["projects"]["repair"]["audit"]["plan_sha256"])
    spec = observer.compact(load(source))
    reports = [measure(movie, spec, calibration["matrices"], h) for h in (1080, 360, 180, 90, 45)]
    require(sha(movie) == receipt["movie_sha256"])
    return {
        "movie_sha256": receipt["movie_sha256"],
        "observer_sha256": sha(HERE / "phase_observer.py"),
        "camera_sha256": sha(root / "repair.json"),
        "source_sha256": sha(source),
        "results": reports,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gear", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    a = parser.parse_args()
    result = main(a.gear, a.root)
    save(a.out, result)
    for row in result["results"]:
        print(
            row["height"],
            row["wall_s"],
            [(row[k]["correct"], row[k]["abstain"]) for k in ("clean", "late")],
        )
