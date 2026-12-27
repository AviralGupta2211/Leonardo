"""Test whether an optional operator track reaches the pictures. This is not a preference test."""

import argparse
import json
import shutil
import subprocess
import wave
from pathlib import Path

import cv2
import numpy as np

from . import delivery, edit
from .finish import require, sha
from .temporal import _read

FRAMES = range(61, 133)


def track(off, on):
    """Forward and backward corner matches between takes at the same instant."""
    xy = cv2.goodFeaturesToTrack(off, 400, 0.005, 16, blockSize=7)
    require(xy is not None and len(xy) >= 24, "too few features")

    def flow(a, b, points):
        return cv2.calcOpticalFlowPyrLK(a, b, points, None, winSize=(25, 25), maxLevel=1)

    other, found, _ = flow(off, on, xy)
    back, returned, _ = flow(on, off, other)
    keep = (found & returned).reshape(-1).astype(bool)
    keep &= np.linalg.norm((back - xy).reshape(-1, 2), axis=1) <= 0.25
    delta = (other - xy).reshape(-1, 2)[keep]
    require(len(delta) >= 24, "insufficient consistent tracks")
    return {"count": len(delta), "median_px": np.median(delta, axis=0).tolist()}


def score(expected, measured):
    expected, measured = (np.asarray(a, dtype="d") for a in (expected, measured))
    for array in (expected, measured):
        require(array.shape == (72, 2) and np.isfinite(array).all(), "invalid motion")
    error = np.linalg.norm(measured - expected, axis=1)
    rms = float(np.sqrt(np.mean(error**2)))
    p95 = float(np.percentile(error, 95))
    return {
        "rms_px": rms,
        "p95_px": p95,
        "peak_error_px": float(error.max()),
        "worst_frame": 61 + int(error.argmax()),
        "peak_measured_px": float(np.linalg.norm(measured, axis=1).max()),
        "ok": rms <= 0.35 and p95 <= 0.55,
    }


def summarize(expected, rows):
    measured = np.array([row["median_px"] for row in rows])
    actual = score(expected, measured)
    static = score(expected, np.zeros_like(measured))
    reversed_sign = score(expected, -measured)
    count = min(row["count"] for row in rows)
    return {
        "min_tracks": count,
        "motion": actual,
        "no_motion": static,
        "wrong_sign": reversed_sign,
        "ok": count >= 24 and actual["ok"] and not static["ok"] and not reversed_sign["ok"],
    }


def clip(src, dest):
    edit.regular(src)
    with wave.open(str(src), "rb") as reader:
        require(reader.getparams()[:4] == (2, 2, 48000, 720000), "bad mix")
        reader.setpos(120000)
        samples = reader.readframes(144000)
        require(len(samples) == 576000, "truncated audio")
    with dest.open("xb") as file, wave.open(file, "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(48000)
        out.writeframes(samples)


def source(root, report, gain):
    edit.regular(report)
    edit.regular(root / "scene.json")
    rig = json.loads(report.read_text())
    meta = json.loads((root / "scene.json").read_text())
    require(
        rig["passed"]
        and rig["sha256"] == meta["sha256"] == sha(root / "Scene.blend")
        and rig["motion"]["gain"] == meta["gain"] == gain
        and meta["samples"] == 144
        and meta["width"] == 1920,
        "wrong focus rig",
    )
    return meta, rig["motion"]["median_delta_px_from_frame_61"]


def extract(root, dest, scene):
    src = root / "Plates/02"
    require(not src.is_symlink() and not src.parent.is_symlink(), "linked plate folder")
    dest.mkdir()
    seconds = 0
    devices = set()
    for index, frame in enumerate(FRAMES, 1):
        name = src / f"{frame:04}.png"
        receipt = name.with_suffix(".json")
        edit.regular(receipt)
        row = json.loads(receipt.read_text())
        require(
            (row["scene"], row["shot"], row["frame"], row["sha256"])
            == (scene, 2, frame, sha(name)),
            "focus plate mismatch",
        )
        copy = dest / f"{index:04}.png"
        with name.open("rb") as inp, copy.open("xb") as out:
            shutil.copyfileobj(inp, out)
        require(sha(copy) == row["sha256"], "changed focus plate")
        seconds += row["seconds"]
        devices.add(row["hardware"])
    require(len(devices) == 1, "mixed render devices")
    return seconds, devices.pop()


def decode(movie):
    raw = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-xerror",
            "-protocol_whitelist",
            "file",
            "-f",
            "mov",
            "-i",
            movie,
            "-an",
            "-fps_mode",
            "passthrough",
            "-pix_fmt",
            "gray",
            "-f",
            "rawvideo",
            "-",
        ],
        check=True,
        capture_output=True,
    )
    require(not raw.stderr, "decode error")
    return np.frombuffer(raw.stdout, dtype=np.uint8).reshape(72, 1080, 1920)


def run(studio, rail, studio_rig, rail_rig, dest):
    cv2.setNumThreads(1)
    on, expected = source(studio, studio_rig, 0.012)
    off, still = source(rail, rail_rig, 0)
    require(
        all(on[k] == off[k] for k in ("blender", "sources", "objects"))
        and score(np.zeros((72, 2)), still)["peak_error_px"] <= 0.01,
        "incompatible scenes",
    )
    dest.mkdir(mode=0o700)
    mix = dest / "Mix.wav"
    clip(studio / "Audio/Mix.wav", mix)
    timings = {}
    devices = set()
    for folder, root, scene in (("Track", studio, on), ("Rail", rail, off)):
        seconds, device = extract(root, dest / folder, scene["sha256"])
        devices.add(device)
        timings[folder] = round(seconds, 4)
        delivery.deliver(dest / folder, mix, dest / (folder + "View"), count=72)
    require(len(devices) == 1, "different render devices")

    def gray(folder, index):
        image = _read(dest / folder / f"{index:04}.png")
        return cv2.convertScaleAbs(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), alpha=1 / 257)

    plates = [track(gray("Rail", i), gray("Track", i)) for i in range(1, 73)]
    quiet = decode(dest / "RailView/Iris.mp4")
    moving = decode(dest / "TrackView/Iris.mp4")
    movies = [track(a, b) for a, b in zip(quiet, moving, strict=True)]
    scores = {"plates": summarize(expected, plates), "movies": summarize(expected, movies)}
    result = {
        "studio": on["sha256"],
        "rail": off["sha256"],
        "clip": sha(mix),
        "seconds": timings,
        "scores": scores,
        "ok": all(x["ok"] for x in scores.values()),
    }
    with (dest / "analysis.json").open("x") as f:
        json.dump({"summary": result, "plates": plates, "movies": movies}, f, allow_nan=False)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("studio", "rail", "studio_rig", "rail_rig", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    result = run(args.studio, args.rail, args.studio_rig, args.rail_rig, args.output)
    print(json.dumps(result))
    if not result["ok"]:
        raise SystemExit("Motion check failed. Keep the measurements for inspection.")


if __name__ == "__main__":
    main()
