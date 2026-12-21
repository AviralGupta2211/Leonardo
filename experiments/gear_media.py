"""Audit rendered gear projects and create a 24 fps viewing copy."""

import argparse
import json
import os
import tempfile
from pathlib import Path
from time import perf_counter

from PIL import ImageChops, ImageStat

from . import paper_series, take_metrics
from .gear_trial import digest, save
from .meridian_run import frame_digest

PROBE = (1, 48, 96)


def check(row, expected, tag, samples, h, probe):
    if (
        row["project_sha256"] != expected
        or row["height"] != h
        or row["samples"] != samples
        or row["probe"] != probe
        or row["seed"] != 37
        or not row["moving"]
        or not row["gpu_denoise_requested"]
        or row["frame_count"] != (3 if probe else 96)
        or not row["process_wall_s"] > 0
    ):
        raise ValueError(f"inconsistent {tag}")


def read(path):
    return json.loads(path.read_text())


def error(a, b):
    return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3


def measure(folder, dest, h, samples):
    start = perf_counter()
    trial = read(folder / "trial.json")
    projects = trial["projects"]
    renders = {}

    def verify(tag, key, probe):
        path = folder / tag
        row = read(path / "receipt.json")
        project = projects[key]["audit"]["blend_sha256"]
        if digest(folder / (key + ".blend")) != project:
            raise ValueError("project changed")
        check(row, project, tag, 16 if probe else samples, 360 if probe else h, probe)
        frames = PROBE if probe else range(1, 97)
        if row["frames_digest"] != frame_digest(path, [(f, None) for f in frames]):
            raise ValueError("render changed")
        renders[tag] = row
        return path

    names = ("original", "fault", "repair", "edit", "variation")
    inputs = {name: verify(name + "-probe", name, True) for name in names}
    changes = []
    for f in PROBE:
        frame = f"frame_{f:04d}.png"
        images = {
            name: take_metrics._read(path / frame, (640, 360)) for name, path in inputs.items()
        }
        base = images["original"]
        fault = error(base, images["fault"])
        repair = error(base, images["repair"])
        if not 0 <= repair < fault:
            raise ValueError("phase repair did not improve the original image match")
        changes.append({"frame": f, "fault_mae_codes": fault, "repair_mae_codes": repair})
    path = verify("motion", "repair", False)
    take_metrics._timeline(path)
    size = (h * 16 // 9, h)
    dest.mkdir()
    movie = dest / "Nocturne.mp4"
    with tempfile.TemporaryDirectory(dir=dest) as work:
        raw = Path(work) / "frames.rgb"
        tmp = Path(work) / "movie.mp4"
        previous = None
        deltas = []
        with raw.open("xb") as stream:
            for f in range(1, 97):
                image = take_metrics._read(path / f"frame_{f:04d}.png", size)
                stream.write(image.tobytes())
                if previous:
                    deltas.append(error(previous, image))
                previous = image
        if min(deltas) <= 0:
            raise ValueError("duplicate consecutive frames")
        timing, video = paper_series._encode(raw, tmp, size, 96)
        os.link(tmp, movie)
    verify("motion", "repair", False)
    save(
        dest / "media.json",
        {
            "trial_sha256": digest(folder / "trial.json"),
            "renders": renders,
            "render_s": sum(r["process_wall_s"] for r in renders.values()),
            "probe_errors": changes,
            "consecutive_mae_codes": [min(deltas), max(deltas)],
            "encode": timing,
            "video": video,
            "movie_sha256": digest(movie),
            "postprocess_s": perf_counter() - start,
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--height", type=int, choices=(360, 720, 1080), default=720)
    parser.add_argument("--samples", type=int, default=16)
    a = parser.parse_args()
    measure(a.folder, a.dest, a.height, a.samples)
