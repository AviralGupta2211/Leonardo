"""Seeded audio-only controls and a paired ten-second video replay. No external media."""

import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path

import cv2
import numpy as np

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from experiments.iris import delivery

RATE = 48000
LENGTH = RATE * 10
REVIEW = "Review.mp4"
MODES = ((256, False), (384, False), (256, True), (384, True))


def sources():
    """Independent rain, correlated wind, panning foley and anti-phase stress."""
    rng = np.random.default_rng(251)
    t = np.arange(LENGTH) / RATE

    def noise(cutoff):
        f = np.fft.rfftfreq(LENGTH, 1 / RATE)
        envelope = f / np.sqrt(55**2 + f**2) / np.sqrt(1 + (f / cutoff) ** 6)
        wave = np.fft.irfft(np.fft.rfft(rng.normal(size=LENGTH)) * envelope, n=LENGTH)
        return wave / wave.std()

    def master(left, right):
        x = np.column_stack([left, right]) * np.clip(np.minimum(t, 10 - t) * 6, 0, 1)[:, None]
        return np.rint(x * 19500 / abs(x).max()).astype("<i2")

    def rain():
        out = 0.22 * noise(12300) + 0.56 * noise(870)
        for at in rng.integers(2000, LENGTH - 3000, size=257):
            r = np.arange(2400) / RATE
            edge = (1 - np.exp(-r * 1360)) * np.exp(-r * rng.uniform(68, 358))
            out[at : at + len(r)] += rng.normal(size=len(r)) * edge * rng.uniform(0.3, 1.96)
        return out

    a, b = rain(), rain()
    gust = noise(920) * np.interp(t, np.linspace(0, 10, 16), rng.uniform(0.15, 1.05, 16))
    wide = noise(5400)
    pan = np.interp(
        t, [0, 2, 3.5, 5, 6.5, 7.7, 9.5, 10], [0.5, 0.9, 0.08, 0.68, 0.06, 0.38, 0.94, 0.5]
    )
    return {
        "rain": master(a, b),
        "wind": master(gust + 0.05 * a, gust + 0.05 * b),
        "pass": master(wide * np.sqrt(1 - pan), wide * np.sqrt(pan)),
        "mono": master(gust, gust),
        "opposed": master(wide, -wide),
    }


def write_mix(path, signal):
    with path.open("xb") as stream, wave.open(stream, "wb") as audio:
        audio.setparams((2, 2, RATE, 0, "NONE", ""))
        audio.writeframes(signal.tobytes())


def decode(movie):
    data = delivery._ff(*delivery._input(movie, "mov"), "-map", "0:a:0", "-f", "s16le", "-")
    length = len(data) // 4
    if len(data) % 4 or not LENGTH <= length < LENGTH + 1024:
        raise ValueError("unexpected decoded clock")
    return np.frombuffer(data, "<i2").reshape(length, 2)[:LENGTH]


def metrics(source, decoded):
    if source.shape != decoded.shape or source.shape != (LENGTH, 2):
        raise ValueError("clock")
    a, b = source.astype("f8"), decoded.astype("f8")

    def snr(x, y):
        e = np.sum((x - y) ** 2)
        return round(10 * math.log10(np.sum(x**2) / e), 4) if e else None

    def balance(x):
        l, r = (x.reshape(-1, 2000, 2) ** 2).sum(axis=1).T
        return (r - l) / np.maximum(1, r + l)

    return {
        "snr_db": snr(a, b),
        "worst_channel_db": min(
            (q for q in (snr(a[:, c], b[:, c]) for c in (0, 1)) if q is not None), default=None
        ),
        "peak_pcm16_error": int(abs(a - b).max()),
        "stereo_correlation_in": round(float(np.corrcoef(a.T)[0, 1]), 6),
        "stereo_correlation_out": round(float(np.corrcoef(b.T)[0, 1]), 6),
        "peak_balance_error": round(float(abs(balance(a) - balance(b)).max()), 6),
    }


def audio_cases(stage):
    cases = {}
    for i, (label, signal) in enumerate(sources().items()):
        mix = stage / f"{label}.wav"
        write_mix(mix, signal)
        rows = {}
        # Rotate presentation order across inputs so one profile does not always go first.
        order = i % 4
        for kb, split in MODES[order:] + MODES[:order]:
            name = str(kb) + ("-independent" if split else "-auto")
            path = stage / f"{label}-{name}.m4a"
            args = ["-aac_ms", "0", "-aac_is", "0"] if split else []
            then = time.monotonic()
            delivery._ff(
                *delivery._input(mix, "wav"),
                "-c:a",
                "aac",
                "-b:a",
                f"{kb}k",
                *args,
                "-use_editlist",
                "1",
                "-movie_timescale",
                "48000",
                path,
            )
            seconds = time.monotonic() - then
            rows[name] = {
                **metrics(signal, decode(path)),
                "seconds": round(seconds, 5),
                "bytes": path.stat().st_size,
            }
        cases[label] = {"sha256": hashlib.sha256(signal).hexdigest(), "profiles": rows}
    return cases


def pictures(folder):
    folder.mkdir()
    y, x = np.indices((180, 320))
    for f in range(1, 241):
        pulse = np.exp(-((x - 43 - f) ** 2 + (y - 90) ** 2) / 400)
        rgb = 8704 + 17368 * pulse + 11 * x + 32 * y
        image = np.stack((rgb + 25 * y, 1.14 * rgb, rgb + 18 * x), axis=2)
        data = np.rint(image[:, :, ::-1]).astype("uint16")
        if not cv2.imwrite(str(folder / f"{f:04}.png"), data):
            raise ValueError("image creation")


def video_hash(movie):
    return (
        delivery._ff(
            *delivery._input(movie, "mov"),
            "-map",
            "0:v",
            "-c",
            "copy",
            "-f",
            "streamhash",
            "-format_version",
            "1",
            "-",
        )
        .decode()
        .strip()
    )


def pictures_and_sound(stage, native=None):
    frames = stage / "Plates"
    pictures(frames)
    pair = {}
    for profile, name in (("default", "Iris.mp4"), ("independent", REVIEW)):
        out = stage / profile
        args = (frames, stage / "rain.wav", out)
        options = {"count": 240, "size": (320, 180)}
        if profile != "default":
            options.update(review=name, aac=profile)
        then = time.monotonic()
        report = delivery.deliver(*args, **options)
        cost = time.monotonic() - then
        if delivery.verify(*args, **options) != report:
            raise ValueError("different replay")
        row = {
            "profile": profile,
            "seconds_deliver_and_check": round(cost, 5),
            "video_packets": video_hash(out / name),
            "master": report["files"]["Master.mov"]["sha256"],
            "review": report["files"][name]["sha256"],
            "movie_pcm": metrics(sources()["rain"], decode(out / name)),
        }
        if native:
            apple = [native, out, "320", "240"]
            if profile != "default":
                apple.append(name)
            answer = json.loads(subprocess.check_output(apple))
            if not answer["ok"]:
                raise ValueError("native decoder")
            row["apple"] = answer["files"]
        pair[profile] = row
    for field in ("video_packets", "master"):
        if pair["independent"][field] != pair["default"][field]:
            raise ValueError("different picture or master")
    if pair["independent"]["review"] == pair["default"]["review"]:
        raise ValueError("unused audio treatment")
    # Replace only the review on a disposable copy. Keep the receipt in place.
    broken = stage / "wrong"
    shutil.copytree(stage / "independent", broken)
    shutil.copyfile(stage / "default" / "Iris.mp4", broken / REVIEW)
    try:
        delivery.verify(frames, stage / "rain.wav", broken, **options)
    except ValueError as exc:
        if "stream replay mismatch" not in str(exc):
            raise
        pair["same_name_wrong_profile_rejected"] = True
    else:
        raise ValueError("stale profile accepted")
    return pair


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", type=Path, help="new private folder for the 240-frame trial")
    p.add_argument("--native", type=Path, help="trusted executable compiled from iris/native.swift")
    args = p.parse_args()
    stage = args.stage.absolute()
    if stage.resolve() != stage or (args.native and not args.native.is_absolute()):
        raise ValueError("use physical paths and specify a trusted absolute native executable")
    stage.mkdir(mode=0o700)
    result = {
        "ffmpeg": delivery._run("ffmpeg", "-version").decode().splitlines()[0],
        "numpy": np.__version__,
        "opencv": cv2.__version__,
        "frames": 240,
        "stereo_frames": LENGTH,
        "hz": RATE,
        "cases": audio_cases(stage),
        "pair": pictures_and_sound(stage, args.native),
    }
    for mode, setting in (("default", "256-auto"), ("independent", "384-independent")):
        pair = result["pair"][mode]
        direct = result["cases"]["rain"]["profiles"][setting]
        if not all(direct[k] == v for k, v in pair["movie_pcm"].items()):
            raise ValueError("different AAC result in movie")
    with (stage / "result.json").open("x") as out:
        json.dump(result, out, indent=2, sort_keys=True, allow_nan=False)
        out.write("\n")
    print(json.dumps(result["pair"], sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
