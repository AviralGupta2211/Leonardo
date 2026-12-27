"""Replay the mocked editor's layer choices against private media, without After Effects.

Pillow truncates 16-bit RGB to the high byte. This 8-bit exercise tolerates one display
code relative to the high-precision reference. It is not a mastering path.
"""

import argparse
import csv
import io
import json
import shutil
import subprocess
from pathlib import Path

from PIL import Image

from . import bundle, media
from .stage import digest, require


def clocks(edit, package):
    node = Path(__file__).with_name("editor_fixture.cjs")
    # Only our local fixture runs. It accepts an enumerated film, never a file or script.
    result = subprocess.run(
        ["node", str(node), edit["film"]],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=True,
        timeout=30,
    )
    data = json.loads(result.stdout)
    require(data["sha256"] == digest(package / "Edit.jsx"), "fixture and exported script differ")
    expected = {name: [] for name in bundle.decisions(edit)}
    for row in csv.DictReader(io.StringIO(bundle.shotmap(edit).decode())):
        stack = [row["image"], "Sound/Mix.wav"]
        if row["title"]:
            stack.insert(0, row["title"])
        expected[row["edit"]].append(stack)
    require(data["edits"] == expected, "editor changes picture or sound decisions")
    return data["edits"]


def render(package, destination, layers):
    destination.mkdir(mode=0o700)
    shutil.copyfile(package / layers[0][-1], destination / "Mix.wav")
    for index, stack in enumerate(layers, 1):
        target = destination / f"{index:04}.png"
        with Image.open(package / stack[-2]) as source:
            rgb = source.convert("RGB")
        if len(stack) == 3:
            with Image.open(package / stack[0]) as title:
                rgb.paste(title, mask=title.getchannel("A"))
        with target.open("xb") as f:
            rgb.save(f, format="PNG", compress_level=1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("film", choices=("Forge", "Iris"))
    parser.add_argument("package", type=Path)
    parser.add_argument("expected")
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    verified = bundle.verify(args.film, args.package, args.expected)
    edits = clocks(media.plan(args.film), args.package)
    args.destination.mkdir(mode=0o700)
    for name, layers in edits.items():
        render(args.package, args.destination / name, layers)
    print(json.dumps({"scope": "mock editor and Pillow", "bundle": verified, "edits": list(edits)}))


if __name__ == "__main__":
    main()
