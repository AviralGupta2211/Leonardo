"""Make original and repaired CONTACT plates in the native gate.

Produce a 16-bit live sequence, a fixed-attachment negative control (crop only)
and five editable planes. Keep the native timestamps, solve and individual
element exposures. All paths are private. Leave an observed defect in the record.
"""

import argparse
import hashlib
import tempfile
from pathlib import Path
from time import monotonic

import cv2
import numpy as np

from experiments.iris.delivery import _publish

from . import attach, fitting, plate, stock, track
from .plate import digest, fresh, need, read, write

DOC = "assembly.json"


def version():
    return stock.sources(
        (
            "attach",
            "weave",
            "matte",
            "optical_fit",
            "stock",
            "fitting",
            "plate",
            "observe",
            "track",
        ),
        ("delivery",),
    )


def tile(folder, f):
    return folder / f"{f:04d}.png"


def save(path, pixels):
    need(pixels.dtype == np.uint16 and pixels.ndim in (2, 3), "expected full-range 16-bit")
    values = pixels
    if pixels.ndim == 3:
        need(pixels.shape[2] in (3, 4), "RGB or RGBA")
        values = pixels[:, :, [2, 1, 0, 3]] if pixels.shape[2] == 4 else pixels[:, :, ::-1]
    ok, result = cv2.imencode(".png", values, [cv2.IMWRITE_PNG_COMPRESSION, 2])
    need(ok, "image encoding")
    with fresh(path).open("xb") as stream:
        stream.write(result.tobytes())


def load(path, shape, channels):
    plate.physical(path)
    image = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    expected = (*shape, channels) if channels != 1 else shape
    need(image is not None and image.shape == expected and image.dtype == np.uint16, "image format")
    if channels == 4:
        return image[:, :, [2, 1, 0, 3]]
    return image if channels == 1 else image[:, :, ::-1]


def still(rig, f, width):
    return load(tile(rig / "Elements", f), (width * 9 // 16, width), 4)


def audit(root, pin):
    return stock.sealed(root, pin, DOC, version())


def rows(source, plan, tracks, rig, width):
    wanted = {r["source"]: r for r in plan["poses"]}
    base = tracks[track.REFERENCE_FRAME]
    static = {False: still(rig, 1, width), True: still(rig, plan["cues"][0][0], width)}
    for i, rgb in plate.frames(source):
        if i not in wanted:
            continue
        pose = wanted[i]
        f = pose["frame"]
        travel = attach.motion(plan["poses"], f - 1, tracks)
        item = still(rig, f, width)
        mixed, layers, stats = attach.finish(rgb, item, pose, travel)
        # Freeze registration at the setup point. Allow a change of state,
        # but no occlusion, motion blur, plate lighting or added shadow.
        fixed, _, ref = attach.finish(rgb, static[pose["active"]], base, (0.0, 0.0), simple=True)
        full = rgb.astype("uint16") * 257
        full[attach.BOX] = mixed
        yield (
            f,
            full,
            layers,
            fixed,
            {
                "frame": f,
                "source": i,
                "input_rgb": hashlib.sha256(rgb).hexdigest(),
                "tracked": stats,
                "fixed": ref,
            },
        )


def build(source, study, pin, rig, seal, ledger, destination):
    started = monotonic()
    stock.target(destination, study, rig)
    cv2.setNumThreads(1)
    code = version()
    original = plate.rights(source)
    plan = fitting.verify(study, pin)
    need(plan["timestamps_ms"] == plate.probe(source), "new timestamps")
    info = stock.camera(rig, seal, study=pin, expected=ledger)
    tracks = read(study / "tracks.json")["rows"]
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".lab-") as tmp:
        root = Path(tmp) / "Assembly"
        root.mkdir(mode=0o700)
        names = ("Live", "Fixed", "Coverage", "Visible", "Shadow", "Foreground", "Light")
        for name in names:
            (root / name).mkdir(mode=0o700)
        write(root / "license.json", original)
        results = []
        for f, full, layers, fixed, report in rows(source, plan, tracks, rig, info["width"]):
            need(f == len(results) + 1, "dropped source")
            save(tile(root / "Live", f), full)
            save(tile(root / "Fixed", f), fixed)
            for name, field in layers.items():
                need(
                    np.isfinite(field).all() and 0 <= field.min() and field.max() <= 1.00001,
                    "bad plane",
                )
                save(tile(root / name, f), np.rint(np.clip(field, 0, 1) * 65535).astype("uint16"))
            results.append(report)
        need(len(results) == fitting.LENGTH and code == version(), "incomplete or changed")
        write(root / "measurements.json", {"frames": results})
        need(
            plate.rights(source) == original and fitting.verify(study, pin) == plan, "changed study"
        )
        need(stock.camera(rig, seal, study=pin, expected=ledger) == info, "capture changed")
        write(
            root / DOC,
            {
                "code": code,
                "source": plate.SOURCE,
                "study": pin,
                "camera": info,
                "cues": plan["cues"],
                "files": stock.tree(root),
                "seconds_excluding_readback": round(monotonic() - started, 5),
            },
        )
        result = digest(root / DOC)
        audit(root, result)
        _publish(root, destination)
    print("ASSEMBLY", result, flush=True)
    for method in ("fixed", "tracked"):
        print(method, "leaks on foreground", sum(r[method]["leaked"] for r in results))
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("study", type=Path)
    p.add_argument("pin")
    p.add_argument("rig", type=Path)
    p.add_argument("seal")
    p.add_argument("receipts")
    p.add_argument("destination", type=Path)
    a = p.parse_args(argv)
    build(
        a.source.absolute(),
        a.study.absolute(),
        a.pin,
        a.rig.absolute(),
        a.seal,
        a.receipts,
        a.destination.absolute(),
    )


if __name__ == "__main__":
    main()
