"""Test the nonlinear BT.709 matrix and levels independently of the encoding graph.

Every pixel contributes to one of 16 × 9 tile means. This tests the delivered samples.
It cannot calibrate a viewer, measure subtle local detail or decide the creative grade.
"""

import argparse
import json
import subprocess
from pathlib import Path

FORMATS = {"yuv420p": (8, 2), "yuv444p10le": (10, 1), "yuv444p12le": (12, 1)}


def average(array):
    h, w = array.shape[:2]
    return array.reshape(9, h // 9, 16, w // 16, *array.shape[2:]).mean(axis=(1, 3))


def expected(rgb):
    """Float code equivalents before quantization. ITU-R BT.709-6, items 3.2 to 3.4."""
    import numpy as np

    red, green, blue = np.moveaxis(average(rgb) / 65535, 2, 0)
    y = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return np.stack(
        [16 + 219 * y, 128 + 112 * (blue - y) / (1 - 0.0722), 128 + 112 * (red - y) / (1 - 0.2126)]
    )


def actual(stream, fmt, w, h):
    import numpy as np

    bits, skip = FORMATS[fmt]
    dtype = np.dtype("u1" if bits == 8 else "<u2")
    planes = []
    for stride in (1, skip, skip):
        size = (h // stride, w // stride)
        n = size[0] * size[1] * dtype.itemsize
        data = stream.read(n)
        if len(data) != n:
            raise ValueError("Incomplete native YCbCr plane")
        planes.append(average(np.frombuffer(data, dtype).reshape(size)))
    return np.stack(planes) / (1 << (bits - 8))


def compare(folder: Path, movie: Path, count=360):
    import cv2
    import numpy as np

    clip = ["-v", "error", "-protocol_whitelist", "file", "-f", "mov", "-i", movie.absolute()]
    fields = [
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=pix_fmt,width,height",
        "-of",
        "json",
    ]
    probe = json.loads(subprocess.check_output(["ffprobe", *clip, *fields]))
    (stream,) = probe["streams"]
    w, h, fmt = stream["width"], stream["height"], stream["pix_fmt"]
    if fmt not in FORMATS or (w, h) not in ((1920, 1080), (320, 180)):
        raise ValueError("Unexpected color input")
    limit = 2 if fmt == "yuv420p" else 0.75
    command = [
        "ffmpeg",
        "-nostdin",
        "-xerror",
        "-threads",
        "2",
        *clip,
        "-map",
        "0:v:0",
        "-fps_mode",
        "passthrough",
        "-pix_fmt",
        fmt,
        "-f",
        "rawvideo",
        "-",
    ]
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as job:
        errors = []
        for frame in range(1, count + 1):
            path = folder / f"{frame:04}.png"
            bgr = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
            if bgr is None or bgr.dtype != np.uint16 or bgr.shape != (h, w, 3):
                raise ValueError("Missing or wrong source raster")
            target = expected(bgr[:, :, ::-1])
            errors.append(actual(job.stdout, fmt, w, h) - target)
        if job.stdout.read(1) or job.wait():
            raise ValueError("Extra frames or failed decoder")
    errors = np.array(errors)
    diffs = np.abs(errors)
    t, c, y, x = map(int, np.unravel_index(diffs.argmax(), diffs.shape))
    return {
        "frames": count,
        "tiles_per_frame": 144,
        "format": fmt,
        "limit": limit,
        "max_y_cb_cr": diffs.max(axis=(0, 2, 3)).tolist(),
        "mean_signed_y_cb_cr": errors.mean(axis=(0, 2, 3)).tolist(),
        "worst": {"frame": t + 1, "plane": ["Y", "Cb", "Cr"][c], "column": x, "row": y},
        "passed": bool(diffs.max() <= limit),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pictures", type=Path)
    parser.add_argument("movie", type=Path)
    args = parser.parse_args()
    report = compare(args.pictures, args.movie)
    print(json.dumps(report, allow_nan=False, indent=2))
    raise SystemExit(int(not report["passed"]))
