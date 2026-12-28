"""Portable records for one original shoot. Only private locally authored sources.

Keep the scene receipt digest off the writable copy. Release verification
also binds the complete set of exposure receipts including hardware labels.
"""

import hashlib
import json
import math
import os
import re
import shutil
import stat
import struct
import tempfile
from pathlib import Path

from .flight import SHOTS, frames

HERE = Path(__file__).resolve().parent
INPUTS = (
    "anatomy",
    "flight",
    "forest",
    "leaf",
    "membrane",
    "planform",
    "records",
    "runoff",
    "scales",
    "setpiece",
    "shoot",
)
PNG = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"


def need(ok, message):
    if not ok:
        raise ValueError(message)


def physical(path, kind="file"):
    if kind not in ("file", "directory"):
        raise ValueError("kind")
    path = Path(path)
    need(path.absolute() == path.resolve(), f"linked component in {path.name}")
    attrs = path.lstat()
    ok = (
        stat.S_ISREG(attrs.st_mode) and attrs.st_nlink == 1
        if kind == "file"
        else stat.S_ISDIR(attrs.st_mode)
    )
    need(ok, f"expected unlinked {kind} at {path.name}")
    return path


def fresh(path):
    path = Path(path)
    physical(path.parent, "directory")
    need(path.name not in (".", "..", "") and not os.path.lexists(path), "use a fresh path")
    return path


def digest(path):
    with physical(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def token(s):
    need(isinstance(s, str) and re.fullmatch(r"[0-9a-f]{64}", s), "expected sha256")
    return s


def canonical(data):
    return (json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def write(path, data):
    with fresh(path).open("xb") as out:
        out.write(canonical(data))


def read(path):
    data = physical(path).read_bytes()
    doc = json.loads(data)
    need(isinstance(doc, dict) and data == canonical(doc), f"noncanonical record {path.name}")
    return doc


def source_digests():
    files = [HERE / (n + ".py") for n in INPUTS]
    files.extend(HERE.parent / "iris" / (n + ".py") for n in ("scene", "barrel", "diaphragm"))
    return {str(f.relative_to(HERE.parent)): digest(f) for f in files}


def metadata(root, seal):
    physical(root, "directory")
    path = root / "scene.json"
    need(digest(path) == token(seal), "changed build manifest")
    spec = read(path)
    need(spec["sources"] == source_digests(), "scene author or receipt code changed")
    need(spec["scene"] == digest(root / "Scene.blend"), "changed owner")
    need(spec["fps"] == 24 and spec["clock"] == [1, 240], "wrong frame clock")
    need(spec["width"] in (320, 640, 960, 1280, 1920), "wrong width")
    need(type(spec["samples"]) is int and 8 <= spec["samples"] <= 1024, "sample count")
    need(type(spec["adaptive"]) in (float, int) and 0 <= spec["adaptive"] <= 0.1, "threshold")
    return spec


def coordinates():
    for i in range(1, len(SHOTS) + 1):
        for f in frames(i):
            yield i, f


def plate(root, shot, frame):
    return root / "Plates" / f"{shot:02d}" / f"{frame:04d}.png"


def inspect_plate(out, identity, shot, frame, spec):
    path = out.with_suffix(".json")
    row = read(path)
    need(
        set(row) == {"shot", "frame", "manifest", "hardware", "seconds", "sha256"},
        "unexpected fields",
    )
    need(
        type(row["shot"]) is type(row["frame"]) is int
        and (row["shot"], row["frame"]) == (shot, frame),
        "wrong time",
    )
    need(row["manifest"] == identity, "changed render input")
    need(isinstance(row["hardware"], str) and row["hardware"].strip(), "missing device")
    elapsed = row["seconds"]
    need(
        type(elapsed) in (float, int) and math.isfinite(elapsed) and 0 < elapsed < 86400, "bad time"
    )
    need(row["sha256"] == digest(out), f"bad image {shot}/{frame}")
    w = spec["width"]
    with out.open("rb") as fd:
        need(
            fd.read(26) == PNG + struct.pack(">IIBB", w, w * 9 // 16, 16, 2), "expected RGB16 plate"
        )
    return row


def inventory(root, identity, spec, *, hardware=None, partial=False):
    """An incomplete pair is a fault even in a resumable production."""
    base = root / "Plates"
    rows = {}
    seen = set()
    ledger = hashlib.sha256()
    totals = []
    if partial and not os.path.lexists(base):
        return rows, None
    physical(base, "directory")
    names = {p.name for p in base.iterdir()}
    expected = {f"{i:02d}" for i in range(1, len(SHOTS) + 1)}
    need(names <= expected, "unexpected shot folders")
    for i, _ in enumerate(SHOTS, 1):
        folder = base / f"{i:02d}"
        seconds = 0.0
        if partial and folder.name not in names:
            continue
        physical(folder, "directory")
        contents = {p.name for p in folder.iterdir()}
        for f in frames(i):
            path = plate(root, i, f)
            receipt = path.with_suffix(".json")
            pair = {path.name, receipt.name}
            if partial and pair.isdisjoint(contents):
                continue
            need(pair <= contents, f"missing or incomplete plate {i}/{f}")
            contents -= pair
            row = inspect_plate(path, identity, i, f, spec)
            hardware = hardware or row["hardware"]
            need(hardware == row["hardware"], "different hardware")
            need(row["sha256"] not in seen, "repeated exposure")
            seen.add(row["sha256"])
            seconds += row["seconds"]
            ledger.update(bytes.fromhex(digest(receipt)))
            rows[i, f] = row
        need(not contents, f"unexpected files in shot {i}")
        totals.append(round(seconds, 5))
    return rows, {
        "plates": len(rows),
        "hardware": hardware,
        "shots_s": totals,
        "receipts": ledger.hexdigest(),
        "seconds": round(sum(totals), 5),
    }


def recover(source, identity, destination):
    """Rescue only complete, verified exposure pairs into a new sibling shoot."""
    source, destination = Path(source), Path(destination)
    spec = metadata(source, identity)
    fresh(destination)
    need(destination.parent.resolve() == source.parent.resolve(), "expected sibling")
    with tempfile.TemporaryDirectory(dir=source.parent) as tmp:
        root = Path(tmp) / "Restored"
        root.mkdir(mode=0o700)
        for file in ("scene.json", "Scene.blend"):
            shutil.copy2(source / file, root / file)
        for i, f in coordinates():
            path = plate(source, i, f)
            proof = path.with_suffix(".json")
            if os.path.lexists(path) and os.path.lexists(proof):
                inspect_plate(path, identity, i, f, spec)
                out = plate(root, i, f)
                out.parent.mkdir(exist_ok=True, parents=True)
                shutil.copy2(path, out)
                shutil.copy2(proof, out.with_suffix(".json"))
        metadata(root, identity)
        rows, _ = inventory(root, identity, spec, partial=True)
        from experiments.iris.delivery import _publish

        _publish(root, destination)
    return sorted(set(coordinates()) - rows.keys())
