"""Package the local outputs of evidence/forge-control/rebuild.sh for the editor."""

import json
import shutil
import sys
from pathlib import Path

from plant import sha


def prepare(source, destination):
    destination.mkdir(mode=0o700)
    originals = source / "Studio"
    frames = json.loads((originals / "frames.json").read_text())["frames"]
    clips = []
    files = {}
    for i, (name, first, last) in enumerate(
        [("Survey", 1, 39), ("Contact", 37, 72), ("Drive", 73, 96)], 1
    ):
        folder = f"Shots/{i:02}"
        clips.append({"name": name, "folder": folder, "first": first, "last": last})
        (destination / folder).mkdir(parents=True)
        for f in range(first, last + 1):
            original = f"{name}/{f:04}.png"
            local = f"{folder}/{f:04}.png"
            shutil.copyfile(originals / original, destination / local)
            files[local] = sha(destination / local)
            if files[local] != frames[original]["sha256"]:
                raise ValueError("Changed picture")
    (destination / "Sound").mkdir()
    audio = ["Mix.wav", "Bearings.wav", "Mesh.wav"]
    for name in audio:
        local = "Sound/" + name
        shutil.copyfile(source / "Show" / name, destination / local)
        files[local] = sha(destination / local)
        if files[local] != sha(source / "Show" / name):
            raise ValueError("Changed sound")
    edit = {
        "film": "Forge",
        "size": [1920, 1080],
        "fps": 24,
        "frames": 96,
        "cuts": [1, 37, 73],
        "shots": clips,
        "title": None,
        "audio": audio,
    }
    for name, value in [("Plan.json", edit), ("Manifest.json", files)]:
        with (destination / name).open("x", encoding="utf8") as f:
            json.dump(value, f, indent=2, sort_keys=True)
            f.write("\n")
        if name == "Plan.json":
            files[name] = sha(destination / name)
    return sha(destination / "Manifest.json")


if __name__ == "__main__":
    print(prepare(Path(sys.argv[1]), Path(sys.argv[2])))
