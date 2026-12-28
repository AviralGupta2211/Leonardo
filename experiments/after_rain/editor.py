"""Portable AFTER RAIN edit and independent display-referred RGB16 conform.

Run make() on trusted, receipt-checked plates in a fresh staging directory. The host
needs the film extra (NumPy and OpenCV) and local Blender 4.5 LTS. Pixel SHA256s
cover packed RGB scanlines from the top left, little-endian for 16-bit samples.
"""

import hashlib
import json
import os
import subprocess
import tempfile
from bisect import bisect_right
from pathlib import Path

from experiments.iris import edit, finish
from experiments.iris.edit import require

from . import vse

FRAMES = range(1, vse.END)
SAMPLES = 480_000


def _directory(path):
    require(path.is_dir() and not path.is_symlink(), f"Missing or linked folder {path.name}")


def _files(folder, frames, *, only_png=False):
    _directory(folder)
    names = {p.name for p in folder.iterdir() if not only_png or p.suffix.lower() == ".png"}
    require(names == {f"{f:04}.png" for f in frames}, f"Wrong frame set in {folder.name}")


def _sources(root, rows):
    """Include every handle, without binding the project to its original parent path."""
    digest = hashlib.sha256()

    def read(relative):
        path = root / relative
        edit.regular(path)
        data = path.read_bytes()
        digest.update(relative.encode("ascii") + b"\0" + hashlib.sha256(data).digest())
        return data

    _directory(root / "Audio")
    _directory(root / "Plates")
    read(vse.MIX)
    size = None
    for _, folder, lane, lo, hi, start, stop in rows:
        _files(root / folder, range(lo, hi), only_png=True)
        for f in range(lo, hi):
            name = f"{folder}/{f:04}.png"
            data = read(name)
            actual = edit.png_size(data, lane == 3, name)
            size = size or actual
            require(size == actual and size in ((1920, 1080), (320, 180)), f"Wrong size in {name}")
            require(lane == 3 or data[24] == 16, f"Expected RGB16 in {name}")
            if not start <= f < stop:
                # Visible frames are decoded independently in the disk conform.
                finish.decoded(root / name, size, "uint16", 3)
    return size, digest.hexdigest()


def _sound(mix, probe):
    import numpy as np

    native = finish.pcm(probe)
    pad = len(native) - SAMPLES
    require(0 <= pad < 1024 and not native[SAMPLES:].any(), "Truncated or non-silent editor tail")
    delta = np.abs(native[:SAMPLES] - mix)
    peak = int(delta.max())
    if peak:
        sample, channel = divmod(int(delta.argmax()), 2)
        raise ValueError(f"PCM delta {peak} at sample {sample} on {'LR'[channel]}")
    return {
        "max_pcm_delta": peak,
        "editor_silent_padding": pad,
        "pcm_sha256": hashlib.sha256(mix.astype("<i2")).hexdigest(),
    }


def _pixels(array):
    import numpy as np

    rgb = np.ascontiguousarray(array[:, :, ::-1], dtype=array.dtype.newbyteorder("<"))
    return hashlib.sha256(rgb).hexdigest()


def _picture(path, size):
    import cv2
    import numpy as np

    edit.regular(path)
    raw = path.read_bytes()
    require(
        edit.png_size(raw, False, path.name) == size and raw[24] == 16,
        f"Expected RGB16 PNG in {path.name}",
    )
    pixels = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_UNCHANGED)
    require(
        pixels is not None and pixels.shape == (size[1], size[0], 3) and pixels.dtype == np.uint16,
        f"Bad picture in {path.name}",
    )
    return pixels


def _compare(actual, expected, tolerance, label):
    import cv2
    import numpy as np

    delta = cv2.absdiff(actual, expected)
    peak = int(delta.max())
    if peak > tolerance:
        y, x, c = np.unravel_index(delta.argmax(), delta.shape)
        raise ValueError(f"{label} differs by {peak} at pixel ({x}, {y}) in {'BGR'[c]}")
    return peak


def _conform(root, starts, scratch, size, *, check):
    import cv2
    import numpy as np

    pictures = root / "Pictures"
    if not check:
        pictures.mkdir()
    lossless, preview, peak = [], [], 0
    for frame in FRAMES:
        name = f"{frame:04}.png"
        # Select directly on the film clock, independently of VSE lanes, trims and elements.
        shot = bisect_right(starts, frame) + 1
        src = root / "Plates" / f"{shot:02}" / name
        ref = finish.decoded(src, size, "uint16", 3)
        if frame >= vse.TITLE:
            title = finish.decoded(root / "Overlays" / name, size, "uint8", 4)
            ref = finish.composite(ref, title)
        dest = pictures / name
        if not check:
            if frame < vse.TITLE:
                data = src.read_bytes()
            else:
                ok, data = cv2.imencode(".png", ref, [cv2.IMWRITE_PNG_COMPRESSION, 2])
                require(ok, f"Could not encode title at frame {frame}")
            with dest.open("xb") as out:
                out.write(data)
        disk = _picture(dest, size)
        _compare(disk, ref, 0, f"Lossless frame {frame}")
        expected = ((ref.astype(np.uint32) + 128) // 257).astype(np.uint8)
        native = finish.decoded(scratch / name, size, "uint8", 3)
        peak = max(peak, _compare(native, expected, 1, f"VSE frame {frame}"))
        lossless.append(_pixels(disk))
        preview.append(_pixels(native))
    _files(pictures, FRAMES)
    return {"lossless": lossless, "preview": preview, "editor_rgb8_max_delta": peak}


def _probe(blender, root, scratch, options):
    command = [
        blender,
        "--background",
        "--factory-startup",
        "--disable-autoexec",
        "--threads",
        "4",
        "--python-exit-code",
        "1",
        "-P",
        Path(vse.__file__).resolve(),
        "--",
        root,
        scratch,
        json.dumps(options),
    ]
    process = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        check=False,
    )
    if process.returncode:
        raise RuntimeError(f"VSE exited with {process.returncode}\n{process.stdout[-1600:]}")


def make(root: Path, starts: tuple[int, int, int], blender: Path, *, check: bool = False) -> dict:
    """Create only Cut.blend and Pictures, or remeasure a relocated cut without writing to it."""
    rows = vse.layout(starts)
    _directory(root)
    root = root.resolve()
    project, pictures = root / "Cut.blend", root / "Pictures"
    if check:
        _files(pictures, FRAMES)
        original = finish.sha(project)
    else:
        for target in (project, pictures):
            if os.path.lexists(target):
                raise FileExistsError(target)
    size, source = _sources(root, rows)
    mix = finish.pcm(root / vse.MIX)
    require(len(mix) == SAMPLES, "Expected exactly 480000 stereo sample frames")
    temp = Path(tempfile.gettempdir()).resolve()
    if temp.is_relative_to(root):
        temp = root.parent
    with tempfile.TemporaryDirectory(dir=temp, prefix="after-rain-vse-") as tmp:
        scratch = Path(tmp).resolve()
        _probe(blender, root, scratch, (starts, size, source, check))
        if not check:
            original = finish.sha(scratch / project.name)
        result = _sound(mix, scratch / "Editor.wav")
        result.update(_conform(root, starts, scratch, size, check=check))
    require(finish.sha(project) == original, "Cut changed during verification")
    require(_sources(root, rows) == (size, source), "Media changed during verification")
    return dict(result, source=source, project=original)
