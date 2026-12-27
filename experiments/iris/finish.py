"""Build and verify the IRIS cut, a four-frame roll and an undo from one private job.

Run as python -m experiments.iris.finish. Inputs must be our own trusted output.
Display-referred 16-bit picture conform, with an independent Blender preview at every frame.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
import wave
from pathlib import Path

from . import delivery, edit

HERE = Path(__file__).resolve().parent
TAKES = (("Cut", 61), ("Revision", 65), ("Undo", 61))
FRAMES = range(1, 361)
CHANGED = [61, 62, 63, 64]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(path):
    edit.regular(path)
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fresh_media(root, width, *, check):
    """Build the two independent layers privately. A retry compares every old byte."""
    from .foley import make_audio
    from .titles import make_titles

    with tempfile.TemporaryDirectory(dir=root, prefix=".layers-") as tmp:
        for name in ("Audio", "Overlays"):
            new = Path(tmp) / name
            if name == "Audio":
                make_audio(new)
            else:
                make_titles(new, width)
            dest = root / name
            if check or os.path.lexists(dest):
                require(dest.is_dir() and not dest.is_symlink(), f"invalid {name}")

                def files(d):
                    return {p.name: sha(p) for p in d.iterdir()}

                require(files(new) == files(dest), f"changed {name}")
            else:
                delivery._publish(new, dest)


def plates(root):
    """Verify every receipt, including unused handles, against one saved scene."""
    edit.regular(root / "scene.json")
    spec = json.loads((root / "scene.json").read_text())
    source = sha(root / "Scene.blend")
    require(source == spec["sha256"], "changed scene")
    require(spec["width"] == 1920 and spec["samples"] == 144, "expected 1080p production exposure")
    expected = {n: sha(HERE / n) for n in ("scene.py", "diaphragm.py", "barrel.py", "closeup.csv")}
    require(expected == spec["sources"], "scene source drift")
    clock = []
    seen = set()
    for i, (folder, _, first, stop, _, _) in enumerate(edit.layout(61), 1):
        if folder == edit.TITLE:
            continue
        directory = root / folder
        require(not directory.parent.is_symlink() and not directory.is_symlink(), "linked plates")
        shot = []
        for frame in range(first, stop):
            doc = directory / f"{frame:04}.json"
            edit.regular(doc)
            row = json.loads(doc.read_text())
            value = sha(doc.with_suffix(".png"))
            require(
                (row["shot"], row["frame"], row["scene"], row["sha256"])
                == (i, frame, source, value),
                f"stale or exchanged plate {folder}/{frame}",
            )
            require(
                value not in seen and 0 < row["seconds"] < 86400, "duplicate or invalid exposure"
            )
            seen.add(value)
            shot.append(row["seconds"])
        clock.append({"frames": len(shot), "seconds": round(sum(shot), 4)})
    require(len(seen) == 392, "expected all frames and both sides of each cut")
    return {
        "scene": source,
        "scene_manifest": sha(root / "scene.json"),
        "plates": len(seen),
        "shots": clock,
        "seconds": round(sum(x["seconds"] for x in clock), 4),
    }


def pcm(path):
    import numpy as np

    edit.regular(path)
    with wave.open(str(path)) as w:
        require(w.getparams()[:3] == (2, 2, 48000), "sound format")
        data = w.readframes(w.getnframes())
        require(len(data) == w.getnframes() * 4, "truncated WAV")
        return np.frombuffer(data, dtype="<i2").reshape(-1, 2).astype(np.int32)


def verify_mix(root, path):
    import numpy as np

    audio = root / "Audio"
    main = pcm(audio / "Mix.wav")
    require(main.shape == (720000, 2), "bad clock")
    stems = ("Air", "Blades", "Mount", "Focus", "Contacts")
    require(np.array_equal(main, sum(pcm(audio / f"{k}.wav") for k in stems)), "stem sum")
    editor = pcm(path)
    pad = len(editor) - len(main)
    # Blender can pad the last output block. The master always uses the exact source.
    require(0 <= pad < 1024 and not editor[len(main) :].any(), "bad editor tail")
    error = int(np.max(np.abs(main - editor[: len(main)])))
    require(error <= 1, "editor mix drift")
    return {
        "max_pcm_delta": error,
        "editor_silent_padding": pad,
        "pcm_sha256": sha(audio / "Mix.wav"),
    }


def pick(frame, cut):
    """Editorial decision from first principles. Final image sequences stay 1-based."""
    require(1 <= frame <= 360, "frame outside film")
    if type(cut) is int:
        cut = (cut, 133, 205, 277)
    require(
        type(cut) is tuple
        and len(cut) == 4
        and all(
            type(f) is int and low <= f <= high
            for f, (low, high) in zip(
                cut, ((57, 65), (129, 137), (201, 209), (273, 281)), strict=True
            )
        ),
        "cut outside handles",
    )
    return 1 + sum(frame >= start for start in cut)


def composite(base, overlay):
    import numpy as np

    require(base.dtype == np.uint16 and base.shape[2:] == (3,), "RGB16 plate required")
    require(
        overlay.dtype == np.uint8 and overlay.shape == (*base.shape[:2], 4), "RGBA8 title required"
    )
    # The Blender VSE program is set to sRGB. Straight alpha, rounded once, no second AgX.
    alpha = overlay[:, :, 3:].astype(np.uint32)
    return ((base * (255 - alpha) + overlay[:, :, :3] * alpha * 257 + 127) // 255).astype(np.uint16)


def decoded(path, size, depth, channels):
    import cv2
    import numpy as np

    edit.regular(path)
    data = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    require(
        data is not None
        and data.dtype == np.dtype(depth)
        and data.shape == (size[1], size[0], channels),
        f"bad raster {path.name}",
    )
    return data


def conform(root, cut, probe, size, folder, *, writing):
    """Walk all source, conform and VSE frames. Independently check title pixel values."""
    import cv2
    import numpy as np

    hashes = []
    preview = []
    largest = 0
    for f in FRAMES:
        file = f"{f:04d}.png"
        src = root / "Plates" / f"{pick(f, cut):02}" / file
        plate = decoded(src, size, "uint16", 3)
        if f >= 277:
            layer = decoded(root / "Overlays" / file, size, "uint8", 4)
            plate = composite(plate, layer)
        dest = folder / file
        if writing:
            if f < 277:
                shutil.copyfile(src, dest)
            else:
                require(
                    cv2.imwrite(str(dest), plate, [cv2.IMWRITE_PNG_COMPRESSION, 2]), "title save"
                )
        if not np.array_equal(plate, decoded(dest, size, "uint16", 3)):
            raise ValueError(f"wrong lossless frame {f}")
        reference = ((plate.astype(np.uint32) + 128) // 257).astype(np.uint8)
        visible = decoded(probe / file, size, "uint8", 3)
        error = int(cv2.absdiff(reference, visible).max())
        require(error <= 1, f"editor differs by {error} codes at {f}")
        largest = max(largest, error)
        hashes.append(hashlib.sha256(memoryview(plate)).hexdigest())
        preview.append(hashlib.sha256(memoryview(visible)).hexdigest())
    require(len(set(hashes)) == len(FRAMES), "unexpected hold")
    return {"editor_rgb8_max_delta": largest, "lossless": hashes, "preview": preview}


def compare(takes):
    """Check the real revision and undo, separately for the disk conform and native editor."""
    results = {}
    for key in ("lossless", "preview"):
        first, second, undo = (t[key] for t in takes)
        require(len(first) == len(FRAMES) and first == undo, f"incorrect {key} undo")
        changed = [f for f, (x, y) in enumerate(zip(first, second, strict=True), 1) if x != y]
        require(changed == CHANGED, f"unexpected {key} edits")
        results[key] = {
            "changed": changed,
            "undo_equal": len(first),
            "sha256": [hashlib.sha256("".join(t[key]).encode("ascii")).hexdigest() for t in takes],
        }
    require(all(t["mix"] == takes[0]["mix"] for t in takes), "sound edit")
    return results


def blender(program, script, *args):
    command = [
        program,
        "--background",
        "--factory-startup",
        "--disable-autoexec",
        "--python-exit-code",
        "1",
        "--python",
        HERE / script,
        "--",
        *map(str, args),
    ]
    run = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        check=False,
    )
    if run.returncode:
        raise RuntimeError(f"{script} returned {run.returncode}\n{run.stdout[-1800:]}")


def picture_digest(folder):
    require(folder.is_dir() and not folder.is_symlink(), "expected a picture directory")
    expected = {f"{i:04}.png" for i in FRAMES}
    require({f.name for f in folder.iterdir()} == expected, "unexpected frame set")
    signatures = "".join(sha(folder / name) for name in sorted(expected))
    return hashlib.sha256(signatures.encode("ascii")).hexdigest()


def version(root, binary, index, size, dest, *, writing):
    name, cut = TAKES[index]
    scene = root / (name + ".blend")
    options = ["--name", name, "--cut", cut]
    if index:
        before, old = TAKES[index - 1]
        options.extend(["--from-name", before, "--from-cut", old])
    if writing and not os.path.lexists(scene):
        blender(binary, "edit.py", "roll" if index else "build", root, *options)
    original = sha(scene)
    output = dest / ("Cut" if name == "Undo" else name)
    frames = output / "Pictures"
    create = writing and name != "Undo"
    if create:
        frames.mkdir(parents=True)
    require(not output.is_symlink() and not frames.is_symlink(), "linked conform")
    with tempfile.TemporaryDirectory(prefix=".inspect-") as temp:
        probe = Path(temp) / "Native"
        blender(binary, "edit.py", "verify", root, *options, "--probe", probe, "--all-frames")
        result = conform(root, cut, probe, size, frames, writing=create)
        result.update(
            name=name,
            project=original,
            cut=cut,
            mix=verify_mix(root, probe / "Editor.wav"),
            picture_files=picture_digest(frames),
        )
    require(sha(scene) == original, "editor source changed")
    return result


def timeline(root, binary, dest, *, writing):
    size, _, identity = edit.media(root)
    results = []
    for i, (name, _) in enumerate(TAKES):
        print("Checking saved timeline", name, flush=True)
        results.append(version(root, binary, i, size, dest, writing=writing))
    proof = compare(results)
    for result in results:
        del result["lossless"], result["preview"]
    exports = {}
    for name in ("Cut", "Revision"):
        print("Checking both encoded streams", name, flush=True)
        mix = root / "Audio" / "Mix.wav"
        folder = dest / name
        archive = folder / "Delivery"
        action = delivery.deliver if writing else delivery.verify
        measured = action(folder / "Pictures", mix, archive, size=size)
        require(measured == json.loads((archive / "delivery.json").read_text()), "changed receipt")
        exports[name] = measured
    require(
        all(sha(root / (z["name"] + ".blend")) == z["project"] for z in results), "project drift"
    )
    require(edit.media(root)[2] == identity, "source changed during conform")
    return {"media": identity, "takes": results, "comparison": proof, "deliveries": exports}


def finish(root, binary, *, check):
    require(root.is_dir() and not root.is_symlink(), "expected private root")
    root = root.resolve()
    package = root / "Screen"
    if check:
        require(package.is_dir() and not package.is_symlink(), "missing release")
    elif os.path.lexists(package):
        raise FileExistsError(package)
    then = time.monotonic()
    start = plates(root)
    fresh_media(root, 1920, check=check)
    size, _, _ = edit.media(root)
    require(size == (1920, 1080), "production size")
    with tempfile.TemporaryDirectory(dir=root, prefix=".finishing-") as tmp:
        folder = package if check else Path(tmp) / "Screen"
        if not check:
            folder.mkdir(mode=0o700)
        with tempfile.TemporaryDirectory() as testdir:
            report = Path(testdir) / "rig.json"
            blender(binary, "inspect_rig.py", root, report)
            rig = json.loads(report.read_text())
        require(rig["passed"] and rig["sha256"] == start["scene"], "unverified rig")
        result = timeline(root, binary, folder, writing=not check)
        result.update(exposures=start, rig=rig)
        require(plates(root) == start, "plate drift during finishing")
        receipt = folder / "production.json"
        if check:
            edit.regular(receipt)
            require(json.loads(receipt.read_text()) == result, "release differs from measurements")
        else:
            with receipt.open("x") as file:
                json.dump(result, file, indent=2, allow_nan=False)
                file.write("\n")
            delivery._publish(folder, package)
        print(
            "Verified" if check else "Published",
            package,
            round(time.monotonic() - then, 2),
            "seconds",
        )
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--blender", default=os.environ.get("BLENDER_BIN", "blender"))
    parser.add_argument("--verify", action="store_true", help="recheck an existing release")
    args = parser.parse_args()
    finish(args.root, args.blender, check=args.verify)
