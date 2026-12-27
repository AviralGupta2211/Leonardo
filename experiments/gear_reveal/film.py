"""Light finishing, H.264 and AAC. The picture track is coded once and kept when only
the sound changes.

python -m experiments.gear_reveal.film FRAMES_DIR SHOT.json MIX.wav FILM.mp4
"""

import argparse
import os
import subprocess
from pathlib import Path

import numpy as np

VIDEO = ["-c:v", "libx264", "-preset", "slow", "-profile:v", "high", "-bf", "2", "-g", "24"]
COLOR = ["-color_range", "tv", "-color_primaries", "bt709", "-color_trc", "bt709"]
COLOR += ["-colorspace", "bt709"]
# Newer versions of FFmpeg leave two of the color tags out of the coded picture. Write them there.
TAGS = "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1"
TAGS += ":video_full_range_flag=0"


def maker():
    """Which ffmpeg codes the film. Another version can give other bytes."""
    said = subprocess.run(["ffmpeg", "-version"], check=True, capture_output=True, text=True)
    return said.stdout.splitlines()[0]


def grain(shape, amount, seed):
    """Fine grain, mostly shared by the three colors. Neighbouring pixels share a little."""
    x = np.random.default_rng(seed).standard_normal((shape[0] + 1, shape[1] + 1, 4), np.float32)
    x = 0.6 * x[1:, 1:] + 0.2 * (x[:-1, 1:] + x[1:, :-1]) + 0.1 * x[:-1, :-1]
    return (0.87 * x[..., :1] + 0.5 * x[..., 1:]) * (amount / 255 / 0.67)


def finish(picture, frame, look):
    """16-bit RGB in and out. Grain is strongest in the middle tones and hides banding."""
    x = picture.astype(np.float32) / 65535
    luma = x @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    weight = 0.45 + 2.2 * luma * (1 - luma)
    x += grain(luma.shape, look["grain"], [look["seed"], frame]) * weight[..., None]
    return np.round(np.clip(x, 0, 1) * 65535).astype("<u2")


def read(folder, count, size):
    """Yield the 16-bit pictures of a take in order."""
    command = ["ffmpeg", "-v", "error", "-framerate", "24", "-start_number", "1"]
    command += ["-i", str(Path(folder) / "%04d.png"), "-frames:v", str(count)]
    command += ["-f", "rawvideo", "-pix_fmt", "rgb48le", "-"]
    width, height = size
    with subprocess.Popen(command, stdout=subprocess.PIPE) as run:
        for number in range(1, count + 1):
            data = run.stdout.read(width * height * 6)
            if len(data) != width * height * 6:
                raise ValueError(f"Frame {number} is missing or has another size")
            yield np.frombuffer(data, "<u2").reshape(height, width, 3)
        if run.stdout.read(1):
            raise ValueError("The pictures are larger than the shot says")
    if run.returncode:
        raise ValueError("The pictures cannot be read")


def picture_track(folder, shot, dest):
    """Code the finished pictures without sound."""
    (width, height), look = shot["size"], shot["finish"]
    dest = Path(dest)
    part = dest.with_name("part-" + dest.name)
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb48le"]
    command += ["-s", f"{width}x{height}", "-r", str(shot["fps"]), "-i", "-"]
    command += ["-vf", "scale=out_color_matrix=bt709:out_range=tv:sws_dither=ed,format=yuv420p"]
    command += [
        *VIDEO,
        "-crf",
        str(look["crf"]),
        "-x264-params",
        "aq-mode=3:open-gop=0:chroma-qp-offset=-6",
    ]
    command += [*COLOR, "-bsf:v", TAGS, "-video_track_timescale", "24000", str(part)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as run:
        for number, x in enumerate(read(folder, shot["frames"], shot["size"]), 1):
            run.stdin.write(finish(x, number, look).tobytes())
        run.stdin.close()
        run.wait()
    if run.returncode:
        raise ValueError("Coding failed")
    os.replace(part, dest)


def join(track, sound, dest):
    """Copy the coded picture and add the sound, with the index in front."""
    dest = Path(dest)
    part = dest.with_name("part-" + dest.name)
    command = ["ffmpeg", "-v", "error", "-y", "-i", str(track), "-i", str(sound)]
    command += ["-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k"]
    # The movie's clock must count whole samples, or a player may stop the sound too early.
    command += ["-movie_timescale", "48000", "-movflags", "+faststart", str(part)]
    subprocess.run(command, check=True)
    os.replace(part, dest)


if __name__ == "__main__":
    from experiments.gear_reveal.stage import load

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("frames", type=Path)
    p.add_argument("shot", type=Path)
    p.add_argument("sound", type=Path)
    p.add_argument("film", type=Path)
    a = p.parse_args()
    silent = a.film.with_name("picture.mp4")
    picture_track(a.frames, load(a.shot), silent)
    join(silent, a.sound, a.film)
