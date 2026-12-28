"""Compare the complete third shot after a successful physical lighting pilot."""

import hashlib
import json
import os
import shutil
import tempfile
import wave
from pathlib import Path

from . import delivery, flag, flag_check, pupil, ramp_take, visible
from .finish import require, sha

SHOT = range(133, 205)
SAMPLES = 144000


def mix_trim(source, dest):
    signature = sha(source)
    with wave.open(str(source), "rb") as track:
        require(track.getparams()[:4] == (2, 2, 48000, 720000), "wrong sound clock")
        track.setpos((SHOT.start - 1) * 2000)
        pcm = track.readframes(SAMPLES)
        require(len(pcm) == SAMPLES * 4, "missing samples")
    with dest.open("xb") as stream, wave.open(stream, "wb") as cut:
        cut.setparams((2, 2, 48000, 0, "NONE", ""))
        cut.writeframes(pcm)
    require(sha(source) == signature, "changed source")
    return hashlib.sha256(pcm).hexdigest()


def sources(root, identity, trial, alternate):
    table = {}
    devices = set()
    for name, folder, ref, frames in (
        ("Original", root, identity, SHOT),
        ("Offset", trial, alternate, flag.AFFECTED),
    ):
        table[name] = {}
        for f in frames:
            path, receipt = flag_check.exposure(folder, ref, f)
            devices.add(receipt["hardware"])
            table[name][f] = (path, receipt["sha256"], receipt["seconds"])
    require(len(devices) == 1, "mixed render devices")
    return table


def sequence(target, ref, patches):
    """Assemble one local frame 1..72 export and measure in global frame numbers."""
    indexed = {}
    files = target / "Pictures"
    files.mkdir(parents=True)
    for i, frame in enumerate(SHOT, 1):
        source, digest, _ = patches.get(frame, ref[frame])
        path = files / f"{i:04}.png"
        shutil.copyfile(source, path)
        require(sha(path) == digest, "copy drift")
        indexed[frame] = path
    return indexed


def read_aperture(path):
    report = pupil.run(path)
    return {k: v for k, v in report.items() if k != "observations"}


def compare(job, data, pcm):
    report = {}
    for name in ("Original", "Offset"):
        folder = job / name
        sequence_index = sequence(folder, data["Original"], data[name])
        movies = delivery.deliver(
            folder / "Pictures", job / "Mix.wav", folder / "Delivery", count=72
        )
        record = ramp_take._check_delivery(folder / "Delivery", movies, pcm, (1920, 1080))
        with tempfile.TemporaryDirectory(dir=job.parent) as tmp:
            pictures = Path(tmp) / "Global"
            pictures.mkdir()
            for f in pupil.FRAMES:
                shutil.copyfile(sequence_index[f], pictures / f"{f:04}.png")
            record["plates"] = read_aperture(pictures)
            for movie in ("Iris.mp4", "Master.mov"):
                decoded = Path(tmp) / movie
                visible.extract(folder / "Delivery" / movie, decoded, 7, 63, offset=132)
                record[movie] = read_aperture(decoded)
        report[name] = record
    return report


def run(root, identity, trial, alternate, out):
    require(
        all(path.resolve() == path for path in (root, trial, out.parent))
        and not os.path.lexists(out)
        and not any(out.is_relative_to(p) for p in (root, trial)),
        "use a fresh external destination",
    )
    pilot = flag_check.check(root, identity, trial, alternate)
    require(pilot["met_target"], "rejected pilot")
    data = sources(root, identity, trial, alternate)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        job = Path(tmp) / "Reveal"
        job.mkdir(mode=0o700)
        clip = root / "Audio/Mix.wav"
        sig = sha(clip)
        pcm = mix_trim(clip, job / "Mix.wav")
        record = compare(job, data, pcm)
        require(data == sources(root, identity, trial, alternate), "source plates changed")
        require(sha(clip) == sig, "source sound changed")
        flag_check.owners(root, identity, trial, alternate)
        result = {
            "pilot": pilot,
            "offset_pictures": {str(f): r[1] for f, r in data["Offset"].items()},
            "control_pictures": {str(f): r[1] for f, r in data["Original"].items()},
            "exposures": len(data["Offset"]),
            "seconds": sum(row[2] for row in data["Offset"].values()),
            "mix": sha(job / "Mix.wav"),
            "versions": record,
            "aperture_ok": all(
                r[k]["ok"] for r in record.values() for k in ("plates", "Iris.mp4", "Master.mov")
            ),
        }
        (job / "proof.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
        delivery._publish(job, out)
        return result


if __name__ == "__main__":
    print("Full pupil checks passed", run(**vars(flag_check.arguments()))["aperture_ok"])
