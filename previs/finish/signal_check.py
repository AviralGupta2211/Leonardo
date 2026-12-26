"""Audit the Signal 2 local effects export without publishing original assets or file paths."""

import argparse
import hashlib
import json
import subprocess
import wave
from fractions import Fraction
from pathlib import Path

import numpy as np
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


def video(path):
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
        len(rows) == 792 and all(int(r[2]) == i and int(r[3]) == 1 for i, r in enumerate(rows)),
        "Missing or retimed decoded frames",
    )
    pins = [r[-1].strip() for r in rows]
    check(len(set(pins)) == 792, "Repeated decoded frame")
    return hashlib.sha256(b"".join(pins)).hexdigest()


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
    plan = json.loads((stems / "plan.json").read_bytes())
    check(sha(stems / "plan.json") == sha(src / "plan.json"), "Different plan")
    clock = streams(path)
    pictures = video(path)
    check(video(out / "silent.mp4") == pictures, "Mux changed frames")
    audio = sound.load(path)
    original = sound.read(out / "sound.wav")
    offsets = alignment(original, audio)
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
        "takes_sha256": [sha(takes / p["take"]) for p in plan["pieces"]],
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
