"""Retain IRIS rasterization as a fallback and compare straight title returns.

Input is a local, pre-pinned directory of this production's own RGBA8 PNGs,
not an external script or a third-party layout. Use a known checkout and
trusted data. A digest alone is not evidence that an outside file is safe.
"""

import argparse
import io
import json
import stat
import tempfile
from hashlib import sha256
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from experiments.iris import titles
from experiments.iris.delivery import _publish

from . import contract, export, iris, score
from .contract import check

FRAMES = range(277, 361)


def art(plan, note, frame, *, circles=True):
    """Draw a validated sample using the original supersampled ink grid."""
    check(type(frame) is int and frame in FRAMES, "frame")
    left, top = note["x"] - 320, note["y"] - 234
    target = Image.new("RGBA", (2560, 1872))
    g = ImageDraw.Draw(target)
    for layer in plan["layers"]:
        key = layer["keys"][frame - 277]
        if key["opacity"] <= 0:
            continue
        ink = (*layer["color"], round(255 * key["opacity"]))
        x, y = key["position"]
        if not layer["width"] and circles:
            # The only filled shapes are circular stops. The native vector
            # route uses polygons. Restore their analytic radii here.
            r = layer["points"][0][0] * 4
            xx, yy = (x - left) * 4, (y - top) * 4
            g.ellipse((xx - r, yy - r, xx + r, yy + r), fill=ink)
            continue
        points = [
            (round(4 * (x - left + u)), round(4 * (y - top + v)))
            for u, v in key.get("points", layer["points"])
        ]
        if not layer["width"]:
            g.polygon(points, fill=ink)
        else:
            if layer["closed"]:
                points.append(points[0])
            g.line(points, fill=ink, width=round(4 * layer["width"]), joint="curve")
    result = Image.new("RGBA", (1920, 1080))
    result.paste(target.resize((640, 468), Image.Resampling.LANCZOS), (left, top))
    return result


def _png(folder, frame):
    path = folder / f"{frame:04}.png"
    attr = path.lstat()
    check(
        stat.S_ISREG(attr.st_mode) and attr.st_nlink == 1 and 32 < attr.st_size <= 12_000_000,
        "not a regular frame",
    )
    data = path.read_bytes()
    check(
        len(data) == attr.st_size and data[:26] == export.HEADER[:24] + b"\x08\x06",
        "1080p RGBA8 required",
    )
    return data


def identities(folder):
    check(
        folder.absolute() == folder.resolve(strict=True) and folder.is_dir(), "use a local folder"
    )
    check(
        {p.name for p in folder.iterdir()} == {f"{f:04}.png" for f in FRAMES}, "wrong title files"
    )
    return [sha256(_png(folder, i)).digest() for i in FRAMES]


def pin(folder):
    return sha256(b"".join(identities(folder))).hexdigest()


def read(folder, identity):
    hashes = identities(folder)
    check(sha256(b"".join(hashes)).hexdigest() == identity, "frame set identity")
    for f, digest in zip(FRAMES, hashes, strict=True):
        data = _png(folder, f)
        check(sha256(data).digest() == digest, "changed frame")
        with Image.open(io.BytesIO(data), formats=["PNG"]) as im:
            check(
                im.size == (1920, 1080) and im.mode == "RGBA" and im.n_frames == 1,
                "single RGBA image",
            )
            yield np.asarray(im)
    check(identities(folder) == hashes, "changed frame set")


def render(destination, note):
    """Standalone fallback sequence, retaining all 84 visible or transparent samples."""
    check(
        destination.parent.absolute() == destination.parent.resolve(strict=True)
        and not destination.exists()
        and not destination.is_symlink(),
        "fresh output",
    )
    replay, _ = export.checked(iris.layout(), note)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp) / "Overlays"
        stage.mkdir(mode=0o700)
        for f in FRAMES:
            img = art(replay["target"], replay["note"], f)
            with (stage / f"{f:04}.png").open("xb") as out:
                img.save(out, "PNG", compress_level=2)
        digest = pin(stage)
        _publish(stage, destination)
    return digest


def compare(note, folder=None, identity=None, *, circles=True):
    replay, peak = export.checked(iris.layout(), note)
    ref = score.Series()
    changed = score.Series()
    sought = replay["target"]
    requested = replay["note"]
    actual = (
        read(folder, identity)
        if folder is not None
        else (np.asarray(art(replay["observed"], requested, i, circles=circles)) for i in FRAMES)
    )
    altered = []
    for f, array in zip(FRAMES, actual, strict=True):
        original = np.asarray(titles.title(f))
        target = np.asarray(art(sought, requested, f))
        ref.add(f, target, array)
        changed.add(f, original, array)
        if not np.array_equal(original, array):
            altered.append(f)
    return {
        "opacity_error": peak,
        "source": "local PNG" if folder else "simulated paths",
        "different_rgba_frames": altered,
        "against_request": ref.report(),
        "against_original": changed.report(),
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    choices = p.add_mutually_exclusive_group()
    choices.add_argument("--render", type=Path)
    choices.add_argument("--return-frames", nargs=2, metavar=("FOLDER", "PIN"))
    choices.add_argument("--polygons", action="store_true")
    p.add_argument("--note", type=contract.note, default="{}")
    args = p.parse_args(argv)
    if args.render:
        result = {"frames": 84, "identity": render(args.render, args.note)}
    else:
        source = (Path(args.return_frames[0]), args.return_frames[1]) if args.return_frames else ()
        result = compare(args.note, *source, circles=not args.polygons)
    print(json.dumps(result, allow_nan=False))


if __name__ == "__main__":
    main()
