"""Inspect one finished IRIS edit and emit a short shot-by-shot viewing list.

Read a production or release record from a trusted, stationary copy of the film.
Run the separate Blender verify step first. This review does not reopen projects.
"""

import argparse
import hashlib
import json
import os
import tempfile
import wave
from pathlib import Path

from . import cue_check, delivery, edit, focus_check, pupil, stability, temporal, visible
from .finish import require, sha

VERSIONS = ("Cut", "Revision", "Directed", "Candidate", "Follow", "Polish")


def describe(root, version, pin):
    """Use each edit's own settings. A matching movie name does not identify an edit."""
    require(version in VERSIONS and root.is_dir() and root.resolve() == root, "wrong root or cut")
    base = root
    pictures = root / "Pictures"
    proof = root / "report.json"
    if version in VERSIONS[:2]:
        base = root / "Screen" / version
        proof = base.parent / "production.json"
        pictures = base / "Pictures"
    if version == "Directed":
        base = root / "Direction"
        proof = base / "report.json"
        pictures = root / "Note/Pictures"
    archive = base / "Delivery"
    audio = root / "Audio"
    for path in (archive, proof.parent, pictures, audio):
        require(path.is_dir() and path == path.resolve(), "missing or linked edit folder")
    require(sha(proof) == pin, "wrong version record")
    record = json.loads(proof.read_bytes())
    if version in VERSIONS[:2]:
        i = VERSIONS.index(version)
        take = record["takes"][i]
        require(take["name"] == version and take["cut"] == (61, 65)[i], "wrong edit")
        starts = edit.boundaries(take["cut"])[:-1]
        movies = record["deliveries"][version]
        pixels = record["comparison"]["lossless"]["sha256"][i]
    else:
        starts = tuple(record["starts"])
        require(starts == edit.boundaries(starts[1:])[:-1], "invalid start")
        movies = record["delivery"]
        if version == "Directed":
            pixels = record["comparison"]["lossless"]["directed"]
        else:
            require(("audition" in record) == (version == "Follow"), "incorrect sound option")
            require(("balance" in record) == (version == "Polish"), "incorrect finish")
            pixels = record["lossless"]
    release = archive / "delivery.json"
    digest = sha(release)
    require(json.loads(release.read_bytes()) == movies, "wrong delivery")
    for name in ("Master.mov", "Iris.mp4"):
        require(sha(archive / name) == movies["files"][name]["sha256"], "movie drift")
    sound = audio / "Mix.wav"
    edit.regular(sound)
    with wave.open(str(sound), "rb") as track:
        require(track.getparams()[:4] == (2, 2, 48000, 720000), "wrong sound clock")
        pcm = track.readframes(720000)
    require(
        len(pcm) == 2880000 and hashlib.sha256(pcm).hexdigest() == movies["pcm_sha256"],
        "wrong mix",
    )
    return archive, audio, pictures, digest, pixels, starts


def shortlist(data, starts):
    """Flag uncertain motion coverage and priority frames without inferring aesthetic quality."""
    rows = []
    for detail, motion, first, end in zip(
        data["temporal"]["shots"],
        data["stable"]["shots"],
        starts,
        (*starts[1:], 361),
        strict=True,
    ):
        require(
            (detail["first"], detail["last"], motion["frames_tested"])
            == (first, end - 1, end - first - 2),
            "incomplete shot review",
        )
        row = {
            "first": first,
            "last": end - 1,
            "coverage": motion["coverage"],
            "repeated": detail["exact_repeats"],
            "inspect": {},
        }
        for key in ("residual", "local", "exposure_pop", "freeze"):
            if detail[key]:
                row["inspect"][key] = detail[key][0]["frame"]
        if motion["unknown_peaks"]:
            row["inspect"]["uncertain_motion"] = motion["unknown_peaks"][0]["frame"]
        rows.append(row)
    return rows


def run(root, version, pin, out):
    root, out = root.absolute(), out.absolute()
    require(
        not os.path.lexists(out)
        and out.parent.resolve() == out.parent
        and not out.is_relative_to(root),
        "choose a new folder outside the film",
    )
    description = describe(root, version, pin)
    archive, audio, pictures, digest, pixels, starts = description
    tasks = {
        "cue": (cue_check.check, audio, archive),
        "vis": (visible.run, archive, digest),
        "temporal": (temporal.scan, pictures, starts[1:]),
        "stable": (stability.run, archive / "Iris.mp4", starts),
        "pupil": (pupil.run, pictures),
        "index": (focus_check.run, pictures),
    }
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        job = Path(tmp) / "Inspection"
        job.mkdir(mode=0o700)
        data, receipts = {}, {}
        for name, (operation, *args) in tasks.items():
            print("Inspecting", version, name, flush=True)
            data[name] = operation(*args)
            path = job / (name + ".json")
            path.write_text(json.dumps(data[name], allow_nan=False) + "\n")
            receipts[name] = sha(path)
        require(data["temporal"]["lossless"] == pixels, "wrong picture sequence")
        require(describe(root, version, pin) == description, "release changed")
        rows = shortlist(data, starts)
        passing = all(data[k]["ok"] for k in ("cue", "vis", "pupil", "index"))
        summary = {
            "version": version,
            "record": pin,
            "release": digest,
            "reports": receipts,
            "action_and_sound": passing,
            "shots": rows,
            "next": "Review in motion. Low coverage and repeated pixels need inspection.",
        }
        (job / "review.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
        delivery._publish(job, out)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("version", choices=VERSIONS)
    parser.add_argument("pin")
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    if not run(**vars(args))["action_and_sound"]:
        raise SystemExit("Action or sound check failed. Inspect the saved reports.")
