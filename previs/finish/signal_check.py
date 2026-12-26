"""Audit the Signal 2 local effects export without publishing original assets or file paths."""

import argparse
import hashlib
import json
import subprocess
import wave
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import numpy as np
import polish
import signal_mix
import sound

RATE, LENGTH = signal_mix.RATE, signal_mix.LENGTH


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def stamps(rows, base):
    check(len(rows) == 792, "Expected all 792 pictures")
    check(
        all(int(r["pts"]) * Fraction(base) == Fraction(i, 24) for i, r in enumerate(rows)),
        "Picture clock drift",
    )


def streams(path):
    meta = json.loads(
        subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", path])
    )
    tracks = meta["streams"]
    check([t["codec_type"] for t in tracks] == ["video", "audio"], "Missing or ambiguous streams")
    v, a = tracks
    check(
        v["codec_name"] == "h264"
        and [v["width"], v["height"]] == [1680, 720]
        and Fraction(v["r_frame_rate"]) == 24
        and int(v["nb_frames"]) == 792,
        "Picture format",
    )
    check(
        a["codec_name"] == "aac" and a["channels"] == 2 and int(a["sample_rate"]) == RATE,
        "Audio format",
    )
    check(
        all(Fraction(t["start_time"]) == 0 and Fraction(t["duration"]) == 33 for t in tracks),
        "Container clock drift",
    )
    frames = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_frames",
                "-show_entries",
                "frame=pts",
                "-of",
                "json",
                path,
            ]
        )
    )
    stamps(frames["frames"], v["time_base"])
    return v["time_base"]


def _command(path):
    return ["ffmpeg", "-v", "error", "-xerror", "-threads", "3", "-i", str(path)]


def frames(path, count):
    raw = subprocess.check_output(
        [
            *_command(path),
            "-map",
            "0:v:0",
            "-fps_mode",
            "passthrough",
            "-f",
            "framehash",
            "-hash",
            "sha256",
            "-",
        ]
    )
    rows = [line.split(b",") for line in raw.splitlines() if not line.startswith(b"#")]
    check(
        len(rows) == count and all(int(r[2]) == i and int(r[3]) == 1 for i, r in enumerate(rows)),
        "Missing or retimed decoded frames",
    )
    pins = [r[-1].strip() for r in rows]
    check(len(set(pins)) == count, "Repeated decoded frame")
    return pins


def picture_order(program, ordered):
    check(len(program) == 792, "Wrong film length")
    check(program == ordered, "Mux changed picture content or order")
    return hashlib.sha256(b"".join(program)).hexdigest()


def conform_path(plan, piece, out, pin):
    """Look up but never rebuild the piece. Reject incompatible caches."""
    fps, crf = float(plan["fps"]), plan["crf"]
    jolts, size = plan.get("jolts", []), tuple(plan["size"])
    if hasattr(polish, "_target"):
        target = polish._target(piece, jolts, out, size, fps, crf, pin)
        check(target.with_suffix(".sha256").read_bytes() == polish._stamp(target), "Damaged piece")
        return target
    # The original standalone encoder uses an unsealed 12-hex cache name.
    check(polish.VERSION in (1, 2), "Unsupported cache version")
    recipe = [
        polish.VERSION,
        repr(replace(piece, own=None)),
        polish.near(piece, jolts, fps),
        size,
        fps,
        crf,
        pin,
    ]
    key = hashlib.sha256(json.dumps(recipe).encode()).hexdigest()[:12]
    return out / "pieces" / f"{key}.mp4"


def coverage(master, delivered):
    """Check every second and channel, including passages between synchronization probes."""
    check(master.shape == delivered.shape == (LENGTH, 2), "Audio sample count")
    x, y = [a.reshape(33, RATE, 2).astype(float) for a in (master, delivered)]
    scale = np.sqrt((x * x).sum(axis=1) * (y * y).sum(axis=1))
    check(np.all(scale > 0), "Missing channel or interval")
    correlation = (x * y).sum(axis=1) / scale
    check(np.all(correlation >= 0.80), "Audio content differs")
    # A channel swap preserves the mono sum but reverses the stereo difference.
    left = x[:, :, 0] - x[:, :, 1]
    right = y[:, :, 0] - y[:, :, 1]
    norm = np.sqrt((left**2).sum() * (right**2).sum())
    check(norm > 0 and (left * right).sum() > 0.5 * norm, "Stereo placement differs")
    return float(correlation.min())


def alignment(master, delivered):
    check(master.shape == delivered.shape == (LENGTH, 2), "Audio sample count")
    check(np.isfinite(delivered).all(), "Nonfinite audio")
    # Compare short broadband passages around two mechanical events and the interior.
    delays = []
    for n in (10.5, 22.5, 29.23):
        start = round((n - 0.08) * RATE)
        x, y = [a[start : start + 12000].mean(axis=1).astype(float) for a in (master, delivered)]
        check(min(np.std(x), np.std(y)) > 1e-5, "Missing event")
        x -= np.mean(x)
        y -= np.mean(y)
        corr = np.fft.irfft(np.fft.rfft(x, 32768).conj() * np.fft.rfft(y, 32768), 32768)
        best = int(np.argmax(corr))
        best = best - 32768 if best > 16384 else best
        check(abs(best) <= 2, "Audio event drift")
        delays.append(best)
    return delays


def audit(takes, stems, out):
    path = out / "film.mp4"
    src = signal_mix.RECIPE
    check(sha(stems / "plan.json") == sha(src / "plan.json"), "Different plan")
    plan, pieces = polish.read_plan(stems / "plan.json")
    clock = streams(path)
    pins = [sha(takes / p.take) for p in pieces]
    ordered = []
    for piece, pin in zip(pieces, pins, strict=True):
        ordered.extend(frames(conform_path(plan, piece, out, pin), piece.frames))
    pictures = picture_order(frames(path, 792), ordered)
    audio = sound.load(path)
    original, _ = polish.mix(plan, pieces, stems, takes)
    offsets = alignment(original, audio)
    coverage(original, audio)
    lufs, peak = sound.loudness(audio)
    check(
        abs(lufs - plan["loudness"]["lufs"]) <= 1 and peak <= plan["loudness"]["peak_db"],
        "Export outside requested levels",
    )
    files = {}
    names = [row["file"] for row in plan["sound"]]
    check(len(set(names)) == len(names) == 7, "Unexpected effects")
    for name in names:
        with wave.open(str(stems / name), "rb") as wav:
            check(wav.getparams()[:4] == (2, 3, RATE, LENGTH), "Stem format or duration")
        files[name] = sha(stems / name)
    return {
        "schema": "signal-effects/1",
        "frames": 792,
        "fps": 24,
        "size": [1680, 720],
        "time_base": clock,
        "samples_per_channel": len(audio),
        "sample_rate": RATE,
        "channels": 2,
        "mux_offsets_samples": offsets,
        "lufs": lufs,
        "peak_dbtp": peak,
        "plan_sha256": sha(stems / "plan.json"),
        "contacts_sha256": sha(src / "steps.json"),
        "takes_sha256": pins,
        "stems_sha256": files,
        "ordered_pixels_sha256": pictures,
        "film_sha256": sha(path),
        "limits": "Local staging, original effects only. No quality or speed qualification.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("takes", "stems", "out", "dest"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    data = audit(args.takes, args.stems, args.out)
    with args.dest.open("x") as f:
        json.dump(data, f, sort_keys=True, indent=2, allow_nan=False)
        f.write("\n")
