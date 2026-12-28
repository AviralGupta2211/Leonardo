"""Build a new editable cut from trusted local rolls and keep both originals."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from time import monotonic

import numpy as np

from experiments.contact_film import cut, foley, project, stock, weave
from experiments.contact_film.plate import digest, fresh, need, read, write
from experiments.iris import delivery

from . import direct, inlay, roll, sound_check

HERE = Path(__file__).resolve().parent
NOTE = "cut.json"
HD = [1920, 1080]


def code():
    owners = stock.sources(
        ("cut", "plate", "project", "foley", "stock", "weave", "evaluate", "observe", "sync"),
        ("delivery", "tile_color"),
    )
    for name in (
        "direct.py",
        "finish.py",
        "roll.py",
        "timeline.py",
        "editor.jsx",
        "sound_check.py",
        "inlay.py",
    ):
        owners["match_cut/" + name] = digest(HERE / name)
    return owners


def sound(version, live_cues):
    timing = direct.cues(version, live_cues)
    count = len(direct.edit(version))
    parts, mix = foley.render(count, timing)
    need(
        set(parts) == set(cut.STEMS) and mix.shape == (count * 2000, 2) and mix.dtype == np.int16,
        "stereo clock",
    )
    need(np.array_equal(sum(q.astype("i4") for q in parts.values()), mix), "exact stem sum")
    return {**{"Stems/" + name: signals for name, signals in parts.items()}, "Mix": mix}


def audio(root, version, live_cues, create):
    tracks = sound(version, live_cues)
    folder = root / "Audio"
    if create:
        (folder / "Stems").mkdir(parents=True, mode=0o700)
    for name, samples in tracks.items():
        file = folder / (name + ".wav")
        if create:
            project.print_wave(file, samples)
        need(
            cut.pcm(file, len(samples)).tobytes() == samples.astype("<i2").tobytes(),
            "changed audio",
        )
    return hashlib.sha256(tracks["Mix"].astype("<i2").tobytes()).hexdigest()


def copy(source, dest):
    pin = digest(source)
    shutil.copyfile(source, fresh(dest))
    need(digest(dest) == pin, "roll copy")


def camera_assets(version):
    return ("take.json", "Detail.blend") if version == "After" else ("owner.json", "Insert.blend")


def stage(root, live, live_pin, studio, owner, ledger, version, source=None):
    base = weave.audit(live, live_pin)
    rights = read(live / "license.json")
    project.rights_check(rights)
    need(rights["original"] == base["source"], "live original")
    need(base["camera"]["turn"] == 1, "wrong live direction")
    detail = roll.measure(studio, owner, version, ledger)
    for folder in ("Live", "Detail", "Camera", "Pictures"):
        (root / folder).mkdir(mode=0o700)
    treatment = None
    if source is not None:
        treatment = inlay.transfer(root, live, base, source)
        rights["modifications"] += " Recessed dial with photographic wear and retained front lip."
    else:
        for f in range(1, 143):
            name = f"{f:04}.png"
            src = live / "Live" / name
            need(digest(src) == base["files"]["Live/" + name], "changed live")
            copy(src, root / "Live" / name)
    for f in range(1, detail["count"] + 1):
        name = f"{f:04}.png"
        copy(studio / "Pictures" / name, root / "Detail" / name)
    for name in camera_assets(version):
        copy(studio / name, root / "Camera" / name)
    if version == "After":
        copy(HERE / "editor.jsx", root / "Contact.jsx")
    rights["modifications"] += " Shortened ending and reframed editorial comparison."
    write(root / "license.json", rights)
    for f, (folder, i) in enumerate(direct.edit(version), 1):
        copy(root / folder / f"{i:04}.png", root / "Pictures" / f"{f:04}.png")
    need(
        weave.audit(live, live_pin) == base
        and roll.measure(studio, owner, version, ledger) == detail,
        "changed originals",
    )
    return {
        "assembly": live_pin,
        "inlay": treatment,
        "live_cues": base["cues"],
        "live_camera": base["camera"],
        "detail": detail,
        "version": version,
    }


def check_roll(root, doc):
    version = doc["version"]
    edits = direct.edit(version)
    need(doc["cues"] == [list(v) for v in direct.cues(version, doc["live_cues"])], "cue map")
    need(doc["edit"] == [list(v) for v in edits], "edit map")
    need(doc["detail"]["count"] == (27 if version == "After" else 74), "wrong detail")
    for f, (folder, i) in enumerate(edits, 1):
        need(
            digest(root / folder / f"{i:04}.png") == digest(root / "Pictures" / f"{f:04}.png"),
            "wrong plate",
        )
    if doc["inlay"] is not None:
        rows = doc["inlay"]
        need(len(rows) == 142, "incomplete inlay")
        for f, row in enumerate(rows, 1):
            need(
                row["frame"] == f and row["image"] == digest(root / "Live" / f"{f:04}.png"),
                "wrong finish",
            )
    note, owner = camera_assets(version)
    original = root / "Camera" / note
    need(
        digest(original) == doc["detail"]["scene"]
        and read(original)["project"] == digest(root / "Camera" / owner),
        "wrong scene",
    )
    if version == "After":
        need(digest(root / "Contact.jsx") == digest(HERE / "editor.jsx"), "editor")
    project.rights_check(read(root / "license.json"))
    need(digest(root / "license.json") == digest(root / "Delivery/license.json"), "delivery rights")


def opened(root, pin):
    doc = stock.sealed(root, pin, NOTE, code())
    check_roll(root, doc)
    return doc


def invoke(app, script, args, label):
    need(app.is_file() and app.is_absolute(), "trusted absolute Blender executable")
    result = subprocess.run(
        [
            str(app),
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "-P",
            str(script),
            "--",
            *map(str, args),
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=720,
        check=False,
    )
    log = result.stdout.decode("utf-8", "replace")
    records = [row[len(label) :] for row in log.splitlines() if row.startswith(label)]
    if result.returncode or len(records) != 1:
        raise ValueError(f"native failure {result.returncode} {log[-1600:]}")
    return records[0]


def editor_signature(receipt):
    """Compare the editorial result independently of allowed mixer variation."""
    mix = dict(receipt["native_mix"])
    tail = mix.pop("extra_samples_per_channel", None)
    error = mix.pop("max_error_lsb", None)
    need(
        type(tail) is int
        and 0 <= tail <= cut.BLOCK
        and type(error) in (int, float)
        and 0 <= error <= 0.5
        and mix.get("pcm16_matches") is True
        and mix.get("format") == "F32"
        and mix.get("pcm_scale") == 32767,
        "native audio readback",
    )
    return {**receipt, "native_mix": mix}


def native(root, doc, app, expected=None):
    version = doc["version"]
    studio = HERE / "shoot.py" if version == "After" else stock.HERE / "bench.py"
    pin = doc["detail"]["scene"]
    need(
        invoke(app, studio, [root / "Camera", "--owner", pin, "--verify"], "VERIFIED ") == pin,
        "camera",
    )
    args = [root, version]
    if expected is not None:
        args.extend(["--verify", expected])
    receipt = json.loads(invoke(app, HERE / "timeline.py", args, "CUT "))
    editor_signature(receipt)
    n = len(direct.edit(version))
    frames = [1, 31, 32, 58, 59, 129] if version == "After" else [1, 27, 28, 67, 68, 169]
    stem_names = sorted(cut.STEMS)
    need(
        receipt["sha256"] == digest(root / "Cut.blend")
        and (expected is None or expected == receipt["sha256"]),
        "project",
    )
    need(
        receipt["version"] == version
        and receipt["frames"] == receipt["mapped_frames"] == n
        and receipt["size"] == HD
        and receipt["fps"] == 24
        and receipt["reopened"] is True
        and receipt["rgb16_exact_frames"] == frames
        and sorted(receipt["stems"]) == stem_names
        and receipt["sample_rate"] == 48000
        and receipt["samples_per_channel"] == n * 2000
        and receipt["stem_sum_exact"] is True
        and receipt["native_mix"]["pcm16_matches"] is True
        and sorted(receipt["controls"]["solo_pcm16_exact"]) == stem_names
        and receipt["controls"]["picture_mutes"] == ["Live", "Detail", "Return"],
        "native readback",
    )
    return receipt


def encode(root, doc, create):
    export = root / "Delivery"
    action = delivery.deliver if create else delivery.verify
    record = action(
        root / "Pictures",
        root / "Audio/Mix.wav",
        export,
        count=len(doc["edit"]),
        review="Review.mp4",
        aac="independent",
    )
    need(
        record["pcm_sha256"] == doc["pcm"]
        and json.loads((export / "delivery.json").read_bytes()) == record,
        "audio or delivery report changed",
    )
    if create:
        copy(root / "license.json", export / "license.json")
    return record


def contact(root, doc):
    measured = sound_check.check(root, doc["version"])
    need(
        measured["pass"] is True
        and measured["frames"] == len(doc["edit"])
        and measured["samples_per_channel"] == len(doc["edit"]) * 2000,
        "contact clock",
    )
    for name in ("Review.mp4", "Master.mov"):
        track = measured["files"][name]
        need(
            track["sound"]["pass"] is True
            and [list(p) for p in track["picture"]["cues"]] == doc["cues"],
            "contact evidence",
        )
    # Normalize tuples before comparing the retained and repeated measurements.
    return json.loads(json.dumps(measured, allow_nan=False))


def build(live, live_pin, studio, owner, ledger, version, destination, app, *, source=None):
    stock.target(destination, live, studio)
    recipe = code()
    start = monotonic()
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".match-") as temp:
        root = Path(temp) / "Editorial"
        root.mkdir(mode=0o700)
        doc = stage(root, live, live_pin, studio, owner, ledger, version, source)
        doc["code"] = recipe
        doc["cues"] = [list(v) for v in direct.cues(version, doc["live_cues"])]
        doc["edit"] = [list(v) for v in direct.edit(version)]
        doc["pcm"] = audio(root, version, doc["live_cues"], True)
        doc["native"] = native(root, doc, app)
        doc["export"] = encode(root, doc, True)
        doc["contact"] = contact(root, doc)
        doc["files"] = stock.tree(root)
        doc["seconds_before_readback"] = monotonic() - start
        write(root / NOTE, doc)
        pin = digest(root / NOTE)
        opened(root, pin)
        delivery._publish(root, destination)
    return pin


def replay(root, pin, app):
    doc = opened(root, pin)
    need(doc["pcm"] == audio(root, doc["version"], doc["live_cues"], False), "music-free mix")
    native_result = native(root, doc, app, doc["native"]["sha256"])
    need(
        editor_signature(native_result) == editor_signature(doc["native"]),
        "different editor return",
    )
    need(encode(root, doc, False) == doc["export"], "different movie")
    need(contact(root, doc) == doc["contact"], "changed contact evidence")
    need(opened(root, pin) == doc, "changed during proof")
    return pin


def restore(root, pin, destination):
    stock.target(destination, root)
    doc = opened(root, pin)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".recovery-") as temp:
        pending = Path(temp) / "Undo"
        stock.duplicate(root, pending, stock.tree(root))
        need(opened(pending, pin) == doc and opened(root, pin) == doc, "rollback")
        delivery._publish(pending, destination)
    return pin


def main():
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="action", required=True)
    for name in ("make", "verify", "restore"):
        unit = subs.add_parser(name)
        unit.add_argument("root", type=Path)
        unit.add_argument("pin")
        if name == "make":
            unit.add_argument("studio", type=Path)
            unit.add_argument(
                "--inlay",
                type=Path,
                help="apply the recessed face with the verified original read-only footage",
            )
            unit.add_argument("owner")
            unit.add_argument("receipts")
            unit.add_argument("version", choices=["Before", "After"])
        if name != "verify":
            unit.add_argument("destination", type=Path)
        if name != "restore":
            unit.add_argument("--blender", type=Path, required=True)
    a = p.parse_args()
    base = a.root.absolute()
    if a.action == "make":
        pin = build(
            base,
            a.pin,
            a.studio.absolute(),
            a.owner,
            a.receipts,
            a.version,
            a.destination.absolute(),
            a.blender,
            source=a.inlay.absolute() if a.inlay is not None else None,
        )
    elif a.action == "verify":
        pin = replay(base, a.pin, a.blender)
    else:
        pin = restore(base, a.pin, a.destination.absolute())
    print("RELEASE", pin, flush=True)


if __name__ == "__main__":
    main()
