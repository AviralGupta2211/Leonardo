"""Make blind comparisons from saved 1080p renders. Share only the blind/ directory.

Each column shows a half-size full frame above a native-resolution center crop.
Run with python -m experiments.alloy_panels ROOT NEW_DEST --seed INTEGER.
"""

import argparse
import hashlib
import json
import random
import re
from io import BytesIO
from pathlib import Path

from PIL import Image

from .alloy_cycles import digest, write
from .lathe_schema import require, unique

SIZE = (1920, 1080)
SHOTS = ("original", "edit")


def sources(root, shot, frames):
    """Bind each selected frame to its renderer's write record and audited project."""
    records = {}
    inputs = {}
    for method, prefix, backend in (("cycles", "hd", "cycles"), ("metal", "largepair", "alloy")):
        folder = prefix + shot
        data = (root / folder / "result.json").read_bytes()
        record = json.loads(data, object_pairs_hook=unique)
        records[method] = record
        require(record["backend"] == backend, f"{folder}: wrong backend")
        require(record["size"] == list(SIZE), f"{folder}: wrong render size")
        written = [row["frame"] for row in record["writes"]]
        require(
            written == record["frames"]
            and all(type(f) is int for f in written)
            and len(set(written)) == len(written)
            and set(frames).issubset(written),
            f"{folder}: missing or inconsistent frames",
        )
        for row in record["writes"]:
            frame = row["frame"]
            if frame in frames:
                inputs[method, frame] = {
                    "method": method,
                    "path": f"{folder}/frame_{frame:04d}.png",
                    "sha256": row["sha256"],
                    "result_sha256": hashlib.sha256(data).hexdigest(),
                    "samples": record["samples"],
                }

    ref, metal = records["cycles"], records["metal"]
    require(ref["shot"] == shot and ref["samples"] == 64, f"{shot}: expected 64 spp Cycles")
    require(
        metal["samples"] == 8 and metal["mode"] == 2 and metal["filter"] == "paired",
        f"{shot}: expected 8 spp paired Alloy mode 2",
    )
    require(
        re.fullmatch("[0-9a-f]{64}", ref["project"])
        and ref["project"] == metal["project"]
        and re.fullmatch("[0-9a-f]{64}", ref["audit_sha256"])
        and ref["audit_sha256"] == metal["code"][f"{shot}-report.json"]
        and ref["seed"] == metal["seed"],
        f"{shot}: mismatched project, audit or render seed",
    )
    return inputs


def panel(root, sides, crop):
    width, height = (n // 2 for n in SIZE)
    canvas = Image.new("RGB", SIZE)
    for column, source in enumerate(sides):
        path = root / source["path"]
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == source["sha256"], f"{path}: SHA256 mismatch")
        with Image.open(BytesIO(data), formats=["PNG"]) as image:
            # Pillow also exposes 16-bit RGB as RGB. Check bit depth and type in IHDR.
            require(
                image.size == SIZE
                and data[24:26] == b"\x08\x02"
                and not image.is_animated
                and "transparency" not in image.info,
                f"{path}: expected opaque RGB8 PNG at {SIZE}",
            )
            x = column * width
            canvas.paste(image.resize((width, height), Image.Resampling.LANCZOS), (x, 0))
            canvas.paste(image.crop(crop), (x, height))
    output = BytesIO()
    canvas.save(output, format="PNG")
    return output.getvalue()


def panels(root, dest, seed, label="Alloy", frames=(1, 48)):
    require(tuple(frames) in ((1, 48), (1, 96)), "Expected frames 1,48 or 1,96")
    if dest.exists():
        raise FileExistsError(dest)
    rng = random.Random(seed)
    trials = []
    for shot in SHOTS:
        inputs = sources(root, shot, frames)
        # Each method appears on the left exactly once per shot.
        order = ["cycles", "metal"]
        rng.shuffle(order)
        for frame in frames:
            trials.append((shot, frame, [inputs[method, frame] for method in order]))
            order.reverse()
    rng.shuffle(trials)

    w, h = SIZE
    crop = (w // 4, h // 4, 3 * w // 4, 3 * h // 4)
    answers = {}
    images = {}
    for index, (shot, frame, sides) in enumerate(trials, 1):
        name = f"{index:02d}.png"
        images[name] = panel(root, sides, crop)
        answers[name] = {
            "shot": shot,
            "frame": frame,
            "left": sides[0],
            "right": sides[1],
            "sha256": hashlib.sha256(images[name]).hexdigest(),
        }

    # Publish only after all selects have passed verification and decoded.
    dest.mkdir(parents=True)
    blind = dest / "blind"
    blind.mkdir()
    for name, data in images.items():
        (blind / name).write_bytes(data)
    (blind / "SHA256SUMS").write_text(
        "".join(f"{row['sha256']}  {name}\n" for name, row in answers.items())
    )
    key = dest / "key.json"
    write(key, {"label": label, "seed": seed, "crop_xyxy": crop, "panels": answers})
    (dest / "key.sha256").write_text(f"{digest(key)}  key.json\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "root", type=Path, help="parent of hd{original,edit} and largepair{original,edit}"
    )
    parser.add_argument("dest", type=Path, help="new directory for blind/ and private key")
    parser.add_argument("--seed", required=True, type=int, help="private presentation seed")
    parser.add_argument("--label", default="Alloy", help="shot family in the private key")
    parser.add_argument("--frames", choices=("1,48", "1,96"), default="1,48")
    args = parser.parse_args(argv)
    panels(args.root, args.dest, args.seed, args.label, tuple(map(int, args.frames.split(","))))


if __name__ == "__main__":
    main()
