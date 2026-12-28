"""Apply one direction to a trusted, already approved local IRIS Polish package.

No Blender project files or scripts are accepted from the user direction.
This builds a fresh relative-path edit, reuses the untouched plates and all
audio, and measures real delivery and change. The original is the undo.
"""

import argparse
import json
import shutil
import tempfile
from hashlib import sha256
from pathlib import Path

from experiments.iris import candidate, delivery, edit, finish
from experiments.iris.finish import sha

from . import contract, export, iris, raster
from .contract import check

CUT = (61, 130, 208, 277)


def read_base(root, expected):
    file = root / "report.json"
    check(sha(file) == expected, "wrong control identity")
    doc = candidate._read(file)
    size, tracks, identity = edit.media(root)
    check(
        doc["starts"] == [1, *CUT] and size == candidate.SIZE and doc["media"] == identity,
        "wrong media",
    )
    check(
        doc["picture_files"] == finish.picture_digest(root / "Pictures")
        and doc["project"] == sha(root / "Candidate.blend"),
        "changed control",
    )
    check(doc["balance"]["file"] == sha(root / "Audio/Mix.wav"), "changed mix")
    check(sha(file) == expected, "control receipt changed")
    for name in ("Iris.mp4", "Master.mov"):
        check(
            sha(root / "Delivery" / name) == doc["delivery"]["files"][name]["sha256"],
            "changed control movie",
        )
    return doc, tracks


def _inputs(base, job, tracks, writing):
    paths = [Path("Audio") / k for k in ["sound.json", *tracks]]
    plates = [
        Path(folder) / f"{frame:04}.png"
        for folder, _, start, stop, _, _ in edit.layout(61)
        if folder != edit.TITLE
        for frame in range(start, stop)
    ]
    check(len(plates) == 392, "wrong number of plates")
    for name in paths + plates:
        left, right = base / name, job / name
        check(left.resolve() == left and right.resolve() == right, "linked media")
        identity = sha(left)
        if writing:
            right.parent.mkdir(parents=True, exist_ok=True)
            with left.open("rb") as src, right.open("xb") as dst:
                shutil.copyfileobj(src, dst)
        check(sha(right) == identity, "changed source layer")
    return len(plates)


def _art(job, note, scratch, writing):
    target = job / "Overlays"
    digest = raster.render(target if writing else scratch / "Expected", note)
    check(raster.pin(target) == digest, "wrong title")
    design, _ = export.checked(iris.layout(), note)
    for name, content in (
        ("Direction.json", json.dumps(design["note"], indent=2) + "\n"),
        ("IRIS.jsx", export.jsx_text((export.HERE / "shapes.jsx").read_text(), design["target"])),
    ):
        path = job / name
        if writing:
            with path.open("xb") as f:
                f.write(content.encode())
        check(sha(path) == sha256(content.encode()).hexdigest(), "different direction or script")
    return digest


def visible(before, after, a, b):
    """Changed pixels must lie within the union of the two matte supports."""
    diff = (before != after).any(axis=2)
    check(not (diff & (a[:, :, 3] == 0) & (b[:, :, 3] == 0)).any(), "change outside lettering")
    return int(diff.sum())


def compare(base, job, before, new):
    counts = {}
    prior = []
    for f, h in zip(finish.FRAMES, new, strict=True):
        name = f"{f:04}.png"
        original = finish.decoded(base / "Pictures" / name, candidate.SIZE, "uint16", 3)
        old = sha256(memoryview(original)).hexdigest()
        prior.append(old)
        if old == h:
            continue
        check(f >= 277, "change before the title")
        current = finish.decoded(job / "Pictures" / name, candidate.SIZE, "uint16", 3)
        check(sha256(memoryview(current)).hexdigest() == h, "stale edit")
        frames = [
            finish.decoded(r / "Overlays" / name, candidate.SIZE, "uint8", 4) for r in (base, job)
        ]
        n = visible(original, current, *frames)
        check(n > 0, "no pixel change")
        counts[str(f)] = n
    check(candidate._digest(prior) == before, "stale control")
    check(counts, "direction had no visible effect")
    return counts


def _released(root, identity):
    check(
        root.resolve(strict=True) == root and sha(root / "revision.json") == identity,
        "wrong revision",
    )
    doc = candidate._read(root / "revision.json")
    check(
        edit.media(root)[2] == doc["media"]
        and sha(root / "Candidate.blend") == doc["project"]
        and finish.picture_digest(root / "Pictures") == doc["picture_files"],
        "changed revision",
    )
    return doc


def run(base, identity, destination, blender, note, verify=None):
    base, destination = base.absolute(), destination.absolute()
    check(
        base == base.resolve(strict=True)
        and destination.parent == destination.parent.resolve(strict=True)
        and not base.is_relative_to(destination)
        and not destination.is_relative_to(base),
        "use separate, physical paths",
    )
    check(blender.is_absolute() and blender.is_file(), "trusted Blender path")
    write = verify is None
    if write:
        check(not destination.exists() and not destination.is_symlink(), "fresh destination")
    else:
        saved = _released(destination, verify)
    before, tracks = read_base(base, identity)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".title-") as work:
        scratch = Path(work)
        root = scratch / "Package" if write else destination
        if write:
            root.mkdir(mode=0o700)
        reused = _inputs(base, root, tracks, write)
        overlays = _art(root, note, scratch, write)
        media = edit.media(root)[2]
        version = candidate._timeline(
            root, blender, CUT, candidate.SIZE, scratch / "Replay", writing=write
        )
        check(version["mix"]["pcm_sha256"] == before["balance"]["file"], "editor audio")
        counts = compare(base, root, before["lossless"], version["lossless"])
        for k in ("preview", "lossless"):
            version[k] = candidate._digest(version[k])
        pair = candidate._movies(root, candidate.SIZE, before["balance"]["pcm"], check=not write)
        check(
            (before, tracks) == read_base(base, identity)
            and edit.media(root)[2] == media
            and sha(root / "Candidate.blend") == version["project"]
            and finish.picture_digest(root / "Pictures") == version["picture_files"],
            "finish drift",
        )
        result = {
            "parent": identity,
            "overlays": overlays,
            "media": media,
            "reused": reused,
            "affected_pixels": counts,
            "starts": [1, *CUT],
            "delivery": pair,
            **version,
            "direction": sha(root / "Direction.json"),
            "jsx": sha(root / "IRIS.jsx"),
        }
        if write:
            with (root / "revision.json").open("x") as output:
                json.dump(result, output, allow_nan=False, sort_keys=True, indent=2)
                output.write("\n")
            digest = sha(root / "revision.json")
            delivery._publish(root, destination)
        else:
            check(saved == result and sha(root / "revision.json") == verify, "changed verification")
            digest = verify
    return digest


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base", type=Path)
    p.add_argument("identity")
    p.add_argument("destination", type=Path)
    p.add_argument("--blender", required=True, type=Path)
    p.add_argument("--note", required=True, type=contract.note)
    p.add_argument("--verify")
    print(run(**vars(p.parse_args())))
