"""Make an offline, relocatable handoff from trusted local Leonardo outputs only.

A checksum protects a copy of known work. It cannot establish the origin of unknown work.
The expected receipt must come from the authoring run over an independent channel.
"""

import argparse
import csv
import hashlib
import io
import json
import math
import re
import shutil
from pathlib import Path

from . import landmarks, layers, media, stage
from .stage import digest, require

STAGE = {
    "Reference.json": "reference_sha256",
    "Stage.usda": "usd_sha256",
    "OriginalScene.csv": "OriginalScene_sha256",
    "ReopenedScene.csv": "ReopenedScene_sha256",
    "OriginalPoses.csv": "OriginalPoses_sha256",
    "ReopenedPoses.csv": "ReopenedPoses_sha256",
}
CERT = "exchange.json"
LABEL = "Manifest.json"


def json_bytes(value):
    return (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def decisions(edit):
    return {"Original": edit["cuts"], "Revision": edit["revised"]}


def shotmap(edit):
    stream = io.StringIO()
    out = csv.writer(stream, lineterminator="\n")
    out.writerow(["edit", "frame", "start_24ths", "start_48000ths", "lens", "image", "title"])
    title = edit["title"]
    for version, cuts in decisions(edit).items():
        for frame in range(1, edit["frames"] + 1):
            index = sum(frame >= start for start in cuts)
            clip = edit["shots"][index - 1]
            require(clip["first"] <= frame <= clip["last"], "edit outside handles")
            filename = f"/{frame:04}.png"
            overlay = ""
            if title and title["first"] <= frame <= title["last"]:
                overlay = title["folder"] + filename
            out.writerow(
                (
                    version,
                    frame,
                    frame - 1,
                    (frame - 1) * 2000,
                    f"Lens{index:02}",
                    clip["folder"] + filename,
                    overlay,
                )
            )
    return stream.getvalue().encode()


def documents(edit):
    # Insert built-in literals only. Do not load a layout or execute code from a bundle.
    template = Path(__file__).with_name("edit.jsx").read_bytes()
    marker = b"/*__LAYOUT__*/null"
    require(template.count(marker) == 1, "wrong editor template")
    return {
        "Plan.json": json_bytes(edit),
        "ShotMap.csv": shotmap(edit),
        "Edit.jsx": template.replace(marker, json.dumps(edit, separators=(",", ":")).encode()),
    }


def inventory(root, files):
    paths = set(map(Path, files))
    entries = media._inventory(root, {p.name for p in root.iterdir()})
    require(entries == (paths, media._folders(paths)), "unexpected directory contents")


def verify_stage(root, edit, expected):
    from . import poses

    inventory(root, [*STAGE, CERT])
    require(digest(root / CERT) == expected, "stage receipt mismatch")
    doc = media._receipt(root / CERT)
    film = edit["film"]
    count, cuts, names = stage.CONFIG[film]
    n = 24 if film == "Forge" else 174
    require(
        doc["passed"] is True
        and doc["film"] == film
        and doc["frames"] == count
        and doc["cuts"] == cuts
        and doc["cameras"] == names
        and doc["parts"] == n
        and doc["rigid_mesh_checks"] == 2 * n * count
        and doc["limits"] == stage.LIMITS,
        "wrong or failed scene",
    )
    for key in decisions(edit):
        metrics = doc["edits"][key]
        require(metrics["passed"] is True and metrics["min_landmarks"] >= 8, "lost geometry")
        for field, limit in stage.LIMITS.items():
            v = metrics[field]
            require(
                type(v) in (int, float) and math.isfinite(v) and 0 <= v <= limit,
                "stage measurement out of bounds",
            )
    for name, key in STAGE.items():
        require(digest(root / name) == doc[key], "stage file changed")
    stage.subset((root / "Stage.usda").read_bytes(), count)
    ref = media._receipt(root / "Reference.json")
    require(
        ref["film"] == film
        and ref["fps"] == edit["fps"]
        and ref["raster"] == edit["size"]
        and ref["first_frame"] == ref["meters_per_unit"] == 1
        and ref["decisions"] == decisions(edit)
        and ref["cuts"] == cuts
        and ref["cameras"] == {f"Lens{i:02}": name for i, name in enumerate(names, 1)}
        and len(ref["parts"]) == n
        and len(ref["clip_from_world_by_camera"]) == count,
        "incorrect timing or scene convention",
    )
    result = landmarks.check(film, root / "OriginalScene.csv", root / "ReopenedScene.csv")
    require(result["passed"] is True, "landmarks drifted")
    movement = poses.check(film, root / "OriginalPoses.csv", root / "ReopenedPoses.csv")
    require(
        movement["passed"] is True and movement["rows"] == count * n and movement == doc["poses"],
        "part animation drifted",
    )
    return doc["source"]


def source_id(source, film):
    media._directory(source)
    if film == "Forge":
        media._directory(source / "Studio")
        receipt = source / "Studio/frames.json"
        blend = source / "Studio/Forge-Studio.blend"
        key = "identity"
    else:
        receipt = source / "scene.json"
        blend = source / "Scene.blend"
        key = "sha256"
    require(receipt.is_file() and not receipt.is_symlink(), "missing scene receipt")
    sha = digest(blend)
    require(sha == media._receipt(receipt)[key], "source receipt mismatch")
    return sha


def files(hashes, dest, docs):
    out = dict(hashes)
    for name in docs:
        out[name] = digest(dest / name)
    for name in (*STAGE, CERT):
        out["Stage/" + name] = digest(dest / "Stage" / name)
    return out


def create(film, source, stage_root, dest, stage_sha, approved_layers):
    edit = media.plan(film)
    origin = source_id(source, film)
    require(verify_stage(stage_root, edit, stage_sha) == origin, "stage belongs to another scene")
    layers.check(film, source, approved_layers)
    media._directory(dest.parent)
    dest.mkdir(mode=0o700)  # Exclusive. A failed attempt gets a new path on retry.
    hashes = media.transfer(source, dest, film)
    require(layers.fingerprint(film, hashes) == approved_layers, "copied layers differ")
    docs = documents(edit)
    copy = dest / "Stage"
    copy.mkdir(mode=0o700)
    for name in (*STAGE, CERT):
        with (copy / name).open("xb") as f, (stage_root / name).open("rb") as inp:
            shutil.copyfileobj(inp, f)
    require(verify_stage(copy, edit, stage_sha) == origin, "stage copy changed")
    for name, data in docs.items():
        with (dest / name).open("xb") as f:
            f.write(data)
    manifest = files(hashes, dest, docs)
    inventory(dest, manifest)
    require(source_id(source, film) == origin, "scene changed")
    layers.check(film, source, approved_layers)
    # Manifest is written last. Retain the digest only after full re-verification.
    with (dest / LABEL).open("xb") as f:
        f.write(json_bytes(manifest))
    return verify(film, dest, digest(dest / LABEL))


def verify(film, dest, expected):
    edit = media.plan(film)
    docs = documents(edit)
    names = {p.as_posix() for p in media._paths(edit)}
    paths = names | set(docs) | {"Stage/" + x for x in (*STAGE, CERT)}
    inventory(dest, paths | {LABEL})
    require(digest(dest / LABEL) == expected, "package receipt mismatch")
    manifest = media._receipt(dest / LABEL)
    require(set(manifest) == paths, "wrong manifest")
    # All paths above come from the code. Check hashes before decoding.
    for name in sorted(paths):
        require(digest(dest / name) == manifest[name], "modified package file")
    for name, data in docs.items():
        require(hashlib.sha256(data).hexdigest() == manifest[name], "noncanonical editor document")
    scene = verify_stage(dest / "Stage", edit, manifest["Stage/" + CERT])
    media_hashes = media.verify(dest, film)
    require(files(media_hashes, dest, docs) == manifest, "verification mismatch")
    return {
        "film": film,
        "source": scene,
        "files": len(manifest),
        "media": len(media_hashes),
        "manifest_sha256": expected,
        "layers_sha256": layers.fingerprint(film, media_hashes),
        "passed": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="action")
    for how in ("create", "verify"):
        cmd = commands.add_parser(how)
        cmd.add_argument("film", choices=("Forge", "Iris"))
        if how == "create":
            cmd.add_argument("--layers", required=True, help="approved sound and title digest")
            cmd.add_argument("source", type=Path)
            cmd.add_argument("stage", type=Path)
        cmd.add_argument("destination", type=Path)
        cmd.add_argument(
            "expected",
            help="trusted SHA-256 of stage exchange.json for create, Manifest.json for verify",
        )
    args = parser.parse_args()
    require(re.fullmatch("[a-f0-9]{64}", args.expected), "invalid sha256")
    if args.action == "create":
        receipt = create(
            args.film, args.source, args.stage, args.destination, args.expected, args.layers
        )
    else:
        receipt = verify(args.film, args.destination, args.expected)
    print(json.dumps(receipt, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
