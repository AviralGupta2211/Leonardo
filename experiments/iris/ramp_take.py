"""Conform the IRIS focus ramp and restore its control from stationary local projects.

The replacement range is on the film clock. The changed list counts decoded
16-bit pixel differences, independent of PNG compression and movie prediction.
"""

import argparse
import hashlib
import json
import math
import os
import subprocess
import tempfile
import wave
from pathlib import Path

import cv2
import numpy as np

from . import delivery, edit, operator_check
from .finish import require, sha
from .operator_check import FRAMES

REPLACEMENTS = range(71, 109)
FIELDS = ("width", "samples", "gain", "blender", "objects", "sources")
START = (FRAMES.start - 1) * 2000
SAMPLES = len(FRAMES) * 2000


def _directory(path):
    require(".." not in path.parts, "use direct local paths")
    for part in (*reversed(path.parents), path):
        require(not part.is_symlink() and part.is_dir(), "missing or linked directory")


def _destination(original, alternate, dest):
    _directory(dest.parent)
    if os.path.lexists(dest):
        raise FileExistsError("destination already exists")
    for root in (original, alternate):
        _directory(root)
        require(not any(p.samefile(root) for p in dest.parents), "output inside a source")


def _inventory(original, alternate):
    """Only bind the two scene files, requested plates and receipts, and original mix."""
    _directory(original / "Audio")
    files = [original / "Audio/Mix.wav"]
    for root, frames in ((original, FRAMES), (alternate, REPLACEMENTS)):
        folder = root / "Plates/02"
        _directory(folder)
        names = [f"{f:04}.{ext}" for f in frames for ext in ("png", "json")]
        if root == alternate:
            require(
                {p.name for p in folder.parent.iterdir()} == {"02"}
                and {p.name for p in folder.iterdir()} == set(names),
                "expected exactly the 38 replacement plates and receipts",
            )
        files.extend((root / "Scene.blend", root / "scene.json"))
        files.extend(folder / name for name in names)
    return {path: sha(path) for path in files}


def _read(path, inventory):
    edit.regular(path)
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == inventory[path], "source changed while reading")
    return data


def _record(path, inventory):
    value = json.loads(_read(path, inventory))
    require(isinstance(value, dict), "expected a JSON object")
    return value


def _scenes(original, alternate, inventory):
    control, ramp = (_record(p / "scene.json", inventory) for p in (original, alternate))
    owner, scene = (inventory[p / "Scene.blend"] for p in (original, alternate))
    require(
        control.get("sha256") == owner == ramp.get("owner")
        and ramp.get("sha256") == scene != owner,
        "wrong scene or owner",
    )
    for key in FIELDS:
        require(
            key in control
            and key in ramp
            and control[key] == ramp[key]
            and type(control[key]) is type(ramp[key]),
            f"changed {key}",
        )
    width = control["width"]
    require(type(width) is int and width > 0 and width % 32 == 0, "bad 16:9 size")
    return width, width * 9 // 16


def _exposures(root, frames, inventory, devices):
    scene = inventory[root / "Scene.blend"]
    receipts = []
    for frame in frames:
        path = root / "Plates/02" / f"{frame:04}.json"
        row = _record(path, inventory)
        plate = inventory[path.with_suffix(".png")]
        require(
            type(row.get("shot")) is int
            and type(row.get("frame")) is int
            and (row["shot"], row["frame"], row.get("scene"), row.get("sha256"))
            == (2, frame, scene, plate),
            f"wrong receipt for frame {frame}",
        )
        seconds, device = row.get("seconds"), row.get("hardware")
        require(type(seconds) in (int, float) and 0 < seconds < 86400, "invalid exposure time")
        require(isinstance(device, str) and device.strip(), "missing render device")
        devices.add(device)
        receipts.append(
            {
                "frame": frame,
                "receipt_sha256": inventory[path],
                "plate_sha256": plate,
                "seconds": seconds,
            }
        )
    return {
        "scene": scene,
        "manifest": inventory[root / "scene.json"],
        "receipts": receipts,
        "seconds": round(math.fsum(row["seconds"] for row in receipts), 4),
    }


def _plate(path, inventory, size):
    data = _read(path, inventory)
    require(
        edit.png_size(data, False, path.name) == size and data[24] == 16,
        f"expected RGB16 plate {path.name}",
    )
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
    require(
        image is not None and image.dtype == np.uint16 and image.shape == (*size[::-1], 3),
        f"bad plate decode {path.name}",
    )
    return data, hashlib.sha256(memoryview(image)).digest()


def _pictures(job, original, alternate, inventory, size):
    """Build Retimed first. Undo its substitutions into a second, independent sequence."""
    before, after = (job / name / "Pictures" for name in ("Original", "Retimed"))
    for folder in (before, after):
        folder.mkdir(parents=True)
    changed = []
    for index, frame in enumerate(FRAMES, 1):
        src = Path("Plates/02") / f"{frame:04}.png"
        name = f"{index:04}.png"
        data, pixels = _plate(
            (alternate if frame in REPLACEMENTS else original) / src, inventory, size
        )
        with (after / name).open("xb") as out:
            out.write(data)
        if frame in REPLACEMENTS:
            data, restored = _plate(original / src, inventory, size)
            if restored != pixels:
                changed.append(frame)
        else:
            edit.regular(after / name)
            data = (after / name).read_bytes()
        with (before / name).open("xb") as out:
            out.write(data)
    return changed


def _check_pictures(folder, original, alternate, inventory):
    _directory(folder)
    names = [f"{i:04}.png" for i in range(1, len(FRAMES) + 1)]
    require({p.name for p in folder.iterdir()} == set(names), "wrong picture sequence")
    digest = hashlib.sha256()
    for name, frame in zip(names, FRAMES, strict=True):
        root = alternate if frame in REPLACEMENTS else original
        actual = sha(folder / name)
        require(actual == inventory[root / "Plates/02" / f"{frame:04}.png"], "conform drift")
        digest.update(actual.encode("ascii"))
    return digest.hexdigest()


def _audio(source, mix):
    operator_check.clip(source, mix)
    with wave.open(str(source), "rb") as full, wave.open(str(mix), "rb") as cut:
        pcm = full.readframes(720000)
        require(len(pcm) == 720000 * 4, "truncated source mix")
        excerpt = pcm[START * 4 : (START + SAMPLES) * 4]
        require(
            cut.getparams()[:4] == (2, 2, 48000, SAMPLES) and cut.readframes(SAMPLES) == excerpt,
            "incorrect soundtrack excerpt",
        )
    return hashlib.sha256(excerpt).hexdigest()


def _check_delivery(folder, report, pcm, size):
    _directory(folder)
    receipt = folder / "delivery.json"
    identity = sha(receipt)
    require(json.loads(receipt.read_text()) == report, "delivery receipt drift")
    require(
        (report["frames"], report["fps"], report["size"]) == (len(FRAMES), 24, list(size))
        and (report["sample_rate"], report["samples_per_channel"], report["pcm_sha256"])
        == (48000, SAMPLES, pcm),
        "wrong delivery clock or soundtrack",
    )
    files = report["files"]
    master, movie = files["Master.mov"], files["Iris.mp4"]
    require(
        master["pcm_exact"]
        and master["decoded_samples"] == SAMPLES
        and movie["decoded_samples"] - SAMPLES == movie["padding_samples"]
        and 0 <= movie["padding_samples"] < 1024,
        "lost audio samples",
    )
    for name in ("Master.mov", "Iris.mp4"):
        require(
            files[name]["stream_replay"] and sha(folder / name) == files[name]["sha256"],
            "delivery stream drift",
        )
    return {
        "receipt_sha256": identity,
        "mp4_sha256": movie["sha256"],
        "master_sha256": master["sha256"],
        "aac_decoded_samples": movie["decoded_samples"],
        "aac_padding_samples": movie["padding_samples"],
        "master_pcm_exact": master["pcm_exact"],
    }


def _deliver(job, original, alternate, inventory, size):
    mix = job / "Mix.wav"
    pcm = _audio(original / "Audio/Mix.wav", mix)
    clip = sha(mix)
    reports = {}
    for name in ("Original", "Retimed"):
        folder = job / name
        reports[name] = delivery.deliver(
            folder / "Pictures", mix, folder / "Delivery", count=len(FRAMES), size=size
        )
    require(sha(mix) == clip, "clip drift")
    deliveries = {}
    for name, report in reports.items():
        folder = job / name
        result = _check_delivery(folder / "Delivery", report, pcm, size)
        source = original if name == "Original" else alternate
        result["pictures_sha256"] = _check_pictures(
            folder / "Pictures", original, source, inventory
        )
        deliveries[name] = result
    return {"deliveries": deliveries, "pcm_sha256": pcm, "mix_sha256": clip}


def _conform(job, original, alternate):
    inventory = _inventory(original, alternate)
    size = _scenes(original, alternate, inventory)
    devices = set()
    control = _exposures(original, FRAMES, inventory, devices)
    ramp = _exposures(alternate, REPLACEMENTS, inventory, devices)
    require(len(devices) == 1, "mixed render hardware")
    changed = _pictures(job, original, alternate, inventory, size)
    evidence = _deliver(job, original, alternate, inventory, size)
    require(_inventory(original, alternate) == inventory, "source drift")
    return {
        "shot": 2,
        "first_frame": FRAMES.start,
        "frames": len(FRAMES),
        "fps": 24,
        "duration_seconds": len(FRAMES) / 24,
        "size": list(size),
        "sample_rate": 48000,
        "start_sample": START,
        "samples_per_channel": SAMPLES,
        "lost_samples": 0,
        "source_mix_sha256": inventory[original / "Audio/Mix.wav"],
        "original": control,
        "alternate": ramp,
        "hardware_sha256": hashlib.sha256(devices.pop().encode()).hexdigest(),
        "hardware_consistent": True,
        "rerender_seconds": ramp["seconds"],
        "replaced": list(REPLACEMENTS),
        "replaced_count": len(REPLACEMENTS),
        "changed_basis": "decoded RGB16 plates",
        "changed": changed,
        "changed_count": len(changed),
        "restored_frames": len(FRAMES),
        "sources_preserved": True,
        **evidence,
    }


def run(original, alternate, dest):
    original, alternate, dest = (p.absolute() for p in (original, alternate, dest))
    _destination(original, alternate, dest)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".ramp-") as tmp:
        job = Path(tmp) / "Take"
        job.mkdir(mode=0o700)
        proof = _conform(job, original, alternate)
        with (job / "proof.json").open("x") as f:
            json.dump(proof, f, indent=2, allow_nan=False)
            f.write("\n")
        delivery._publish(job, dest)
    return proof


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("original", "alternate", "dest"):
        parser.add_argument(name, type=Path, metavar=name.upper())
    args = parser.parse_args()
    try:
        proof = run(args.original, args.alternate, args.dest)
    except FileExistsError:
        parser.error("destination already exists")
    except (OSError, EOFError, wave.Error, cv2.error, subprocess.SubprocessError) as exc:
        parser.error(f"local take failed ({type(exc).__name__})")
    except ValueError as exc:
        # File guards and FFmpeg diagnostics may include private absolute paths.
        reason = str(exc)
        parser.error("invalid local input or export" if "/" in reason or "\\" in reason else reason)
    print(json.dumps({k: proof[k] for k in ("frames", "changed_count", "rerender_seconds")}))


if __name__ == "__main__":
    main()
