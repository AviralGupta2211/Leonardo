"""Frame-exact, reversible watch study. Export and inspect the actual encoded media."""

import json
import os
import subprocess
import wave
from pathlib import Path

from experiments.iv_audio import detect_cue, render_audio
from experiments.iv_timeline import make_timeline
from experiments.iv_track import digest


def dump(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def prepare(root):
    track = json.loads((root / "track.json").read_text())
    if track["event"] != 48:
        raise ValueError("The photographed event moved. Re-author the insert and its handles.")
    edits = {
        "cut": make_timeline(),
        "cut-plus3": make_timeline(cut_offset=3),
        "continuous": make_timeline(variant="continuous"),
    }
    for edit in edits.values():
        for f in edit["frames"]:
            f["plate_pts_s"] = track["pts_seconds"][f["frame"]]
    audio = render_audio(root / "audio", edits["cut"]["cue_sample"])
    record = {"schema": 1, "source": track["source_sha256"], "edits": edits, "audio": audio}
    dump(root / "timeline.json", record)
    return record


def conform(root, edit, folder):
    """Link a fresh sequence to media. A rollback never writes to the source."""
    dest = root / folder
    dest.mkdir()
    hashes = []
    for f in edit["frames"]:
        key = f["shot"]
        name = f"{f['frame']:04d}.png"
        src = root / ("continuous" if key == "composite" else key) / name
        hashes.append(digest(src))
        (dest / name).symlink_to(os.path.relpath(src, dest))
    return hashes


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-n", *map(str, args)], check=True)


def encode(root, seq, stem, master=False, sound="audio/mix.wav"):
    mov = root / (stem + (".mov" if master else ".mp4"))
    codec = (
        ["-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le", "-c:a", "pcm_s16le"]
        if master
        else [
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "14",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "256k",
        ]
    )
    ffmpeg(
        "-framerate",
        24,
        "-start_number",
        0,
        "-i",
        root / seq / "%04d.png",
        "-i",
        root / sound,
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-vf",
        "scale=out_color_matrix=bt709:out_range=tv",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-colorspace",
        "bt709",
        "-color_range",
        "tv",
        *codec,
        "-movflags",
        "+faststart",
        mov,
    )
    return mov


def verify(path, cue=96000, frames=96):
    path = Path(path)

    def probe(*fields):
        return json.loads(
            subprocess.check_output(["ffprobe", "-v", "error", *fields, "-of", "json", str(path)])
        )

    streams = probe("-show_streams")["streams"]
    video, audio = streams
    times = [
        float(f["best_effort_timestamp_time"])
        for f in probe(
            "-select_streams", "v:0", "-show_entries", "frame=best_effort_timestamp_time"
        )["frames"]
    ]
    if (
        len(times) != frames
        or max(abs(t - i / 24) for i, t in enumerate(times)) > 0.000001
        or (video["width"], video["height"], video["avg_frame_rate"]) != (1920, 1080, "24/1")
        or int(audio["sample_rate"]) != 48000
        or audio["channels"] != 2
        or abs(float(audio["start_time"])) > 0.00001
        or abs(float(audio["duration"]) - frames / 24) > 1 / 48000
    ):
        raise ValueError(f"Unexpected delivery timestamps or format in {path.name}")
    wav = path.with_suffix(path.suffix + ".decoded.wav")
    # AAC frames include tail padding. Measure the declared presentation.
    ffmpeg(
        "-i",
        path,
        "-map",
        "0:a:0",
        "-af",
        f"atrim=end_sample={frames * 2000}",
        "-c:a",
        "pcm_s16le",
        wav,
    )
    with wave.open(str(wav), "rb") as f:
        samples = f.getnframes()
    attack = detect_cue(wav)
    if samples != frames * 2000 or abs(attack - cue) > 2000:
        raise ValueError(f"Missing samples or late click in {path.name}")
    return {
        "file": path.name,
        "sha256": digest(path),
        "frames": len(times),
        "fps": 24,
        "audio": audio["codec_name"],
        "video": video["codec_name"],
        "samples": samples,
        "decoded_attack": attack,
        "offset_samples": attack - cue,
    }


def first_cut(root):
    recipe = json.loads((root / "timeline.json").read_text())
    original = conform(root, recipe["edits"]["cut"], "cut")
    revised = conform(root, recipe["edits"]["cut-plus3"], "cut-plus3")
    restored = conform(root, recipe["edits"]["cut"], "restored")
    changed = [i for i, (a, b) in enumerate(zip(original, revised, strict=True)) if a != b]
    if original != restored or changed != [48, 49, 50, 72, 73, 74]:
        raise ValueError("Unexpected picture change")
    movies = [verify(encode(root, k, k)) for k in ("cut", "cut-plus3", "restored")]
    if movies[0]["sha256"] != movies[2]["sha256"]:
        raise ValueError("Export did not restore byte for byte on this host")
    data = {"changed": changed, "restored_frames": len(restored), "exports": movies}
    dump(root / "cut-check.json", data)
    return data


def verify_reopen(root):
    import cv2
    import numpy as np

    folder = root / "reopen"
    projects = json.loads((folder / "assets.json").read_text())
    checks = {}
    with wave.open(str(root / "audio/mix.wav"), "rb") as f:
        expected = f.readframes(192000)
    for name, sequence in (("Cut", "cut"), ("Continuous", "continuous"), ("Cut +3", "cut-plus3")):
        wav = folder / (name + ".wav")
        with wave.open(str(wav), "rb") as f:
            count = f.getnframes()
            pcm = f.readframes(count)
        # Blender converts each stem to float before returning to PCM16.
        # Require equal program length, no nonzero tail and at most one LSB.
        if len(pcm) < len(expected) or any(pcm[len(expected) :]):
            raise ValueError(f"Missing audio or nonzero tail in {name}")
        delta = np.frombuffer(pcm[: len(expected)], "<i2").astype(np.int32) - np.frombuffer(
            expected, "<i2"
        )
        if np.max(np.abs(delta)) > 1:
            raise ValueError(f"Unexpected mix after reopening {name}")
        errors = []
        for i in (0, 47, 48, 50, 51, 71, 72, 74, 75, 95):
            image = cv2.imread(str(folder / f"{name}-{i}.png"))
            target = cv2.imread(str(root / sequence / f"{i:04d}.png"))
            errors.append(int(np.max(cv2.absdiff(image, target))))
        if max(errors) > 0 or detect_cue(wav) != 96000:
            raise ValueError(f"Picture or audio mismatch in {name}")
        checks[name] = {
            "decoded_attack": detect_cue(wav),
            "samples": count,
            "peak_pcm_error": int(np.max(np.abs(delta))),
            "changed_channel_samples": int(np.count_nonzero(delta)),
            "padding": count - 192000,
            "frames_checked": len(errors),
            "max_error": max(errors),
        }
    return {
        "scenes": checks,
        "restored": projects["restored"],
        "trim_verified": projects["trim_verified"],
        "spokes": [projects[k]["spokes"] for k in ("dial", "revision")],
    }
