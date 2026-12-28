"""Test the edit tools on a small copy of the film: edits, undo, faults and repair.

Every edit is made twice, once with all that earlier edits left behind and once apart, with
pictures rendered for it alone. Both must agree in every pixel, every sound sample and
every byte of the film. Then a finished take is broken in several ways. The judge must
refuse each one and accept the clean take again.

python -m experiments.gear_reveal.proof OUT [--size 320x180] [--samples 4]
"""

import argparse
import json
import shutil
import subprocess
from pathlib import Path

from experiments.gear_reveal import faults
from experiments.gear_reveal.judge import judge
from experiments.gear_reveal.stage import load
from experiments.gear_reveal.store import Mismatch, Store, sha256
from experiments.gear_reveal.take import make

HERE = Path(__file__).resolve().parent
LATER = {
    "arm.contact_frame": 80,
    # The arm passes the lens as before and brakes longer. The focus follows the contact.
    "scope": {"Arm *": [56, 86], "Camera": [67, 94], "sound": [55, 108]},
}
# Shot file, changes and the store of the run apart. It never holds a picture from the first
# run. An edit of the sound and an undo change no picture, so they use the store of their take.
EDITS = {
    "approved": ("shot.json", {}, "approved"),
    "revision": ("revision.json", {}, "revision"),
    "moved contact": ("revision.json", LATER, "contact"),
    "new light": (
        "revision.json",
        {"light.boxes.2.power": 34, "scope": {"Lamp": [1, 108]}},
        "light",
    ),
    "sound only": (
        "revision.json",
        {"sound.click": 0.7, "scope": {"sound": [78, 108]}},
        "revision",
    ),
    "undo": ("shot.json", {}, "approved"),
}
# A lamp so strong that the metal burns out. Every other part of this take is in order.
BURNT = {"light.boxes.2.power": 70, "scope": {"Lamp": [1, 108]}}


def pixels(take):
    """A checksum of the pixels of each planned frame, or None when one is missing or left over.

    The files also hold the time of the render, so their own checksums differ.
    """
    shot = json.loads((take / "shot.json").read_text())
    command = ["ffmpeg", "-v", "error", "-framerate", str(shot["fps"]), "-start_number", "1"]
    command += ["-i", str(take / "frames" / "%04d.png"), "-f", "framehash", "-"]
    done = subprocess.run(command, check=False, capture_output=True, text=True)
    rows = [line for line in done.stdout.splitlines() if not line.startswith("#")]
    whole = len(rows) == shot["frames"] == len(list((take / "frames").glob("*.png")))
    return rows if whole and not done.returncode else None


def same(one, two):
    """Do two finished takes agree in every pixel, sound sample and film byte?

    The files are read again. What a take notes about itself does not count.
    """
    pictures = pixels(one)
    files = {"sound": "sound/mix.wav", "film": "film.mp4"}
    agree = {name: sha256(one / path) == sha256(two / path) for name, path in files.items()}
    return {"pictures": pictures is not None and pictures == pixels(two), **agree}


def repaired(row):
    """Was a spoiled store noticed, and did its repair give back the pictures, sound and film?"""
    again = row["repair"]
    return bool(row["refused_by"]) and again["pictures"] and again["sound"] and again["film"]


def edits(out, small, threads, names=EDITS):
    rows = {}
    for name in names:
        shot, changes, apart = EDITS[name]
        changes = small | changes
        folder = out / name.replace(" ", "-")
        fast = make(HERE / shot, folder, out / "store", changes, threads=threads)
        alone = out / ("alone-" + folder.name)
        full = make(HERE / shot, alone, out / "stores" / apart, changes, threads=threads)
        rows[name] = {
            "rendered": len(fast["rendered"]),
            "reused": fast["reused"],
            "picture_track_reused": fast["picture_track_reused"],
            "seconds": round(sum(fast["seconds"].values()), 1),
            "rendered_apart": len(full["rendered"]),
            "seconds_apart": round(sum(full["seconds"].values()), 1),
            "same_as_apart": same(folder, alone),
        }
        if "scope" in changes:
            # Does the edit touch only what its own plan names, seen from the first revision?
            verdict = judge(folder, out / "revision", exact=0, quick=False)
            rows[name] |= {"judge_passed": verdict["passed"], "failed_tests": _failed(verdict)}
    if "undo" in rows and "approved" in rows:
        rows["undo"]["same_as_approved"] = same(out / "undo", out / "approved")
    return rows


def refusals(out, small, threads, exact):
    """Plant every fault in the finished revision and note which tests refuse it."""
    good, before, work = out / "revision", out / "approved", out / "judge"
    clean = judge(good, before, exact, keep=work)
    rows = {"clean": {"passed": clean["passed"], "failed_tests": _failed(clean)}}
    for kind in faults.KINDS:
        broken = out / ("fault-" + kind)
        if broken.exists():
            shutil.rmtree(broken)
        faults.plant(kind, good, broken, before)
        verdict = judge(broken, before, exact, keep=work)
        rows[kind] = {"passed": verdict["passed"], "failed_tests": _failed(verdict)}
    broken = out / "fault-burnt"
    make(HERE / "revision.json", broken, out / "store", small | BURNT, threads=threads)
    verdict = judge(broken, good, exact=0, quick=False)
    rows["burnt"] = {"passed": verdict["passed"], "failed_tests": _failed(verdict)}
    return rows, clean


def _failed(verdict):
    return [name for name, ok in verdict["tests"].items() if not ok]


def spoil(store, kind, revised, approved):
    """Put a wrong picture or film track in the store. Returns the name it is filed under."""
    if kind.endswith("track"):
        right = revised["picture_track"]
        shutil.copyfile(store.film(approved["picture_track"])[0], store.film(right)[0])
        if kind == "forged track":
            store.keep_track(right)
        return right
    name = {f["frame"]: f["key"] for f in revised["frames"]}
    wrong, right = name[63], name[62]
    shutil.copyfile(store.picture(wrong), store.picture(right))
    if kind == "picture of another frame":
        shutil.copyfile(store.note(wrong), store.note(right))
    if kind == "forged picture":
        record = json.loads(store.note(wrong).read_text())
        store.note(right).write_text(json.dumps(record | {"key": right, "frame": 62}))
    return right


SPOILED = ("changed picture", "picture of another frame", "changed track")
SPOILED += ("forged picture", "forged track")


def spoiled_store(out, small, threads, exact):
    """Wrong entries. The store sees three. The forged ones look right and need the judge."""
    revised, approved = (
        json.loads((out / name / "take.json").read_text()) for name in ("revision", "approved")
    )
    rows = {}
    for kind in SPOILED:
        folder, take = (out / (p + kind.replace(" ", "-")) for p in ("store-", "take-"))
        for old in (folder, take):
            if old.exists():
                shutil.rmtree(old)
        shutil.copytree(out / "store", folder)
        name = spoil(Store(folder), kind, revised, approved)
        try:
            make(HERE / "revision.json", take, folder, small, threads=threads)
            verdict = judge(take, out / "approved", exact, keep=out / "judge")
            rows[kind] = {"refused_by": "judge" if not verdict["passed"] else None}
            rows[kind]["failed_tests"] = _failed(verdict)
        except Mismatch as error:
            rows[kind] = {"refused_by": "store", "message": str(error)}
        Store(folder).drop(name)
        shutil.rmtree(take)
        mended = make(HERE / "revision.json", take, folder, small, threads=threads)
        again = same(take, out / "revision")
        rows[kind]["repair"] = {"rendered": mended["rendered"], **again}
        shutil.rmtree(folder)
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--size", default="320x180")
    p.add_argument("--samples", type=int, default=4)
    p.add_argument("--threads", type=int, default=0)
    p.add_argument("--exact", type=int, default=7)
    a = p.parse_args()
    steps = load(HERE / "shot.json")["render"]["samples"]
    few = [[frame, count * a.samples // steps[0][1]] for frame, count in steps]
    small = {"size": [int(v) for v in a.size.split("x")], "render.samples": few}
    a.out.mkdir(parents=True, exist_ok=True)
    report = {"size": small["size"], "samples": few}
    report["edits"] = edits(a.out, small, a.threads)
    report["faults"], clean = refusals(a.out, small, a.threads, a.exact)
    report["store"] = spoiled_store(a.out, small, a.threads, a.exact)
    report["clean_take"] = clean
    passed = all(all(r["same_as_apart"].values()) for r in report["edits"].values())
    passed &= all(r.get("judge_passed", True) for r in report["edits"].values())
    passed &= all(report["edits"]["undo"]["same_as_approved"].values())
    passed &= clean["passed"] and not any(
        r["passed"] for k, r in report["faults"].items() if k != "clean"
    )
    passed &= all(map(repaired, report["store"].values()))
    report["passed"] = bool(passed)
    (a.out / "proof.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps({k: report[k] for k in ("passed", "edits", "faults", "store")}, indent=1))
    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
