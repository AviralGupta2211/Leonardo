"""Rebuild a verified Leonardo recut as editable IRIS strips, master it, then test undo.

Run recut --verify separately first. Use only trusted, stationary local projects.
The external digest binds the decision to its receipt. Decoded pictures are
checked independently against the plates and the reopened Blender edit.
"""

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path

from . import delivery, edit, finish
from .finish import require, sha

APPROVED = [1, 61, 133, 205, 277]


def read_note(root, receipt):
    folder = root / "Note"
    source = folder / "Recut.json"
    require(not folder.is_symlink() and not (folder / "Pictures").is_symlink(), "linked recut")
    edit.regular(source)
    require(source.stat().st_size <= 2_000_000, "recut receipt too large")
    data = source.read_bytes()
    require(hashlib.sha256(data).hexdigest() == receipt, "wrong recut receipt")
    record = json.loads(data)
    frames = record["starts"]
    require(
        record["schema"] == "leonardo-recut/1"
        and record["approved"] == record["before"] == APPROVED
        and isinstance(frames, list)
        and len(frames) == 5
        and all(type(f) is int for f in frames)
        and frames[0] == 1
        and frames != APPROVED,
        "expected a changed IRIS cut",
    )
    cut = tuple(frames[1:])
    edit.boundaries(cut)
    require(sha(root / "Audio/Mix.wav") == sha(folder / "Mix.wav") == record["mix"], "mix changed")
    pictures = folder / "Pictures"
    expected = {f"{f:04}.png" for f in finish.FRAMES}
    require({p.name for p in pictures.iterdir()} == expected, "missing or extra picture")
    require(
        {f: sha(pictures / f) for f in expected} == record["pictures"],
        "recut pictures changed",
    )
    return cut


def roll_and_read(root, program, name, cut, source, previous, pictures, check, size):
    def option(take):
        return str(take) if type(take) is int else ",".join(map(str, take))

    dest = root / (name + ".blend")
    opts = (
        "--name",
        name,
        "--cut",
        option(cut),
        "--from-name",
        source,
        "--from-cut",
        option(previous),
    )
    if not check and not os.path.lexists(dest):
        finish.blender(program, "edit.py", "roll", root, *opts)
    signature = sha(dest)
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "VSE"
        finish.blender(program, "edit.py", "verify", root, *opts, "--probe", probe, "--all-frames")
        evidence = finish.conform(root, cut, probe, size, pictures, writing=False)
        evidence["mix"] = finish.verify_mix(root, probe / "Editor.wav")
    require(sha(dest) == signature, "project changed")
    evidence["project"] = signature
    return evidence


def compare(cut, changed, restored, baseline):
    expected = [f for f in finish.FRAMES if finish.pick(f, cut) != finish.pick(f, 61)]
    report = {}
    for key in ("lossless", "preview"):
        after, undo = changed.pop(key), restored.pop(key)
        require(len(after) == len(undo) == 360, "short timeline")
        digest = hashlib.sha256("".join(undo).encode("ascii")).hexdigest()
        require(digest == baseline[key]["sha256"][0], f"failed {key} undo")
        seen = [n for n, (a, b) in enumerate(zip(after, undo, strict=True), 1) if a != b]
        require(seen == expected, f"unexpected {key} change")
        report[key] = {
            "changed": seen,
            "restored": digest,
            "directed": hashlib.sha256("".join(after).encode("ascii")).hexdigest(),
        }
    return report


def originals(root, record):
    """Verify the existing production against its saved measurements, without rebuilding it."""
    require(
        sha(root / "Scene.blend") == record["exposures"]["scene"]
        and sha(root / "scene.json") == record["exposures"]["scene_manifest"],
        "original scene changed",
    )
    for (name, cut), take in zip(finish.TAKES, record["takes"], strict=True):
        require(
            (take["name"], take["cut"], take["project"])
            == (name, cut, sha(root / (name + ".blend"))),
            "original timeline changed",
        )
        if name == "Undo":
            require(take["picture_files"] == record["takes"][0]["picture_files"], "undo drift")
            continue
        folder = root / "Screen" / name
        require(not folder.is_symlink(), "linked release")
        require(
            finish.picture_digest(folder / "Pictures") == take["picture_files"],
            "original pictures changed",
        )
        release = record["deliveries"][name]
        archive = folder / "Delivery"
        require(not archive.is_symlink(), "linked delivery")
        receipt = archive / "delivery.json"
        edit.regular(receipt)
        require(json.loads(receipt.read_text()) == release, "original delivery receipt changed")
        for movie in ("Iris.mp4", "Master.mov"):
            require(
                sha(archive / movie) == release["files"][movie]["sha256"], "original movie changed"
            )


def run(root, program, receipt, *, check):
    require(root.is_dir() and not root.is_symlink(), "expected production folder")
    root = root.resolve()
    out = root / "Direction"
    if check:
        require(out.is_dir() and not out.is_symlink(), "missing revision")
    elif os.path.lexists(out):
        raise FileExistsError(out)
    source = root / "Screen/production.json"
    require(not source.parent.is_symlink(), "linked original")
    signature = sha(source)
    original = json.loads(source.read_text())
    base = original["takes"][0]
    identity = sha(root / "Cut.blend")
    size, _, media_id = edit.media(root)
    require(
        base["name"] == "Cut" and base["project"] == identity and media_id == original["media"],
        "production changed",
    )
    originals(root, original)
    target = read_note(root, receipt)
    pictures = root / "Note/Pictures"
    changed = roll_and_read(root, program, "Directed", target, "Cut", 61, pictures, check, size)
    restored = roll_and_read(
        root, program, "Restored", 61, "Directed", target, root / "Screen/Cut/Pictures", check, size
    )
    proof = compare(target, changed, restored, original["comparison"])
    with tempfile.TemporaryDirectory(dir=root) as work:
        job = out if check else Path(work) / "Direction"
        if not check:
            job.mkdir(mode=0o700)
        action = delivery.verify if check else delivery.deliver
        archive = action(pictures, root / "Note/Mix.wav", job / "Delivery", size=size)
        require(
            json.loads((job / "Delivery/delivery.json").read_text()) == archive,
            "changed delivery receipt",
        )
        originals(root, original)
        require(
            read_note(root, receipt) == target
            and sha(source) == signature
            and sha(root / "Cut.blend") == identity
            and sha(root / "Directed.blend") == changed["project"]
            and sha(root / "Restored.blend") == restored["project"]
            and edit.media(root)[2] == original["media"],
            "source drift",
        )
        row = {
            "production": signature,
            "size": list(size),
            "receipt": receipt,
            "starts": [1, *target],
            "comparison": proof,
            "directed": changed,
            "restored": restored,
            "delivery": archive,
        }
        path = job / "report.json"
        if check:
            edit.regular(path)
            require(row == json.loads(path.read_text()), "revision changed")
        else:
            with path.open("x") as file:
                json.dump(row, file, indent=2, allow_nan=False)
                file.write("\n")
            delivery._publish(job, out)
        return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("receipt", help="expected SHA-256 of Note/Recut.json")
    parser.add_argument("--blender", required=True, type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    result = run(args.root, args.blender.resolve(strict=True), args.receipt, check=args.verify)
    print(json.dumps(result["comparison"]))


if __name__ == "__main__":
    main()
