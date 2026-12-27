"""Author a synthetic bad take, preserving both the source and its trusted manifest."""

import hashlib
import json
import shutil
import sys
from pathlib import Path


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def plant(source, expected, output):
    if sha(source / "Manifest.json") != expected:
        raise ValueError("Source receipt changed")
    # Only the trusted Forge media is needed. Never execute any package documents.
    verified = json.loads((source / "Manifest.json").read_text())
    selected = ["Plan.json", "Sound/Mix.wav", "Sound/Bearings.wav", "Sound/Mesh.wav"]
    for index, (start, stop) in enumerate(((1, 39), (37, 72), (73, 96)), 1):
        selected.extend(f"Shots/{index:02}/{f:04}.png" for f in range(start, stop + 1))
    output.mkdir(mode=0o700)
    damaged = {}
    for name in selected:
        if sha(source / name) != verified[name]:
            raise ValueError("Media changed")
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        reference = "Shots/02/0037.png" if name == "Shots/02/0038.png" else name
        shutil.copyfile(source / reference, target)
        damaged[name] = sha(target)
    manifest = output / "Manifest.json"
    with manifest.open("x", encoding="utf8") as f:
        json.dump(damaged, f, indent=2, sort_keys=True)
        f.write("\n")
    if [k for k in selected if verified[k] != damaged[k]] != ["Shots/02/0038.png"]:
        raise ValueError("Expected one planted repeat")
    return sha(manifest)


if __name__ == "__main__":
    print(plant(Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])))
