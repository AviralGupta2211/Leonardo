"""Publish or recheck a separate IRIS edit from two trusted, stationary render trees.

Keep the directed cut. Substitute the ramp exposures in shot 2. Preserve the mix
by default. Use --follow only for a separate audition after the matched comparison.
The editable project owns its media. Render receipts stay with their two source scenes.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from . import delivery, direct, edit, finish, ramp
from .finish import require, sha

SIZE = (1920, 1080)
REPLACEMENTS = range(ramp.START, ramp.END + 1)


def _locations(original, alternate, dest, check):
    roots = [original.absolute(), alternate.absolute(), dest.absolute()]
    if not check and os.path.lexists(dest):
        raise FileExistsError(dest)
    for i, path in enumerate(roots):
        existing = path.parent if i == 2 and not check else path
        require(
            existing.is_dir() and not any(p.is_symlink() for p in (existing, *existing.parents)),
            "expected real directories",
        )
        for j, other in enumerate(roots):
            if i != j and other.exists():
                require(
                    not any(p.samefile(other) for p in (existing, *existing.parents)),
                    "use separate trees",
                )
    return [p.resolve() for p in roots]


def _read(path):
    edit.regular(path)
    return json.loads(path.read_bytes())


def _digest(hashes):
    return hashlib.sha256("".join(hashes).encode("ascii")).hexdigest()


def _production(root, receipt):
    path = root / "Screen/production.json"
    require(not path.parent.is_symlink(), "linked original")
    production = _read(path)
    size, tracks, media = edit.media(root)
    require(size == SIZE and media == production["media"], "original media drift")
    exposures = finish.plates(root)
    require(exposures == production["exposures"], "original exposures changed")
    require(
        production["rig"]["passed"] and production["rig"]["sha256"] == exposures["scene"],
        "wrong original rig",
    )
    direct.originals(root, production)
    # The editor receipt hashes the WAV file. Delivery hashes just the PCM samples.
    mix = sha(root / "Audio/Mix.wav")
    require(all(t["mix"]["pcm_sha256"] == mix for t in production["takes"]), "original mix drift")
    cut = direct.read_note(root, receipt)
    edits = [f for f in finish.FRAMES if finish.pick(f, cut) != finish.pick(f, 61)]
    require(len(edits) == 6, "expected the six-frame direction")
    receipts = _digest(
        sha(root / folder / f"{f:04}.json")
        for folder, _, first, stop, _, _ in edit.layout(61)
        if folder != edit.TITLE
        for f in range(first, stop)
    )
    proof = {
        "production": sha(path),
        "scene": exposures["scene"],
        "media": media,
        "mix_file": mix,
        "pcm": production["deliveries"]["Cut"]["pcm_sha256"],
        "receipts": receipts,
        "cut_pixels": production["comparison"]["lossless"]["sha256"][0],
        "receipt": receipt,
        "starts": [1, *cut],
        "edits": edits,
    }
    return proof, size, tracks


def _alternate(original, alternate):
    control = _read(original / "scene.json")
    path = alternate / "scene.json"
    spec = _read(path)
    scene = sha(alternate / "Scene.blend")
    owner = control["sha256"]
    planner = sha(Path(ramp.__file__))
    require(
        {"width", "samples", "gain", "objects", "blender", "sources"} <= control.keys()
        and "owner" not in control
        and scene != owner
        and isinstance(spec.get("map"), str)
        and re.fullmatch("[a-f0-9]{64}", spec["map"])
        and spec == dict(control, owner=owner, sha256=scene, map=spec["map"], planner=planner),
        "wrong ramp scene, owner, map or planner",
    )
    proof = {"owner": owner, "scene": scene, "map": spec["map"]}
    plan = alternate / "ramp.json"
    if os.path.lexists(plan):
        data = _read(plan)
        require(all(data[k] == v for k, v in proof.items()), "ramp plan drift")
        proof["plan"] = sha(plan)

    receipts, seconds = _exposures(alternate / "Plates/02", scene)
    return dict(proof, manifest=sha(path), planner=planner, receipts=receipts, seconds=seconds)


def _exposures(folder, scene):
    require(
        not folder.parent.is_symlink()
        and not folder.is_symlink()
        and {p.name for p in folder.parent.iterdir()} == {"02"}
        and {p.name for p in folder.iterdir()}
        == {f"{f:04}.{ext}" for f in REPLACEMENTS for ext in ("png", "json")},
        "expected only the 38 shot 2 exposures",
    )
    receipts = {}
    seconds = 0
    for f in REPLACEMENTS:
        doc = folder / f"{f:04}.json"
        row = _read(doc)
        require(
            type(row["shot"]) is int
            and type(row["frame"]) is int
            and (row["shot"], row["frame"], row["scene"], row["sha256"])
            == (2, f, scene, sha(doc.with_suffix(".png")))
            and type(row["seconds"]) in (int, float)
            and 0 < row["seconds"] < 86400
            and isinstance(row["hardware"], str)
            and row["hardware"].strip(),
            f"wrong ramp exposure {f}",
        )
        seconds += row["seconds"]
        receipts[doc.name] = sha(doc)
    return receipts, round(seconds, 4)


def _layers(original, alternate, job, tracks, *, writing, audition=None):
    """Bind every editable element, including strips' unused handles, to its actual owner."""

    def element(source, relative):
        src, dst = source / relative, job / relative
        edit.regular(src)
        if writing:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
        require(sha(src) == sha(dst), f"changed layer {relative}")

    if not writing:
        # Reject linked directories before reading individual elements.
        identity = edit.media(job)[2]
    for name in ["sound.json", *tracks]:
        changed = audition is not None and name in ("Focus.wav", "Mix.wav")
        element(audition if changed else original, f"Audio/{name}")
    for folder, _, first, stop, _, _ in edit.layout(61):
        for f in range(first, stop):
            source = alternate if folder == "Plates/02" and f in REPLACEMENTS else original
            element(source, f"{folder}/{f:04}.png")
    return edit.media(job)[2] if writing else identity


def _compare(original, proof, size, hashes):
    """Check both reference films against their plates, independent of PNG encoding."""

    def pixels(path):
        return hashlib.sha256(memoryview(finish.decoded(path, size, "uint16", 3))).hexdigest()

    note, base = [], []
    for f, candidate in zip(finish.FRAMES, hashes, strict=True):
        name = f"{f:04}.png"
        directed = pixels(original / "Note/Pictures" / name)
        approved = pixels(original / "Screen/Cut/Pictures" / name)
        # Elsewhere the candidate conform already checked the original plate and title.
        expected = pixels(original / "Plates/02" / name) if f in REPLACEMENTS else candidate
        require(directed == expected, f"wrong Note picture {f}")
        if f in proof["edits"]:
            plate = original / "Plates" / f"{finish.pick(f, 61):02}" / name
            image = finish.decoded(plate, size, "uint16", 3)
            if f >= 277:
                layer = finish.decoded(original / edit.TITLE / name, size, "uint8", 4)
                image = finish.composite(image, layer)
            expected = hashlib.sha256(memoryview(image)).hexdigest()
        require(approved == expected, f"wrong Cut picture {f}")
        note.append(directed)
        base.append(approved)

    def changed(left, right):
        return [f for f, (x, y) in enumerate(zip(left, right, strict=True), 1) if x != y]

    require(_digest(base) == proof["cut_pixels"], "original pixel digest drift")
    require(changed(note, base) == proof["edits"], "wrong directed changes")
    speed = changed(hashes, note)
    require(speed and set(speed) <= set(REPLACEMENTS), "missing or misplaced ramp")
    return {"vs_note": speed, "vs_cut": changed(hashes, base), "note_pixels": _digest(note)}


def _timeline(job, program, cut, size, probe, *, writing):
    options = ("--name", "Candidate", "--cut", ",".join(map(str, cut)))
    pictures = job / "Pictures"
    if writing:
        finish.blender(program, "edit.py", "build", job, *options)
        pictures.mkdir()
    require(not pictures.is_symlink(), "linked pictures")
    project = sha(job / "Candidate.blend")
    finish.blender(program, "edit.py", "verify", job, *options, "--probe", probe, "--all-frames")
    result = finish.conform(job, cut, probe, size, pictures, writing=writing)
    result.update(
        project=project,
        mix=finish.verify_mix(job, probe / "Editor.wav"),
        picture_files=finish.picture_digest(pictures),
    )
    return result


def _movies(job, size, pcm, *, check):
    action = delivery.verify if check else delivery.deliver
    archive = job / "Delivery"
    movies = action(job / "Pictures", job / "Audio/Mix.wav", archive, size=size)
    require(_read(archive / "delivery.json") == movies, "changed delivery receipt")
    require(movies["pcm_sha256"] == pcm, "delivery mix differs from Cut")
    for name in ("Iris.mp4", "Master.mov"):
        require(sha(archive / name) == movies["files"][name]["sha256"], "movie drift")
    return movies


def run(original, alternate, receipt, dest, program, *, check=False, follow=False):
    original, alternate, dest = _locations(original, alternate, dest, check)
    if check:
        require(
            sha(dest / "Candidate.blend") == _read(dest / "report.json")["project"],
            "candidate project drift",
        )
    source, size, tracks = _production(original, receipt)
    speed = _alternate(original, alternate)
    cut = tuple(source["starts"][1:])
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".candidate-") as temp:
        job = dest if check else Path(temp) / "Candidate"
        if not check:
            job.mkdir(mode=0o700)
        sound = source
        audition = None
        if follow:
            from .follow import audition as build_audition

            audition = Path(temp)
            sound = build_audition(original, alternate, speed["scene"], program, audition)
        media = _layers(original, alternate, job, tracks, writing=not check, audition=audition)
        # Release the full VSE preview before allocating space for the movies.
        with tempfile.TemporaryDirectory(dir=temp) as scratch:
            take = _timeline(job, program, cut, size, Path(scratch) / "Probe", writing=not check)
        require(take["mix"]["pcm_sha256"] == sound["mix_file"], "editor mix differs from source")
        comparison = _compare(original, source, size, take["lossless"])
        for key in ("lossless", "preview"):
            take[key] = _digest(take[key])
        movies = _movies(job, size, sound["pcm"], check=check)
        require(
            sha(job / "Candidate.blend") == take["project"]
            and finish.picture_digest(job / "Pictures") == take["picture_files"]
            and edit.media(job)[2] == media,
            "candidate changed",
        )
        require(
            _production(original, receipt) == (source, size, tracks)
            and _alternate(original, alternate) == speed,
            "sources changed",
        )
        result = {
            "original": source,
            "alternate": speed,
            "sources_preserved": True,
            "starts": source["starts"],
            "replaced": list(REPLACEMENTS),
            "media": media,
            "comparison": comparison,
            "delivery": movies,
            **take,
        }
        if follow:
            result["audition"] = sound
        report = job / "report.json"
        if check:
            require(_read(report) == result, "candidate report drift")
        else:
            ramp.write(report, result)
            delivery._publish(job, dest)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path, metavar="ORIGINAL")
    parser.add_argument("alternate", type=Path, metavar="ALTERNATE")
    parser.add_argument("receipt", metavar="RECEIPT", help="SHA-256 of ORIGINAL/Note/Recut.json")
    parser.add_argument("dest", type=Path, metavar="DEST")
    parser.add_argument("--blender", required=True, type=Path)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--follow", action="store_true", help="match grip sound to saved motion")
    args = parser.parse_args()
    result = run(
        args.original,
        args.alternate,
        args.receipt,
        args.dest,
        args.blender.resolve(strict=True),
        check=args.verify,
        follow=args.follow,
    )
    print(json.dumps(result["comparison"]))


if __name__ == "__main__":
    main()
