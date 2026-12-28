"""Glow, grain and coding. Makes the delivery, a lossless master and an open timeline.

python -m experiments.glass_continuity.film FRAMES SHOT.json SOUND_DIR OUT_DIR
"""

import argparse
import json
import subprocess
from pathlib import Path

import cv2
import numpy as np

RATE = 48_000
COLOR = ["-color_range", "tv", "-color_primaries", "bt709", "-color_trc", "bt709",
         "-colorspace", "bt709"]
TAGS = ("h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1:"
        "video_full_range_flag=0")


def finish(picture, frame, look):
    """16-bit RGB in and out. Bright glass spills a little light, and grain hides banding."""
    x = picture.astype(np.float32) / 65535
    small = cv2.resize(x, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    hot = np.maximum(small - 0.62, 0) ** 1.5
    spill = 0.6 * cv2.GaussianBlur(hot, (0, 0), 5) + 0.4 * cv2.GaussianBlur(hot, (0, 0), 22)
    x += look["glow"] * 6 * cv2.resize(spill, (x.shape[1], x.shape[0])) * (1 - x)
    rng = np.random.default_rng([look["seed"], frame])
    noise = rng.standard_normal((*x.shape[:2], 1), np.float32)
    noise = 0.87 * noise + 0.5 * rng.standard_normal(x.shape, np.float32)
    noise = cv2.GaussianBlur(noise, (0, 0), 0.62)
    noise /= noise.std()
    luma = x @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    x += noise * ((0.45 + 2.2 * luma * (1 - luma)) * look["grain"] / 255)[..., None]
    return np.round(np.clip(x, 0, 1) * 65535).astype("<u2")


def open_coder(command):
    return subprocess.Popen(["ffmpeg", "-v", "error", "-y", *command], stdin=subprocess.PIPE)


def make(frames, shot, sound, out):
    out.mkdir(parents=True, exist_ok=True)
    w, h = shot["size"]
    raw = ["-f", "rawvideo", "-pix_fmt", "rgb48le", "-s", f"{w}x{h}", "-r", str(shot["fps"]),
           "-i", "-", "-i", str(sound / "mix.wav")]
    film = open_coder([
        *raw, "-vf", "scale=out_color_matrix=bt709:out_range=tv:sws_dither=ed,format=yuv420p",
        "-c:v", "libx264", "-preset", "slow", "-profile:v", "high", "-bf", "2", "-g", "24",
        "-crf", str(shot["finish"]["crf"]), "-x264-params", "aq-mode=3:open-gop=0", *COLOR,
        "-bsf:v", TAGS, "-c:a", "aac", "-b:a", "256k", "-video_track_timescale", "24000",
        # The movie clock counts whole samples, or players may stop the sound too early (#229).
        "-movie_timescale", "48000", "-movflags", "+faststart", str(out / "film.mp4")])
    master = open_coder([*raw, "-c:v", "ffv1", "-level", "3", "-g", "1", "-pix_fmt", "gbrp16le",
                         "-c:a", "pcm_s16le", str(out / "master.mkv")])
    for f in range(1, shot["frames"] + 1):
        x = cv2.imread(str(frames / f"{f:04d}.png"), cv2.IMREAD_UNCHANGED)
        if x is None or x.shape != (h, w, 3) or x.dtype != np.uint16:
            raise ValueError(f"Frame {f} is missing or has another size or depth")
        data = finish(cv2.cvtColor(x, cv2.COLOR_BGR2RGB), f, shot["finish"]).tobytes()
        for run in (film, master):
            run.stdin.write(data)
    for run in (film, master):
        run.stdin.close()
        if run.wait():
            raise ValueError("Coding failed")
    (out / "timeline.otio").write_text(json.dumps(timeline(shot, frames, sound), indent=1))


def timeline(shot, frames, sound):
    """OpenTimelineIO: the pictures and every sound stem on tracks of their own."""
    fps, count = shot["fps"], shot["frames"]

    def when(value, rate):
        return {"OTIO_SCHEMA": "RationalTime.1", "rate": rate, "value": value}

    def track(name, kind, media, length, rate):
        span = {"OTIO_SCHEMA": "TimeRange.1", "start_time": when(0, rate),
                "duration": when(length, rate)}
        clip = {"OTIO_SCHEMA": "Clip.1", "name": name, "source_range": span,
                "media_reference": media | {"available_range": span}}
        return {"OTIO_SCHEMA": "Track.1", "name": name, "kind": kind, "children": [clip]}

    pictures = {"OTIO_SCHEMA": "ImageSequenceReference.1", "target_url_base": frames.name + "/",
                "name_prefix": "", "name_suffix": ".png", "start_frame": 1, "frame_step": 1,
                "rate": fps, "frame_zero_padding": 4}
    tracks = [track("Picture", "Video", pictures, count, fps)]
    for path in sorted(sound.glob("stem-*.wav")):
        tracks.append(track(path.stem[5:], "Audio",
                            {"OTIO_SCHEMA": "ExternalReference.1", "target_url": path.name},
                            count * RATE // fps, RATE))
    return {"OTIO_SCHEMA": "Timeline.1", "name": shot["title"],
            "tracks": {"OTIO_SCHEMA": "Stack.1", "name": "tracks", "children": tracks}}


if __name__ == "__main__":
    from experiments.glass_continuity.scene import load

    p = argparse.ArgumentParser(description=__doc__)
    for name in ("frames", "shot", "sound", "out"):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    make(a.frames, load(a.shot), a.sound, a.out)
