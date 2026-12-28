"""Screen the frozen local exposure in a disposable three-second comparison."""

import argparse
import hashlib
import json
import os
import shutil
import tempfile
from itertools import pairwise
from pathlib import Path

import numpy as np

from . import delivery, focus_check, phase, sleeve, visible
from .finish import require, sha
from .temporal import _read


def inspect(pictures):
    focus = focus_check.run(pictures)
    motion = phase.run(pictures)
    pixels = focus["frames_bgr16_le_sha256"]
    require(pixels and pixels == motion["frames_bgr16_le_sha256"], "picture drift")
    rows = motion["pairs"]
    jumps = [
        b["frame"]
        for a, b in pairwise(rows)
        if a["cycles"] is not None
        and b["cycles"] is not None
        and abs(a["cycles"] - b["cycles"]) > 0.5
    ]
    return {
        "pixels": pixels,
        "focus": focus["result"],
        "errors": focus["errors"],
        "pairs": len(rows),
        "ambiguous": sum(row["cycles"] is None for row in rows),
        "jumps": jumps,
    }


def assemble(pair, proof, shot, prediction, pictures):
    require(proof["alternate"]["scene"] == prediction["scene"], "wrong scene")
    require(set(prediction["frames"]) == set(map(str, sleeve.PULL)), "incomplete prediction")
    digest = hashlib.sha256()
    for local in range(1, 73):
        frame = local + 60
        src = pair / "Retimed/Pictures" / f"{local:04}.png"
        signature = sha(src)
        digest.update(signature.encode("ascii"))
        dst = pictures / src.name
        if frame in sleeve.PULL:
            row = prediction["frames"][str(frame)]
            replacement = shot / "Pictures" / f"{frame:04}.png"
            require(row["input"] == signature, "different source")
            require(row["output"] == sha(replacement), "different prediction")
            shutil.copyfile(replacement, dst)
            require(sha(dst) == row["output"], "prediction changed")
            edge = 0 if frame in (71, 108) else 300
            require(np.array_equal(_read(src)[edge:], _read(dst)[edge:]), "outside sleeve")
        else:
            shutil.copyfile(src, dst)
            require(sha(dst) == signature, "copy changed")
        require(sha(src) == signature, "source changed")
    record = proof["deliveries"]["Retimed"]
    require(record["pictures_sha256"] == digest.hexdigest(), "different take")


def run(pair, original_id, shot, prediction_id, dest):
    for path in (pair, shot, dest.parent):
        require(path.is_dir() and path.resolve() == path, "use absolute physical paths")
    require(
        not os.path.lexists(dest) and not any(dest.is_relative_to(p) for p in (pair, shot)),
        "use a fresh external destination",
    )
    original = pair / "proof.json"
    exposure = shot / "proof.json"
    require(sha(original) == original_id and sha(exposure) == prediction_id, "wrong receipts")
    proof, prediction = (json.loads(f.read_bytes()) for f in (original, exposure))
    mix = pair / "Mix.wav"
    require(sha(mix) == proof["mix_sha256"], "wrong mix")
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        root = Path(tmp)
        job = root / "Trial"
        pictures = job / "Pictures"
        pictures.mkdir(parents=True)
        assemble(pair, proof, shot, prediction, pictures)
        delivery.deliver(pictures, mix, job / "Delivery", count=72)
        mapped = root / "Mapped"
        mapped.mkdir()
        for f in range(65, 130):
            shutil.copyfile(pictures / f"{f - 60:04}.png", mapped / f"{f:04}.png")
        preview = root / "Decoded"
        visible.extract(job / "Delivery/Iris.mp4", preview, 5, 69, offset=60)
        result = {
            "pair": original_id,
            "prediction": prediction_id,
            "delivery": sha(job / "Delivery/delivery.json"),
            "pictures": inspect(mapped),
            "movie": inspect(preview),
        }
        require(
            sha(original) == original_id
            and sha(exposure) == prediction_id
            and sha(mix) == proof["mix_sha256"],
            "input changed",
        )
        (job / "proof.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
        delivery._publish(job, dest)
        return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pair", type=Path)
    p.add_argument("original_id")
    p.add_argument("shot", type=Path)
    p.add_argument("prediction_id")
    p.add_argument("dest", type=Path)
    args = p.parse_args()
    print(run(**vars(args)))
