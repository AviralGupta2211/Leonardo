"""Try the approved sound trim and a new reflection pass on a separate editable timeline.

Input one is a verified Candidate take. Input two is the independent lighting
comparison. Keep both pins separate from the folders. Neither source is modified.
"""

import argparse
import hashlib
import shutil
import tempfile
from pathlib import Path

from . import balance, candidate, delivery, edit, finish, flag, flag_take, ramp
from .finish import require, sha


def inputs(base, identity, lighting, reference):
    report, proof = base / "report.json", lighting / "proof.json"
    require(sha(report) == identity and sha(proof) == reference, "wrong source pin")
    source, comparison = map(candidate._read, (report, proof))
    require(
        "audition" not in source
        and "balance" not in source
        and source["sources_preserved"]
        and source["alternate"]["owner"] == comparison["pilot"]["owner"]
        and comparison["pilot"]["met_target"]
        and comparison["aperture_ok"],
        "expected a compatible candidate and a successful light trial",
    )
    require(
        comparison["exposures"] == len(flag.AFFECTED)
        and set(comparison["offset_pictures"]) == set(map(str, flag.AFFECTED))
        and set(comparison["control_pictures"]) == set(map(str, flag_take.SHOT)),
        "incomplete shot",
    )
    require(
        edit.media(base)[2] == source["media"]
        and sha(base / "Candidate.blend") == source["project"]
        and finish.picture_digest(base / "Pictures") == source["picture_files"],
        "prior cut changed",
    )
    return source, comparison


def layers(base, lighting, trial, audio, dest, writing):
    def element(src, name, pin=None):
        dst = dest / name
        require(src == src.resolve(), "linked input")
        before = sha(src)
        require(pin is None or pin == before, "replacement drift")
        if writing:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
        require(before == sha(dst) == sha(src), "copy mismatch")

    if not writing:
        edit.media(dest)
    for f in (*balance.foley._STEMS, "Mix.wav", "sound.json"):
        element(audio / f, "Audio/" + f)
    for folder, _, first, stop, _, _ in edit.layout(61):
        for frame in range(first, stop):
            name = f"{folder}/{frame:04}.png"
            if folder == "Plates/03" and frame in flag.AFFECTED:
                require(
                    sha(base / name) == trial["control_pictures"][str(frame)],
                    "different aperture source",
                )
                file = lighting / "Offset/Pictures" / f"{frame - 132:04}.png"
                element(file, name, trial["offset_pictures"][str(frame)])
            else:
                element(base / name, name)
    return edit.media(dest)[2]


def difference(base, expected, hashes):
    before = []
    for f in finish.FRAMES:
        image = finish.decoded(base / "Pictures" / f"{f:04}.png", candidate.SIZE, "uint16", 3)
        before.append(hashlib.sha256(memoryview(image)).hexdigest())
    require(candidate._digest(before) == expected, "stale control")
    pairs = zip(before, hashes, strict=True)
    changed = [f for f, (old, new) in enumerate(pairs, 1) if old != new]
    require(
        set(flag.CHECKS) <= set(changed) <= set(flag.AFFECTED),
        "unexpected effect outside light pass or no effect in pilot",
    )
    return changed


def run(base, identity, lighting, reference, dest, blender, *, verify=False):
    base, lighting, dest = candidate._locations(base, lighting, dest, verify)
    source, trial = inputs(base, identity, lighting, reference)
    cut = tuple(source["starts"][1:])
    require(source["starts"] == [1, 61, 130, 208, 277], "wrong edit")
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        temp = Path(tmp)
        job = dest if verify else temp / "Polish"
        if not verify:
            job.mkdir(mode=0o700)
        sound = balance.mix(base / "Audio", source["mix"]["pcm_sha256"], temp / "Audio")
        media = layers(base, lighting, trial, temp / "Audio", job, not verify)
        with tempfile.TemporaryDirectory(dir=temp) as scratch:
            version = candidate._timeline(
                job, blender, cut, candidate.SIZE, Path(scratch) / "Probe", writing=not verify
            )
        require(sound["file"] == version["mix"]["pcm_sha256"], "wrong sound")
        changed = difference(base, source["lossless"], version["lossless"])
        for name in ("lossless", "preview"):
            version[name] = candidate._digest(version[name])
        movies = candidate._movies(job, candidate.SIZE, sound["pcm"], check=verify)
        require(
            inputs(base, identity, lighting, reference) == (source, trial)
            and layers(base, lighting, trial, temp / "Audio", job, False) == media
            and sha(job / "Candidate.blend") == version["project"]
            and finish.picture_digest(job / "Pictures") == version["picture_files"],
            "drift during finish",
        )
        report = {
            "source": identity,
            "lighting": reference,
            "starts": source["starts"],
            "balance": sound,
            "changed": changed,
            "media": media,
            "delivery": movies,
            **version,
        }
        path = job / "report.json"
        if verify:
            require(candidate._read(path) == report, "changed finish")
        else:
            ramp.write(path, report)
            delivery._publish(job, dest)
    return sha(dest / "report.json")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("base", "identity", "lighting", "reference", "dest"):
        p.add_argument(field, type=str if field in ("identity", "reference") else Path)
    p.add_argument("--blender", required=True, type=Path)
    p.add_argument("--verify", action="store_true")
    print(run(**vars(p.parse_args())))
