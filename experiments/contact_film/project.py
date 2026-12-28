"""Assemble an editable live-action and CGI project. Work only with trusted local media.

The continuous and directed versions have independent clocks. Preserve source
and exposure records outside the new project. This stage makes a fresh film
directory. It never writes into a camera original or an existing revision.
"""

import argparse
import hashlib
import shutil
import tempfile
import wave
from pathlib import Path

import numpy as np

from experiments.iris.delivery import _publish

from . import delay, fitting, foley, plate, stock, weave
from .plate import digest, fresh, need, read, write

DOC = "production.json"


def version(late):
    return stock.sources(
        ("project", "plate", "fitting", "stock", "weave", "foley", "movement", "delay")
        + (("click",) if late else ()),
        ("delivery",),
    )


def rights_check(rights):
    need(
        rights.get("original") == plate.SOURCE
        and rights.get("license") == plate.LICENSE
        and rights.get("title") == plate.TITLE
        and rights.get("author") == "LGR"
        and rights.get("source") == plate.URL
        and all(
            type(rights.get(k)) is str and rights[k].strip()
            for k in ("modifications", "notice", "purpose", "obtained")
        ),
        "incomplete license",
    )


def check_plan(root, plan):
    rights_check(read(root / "license.json"))
    macro = plan["macro"]
    variant = plan["alternate"]
    studio = plan["studio"]
    need(
        (studio is not None) == (macro is not None) and (variant is None or studio is not None),
        "missing studio parent",
    )
    if studio is not None:
        need(
            studio["count"] == 74
            and studio["width"] == 1920
            and studio["scene"]
            and studio["receipts"],
            "missing capture",
        )
    if variant is not None:
        need(
            variant["count"] == len(delay.EDIT)
            and variant["seal"] != studio["scene"]
            and variant["receipts"],
            "missing variant",
        )
    need(
        plan["replacement_frames"] == (list(delay.EDIT) if variant is not None else []),
        "replacement interval",
    )
    cues = plan["live_cues"]
    need(len(cues) == 6, "event count")
    prior = 0
    for i, (frame, kind) in enumerate(cues):
        need(
            type(frame) is int and prior < frame <= 142 and kind == ("press", "release")[i % 2],
            "event order",
        )
        prior = frame
    shots, audio, first = timing(cues, macro is not None, variant is not None)
    need(
        macro == first
        and plan["timeline"] == [list(v) for v in shots]
        and plan["cues"] == [list(v) for v in audio],
        "wrong edit",
    )
    return plan


def opened(root, seal):
    path = root / DOC
    need(digest(path) == seal, "wrong film")
    plan = read(path)
    late = plan["alternate"] is not None
    checked = stock.sealed(root, seal, DOC, version(late))
    need(plan == checked and plan["source"] == plate.SOURCE, "source")
    return check_plan(root, plan)


def timing(cues, directed, late):
    if not directed:
        need(not late, "a delayed shot needs an insert")
        return [("Live", i) for i in range(1, 143)], cues, None
    shots, moments, macro = fitting.schedule(cues)
    if late:
        moments = delay.adjusted(moments, macro)
    return shots, moments, macro


def sounds(cues, directed, late):
    shots, moments, macro = timing(cues, directed, False)
    stems, mix = foley.render(len(shots), moments, macro=macro)
    if late:
        from . import click

        stems, mix = click.delay(stems, macro)
    need(mix.shape == (len(shots) * 2000, 2) and mix.dtype == np.int16, "audio clock")
    need(np.array_equal(sum(a.astype("i4") for a in stems.values()), mix), "inexact stem print")
    return stems, mix


def print_wave(path, samples):
    with fresh(path).open("xb") as f, wave.open(f, "wb") as wav:
        wav.setparams((2, 2, 48000, len(samples), "NONE", "not compressed"))
        wav.writeframes(samples.astype("<i2").tobytes())


def effects(root, cues, directed, late):
    stems, mix = sounds(cues, directed, late)
    out = root / "Audio"
    (out / "Stems").mkdir(mode=0o700, parents=True)
    for name, entry in stems.items():
        print_wave(out / "Stems" / (name + ".wav"), entry)
    print_wave(out / "Mix.wav", mix)
    return hashlib.sha256(mix.astype("<i2").tobytes()).hexdigest()


def cameras(production, insert, alternate):
    if insert is None:
        need(alternate is None, "missing parent")
        return None, None
    root, pin, ledger = insert
    base = stock.camera(root, pin, expected=ledger)
    for field in ("turn", "hardware"):
        need(base[field] == production["camera"][field], "different direction or hardware")
    if alternate is None:
        return base, None
    variant, key, delta = alternate
    delay.receipt(variant, key, pin, read(root / "owner.json")["project"])
    log = delay.inventory(variant, key, base)
    need(log["receipts"] == delta, "wrong change receipt")
    return base, {"seal": key, **log}


def take(root, name, f, source, expected):
    image = weave.tile(source, f)
    dest = weave.tile(root / name, f)
    need(digest(image) == expected, "wrong exposure")
    shutil.copyfile(image, fresh(dest))
    need(digest(dest) == expected, "copy mismatch")


def prepare(assembly, seal, destination, *, insert=None, alternate=None):
    directed = insert is not None
    late = alternate is not None
    code = version(late)
    originals = [p[0] for p in (insert, alternate) if p is not None]
    stock.target(destination, assembly, *originals)
    state = weave.audit(assembly, seal)
    rights = read(assembly / "license.json")
    need(rights["original"] == state["source"] == plate.SOURCE, "wrong source")
    rights_check(rights)
    live = state["cues"]
    shots, cues, macro = timing(live, directed, late)
    primary, secondary = cameras(state, insert, alternate)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".press-") as work:
        root = Path(work) / "Show"
        root.mkdir(mode=0o700)
        write(root / "license.json", rights)
        (root / "Live").mkdir(mode=0o700)
        for f in range(1, fitting.LENGTH + 1):
            take(root, "Live", f, assembly / "Live", state["files"][f"Live/{f:04d}.png"])
        changed = []
        if directed:
            (root / "Insert").mkdir(mode=0o700)
            for i in range(1, fitting.INSERT + 1):
                use = alternate if late and i in delay.EDIT else insert
                if use is alternate:
                    changed.append(i)
                images = use[0] / "Pictures"
                row = read(weave.tile(images, i).with_suffix(".json"))
                need(row["frame"] == i and row["input"] == use[1], "bad attribution")
                take(root, "Insert", i, images, row["image"])
        sha = effects(root, live, directed, late)
        need(
            weave.audit(assembly, seal) == state
            and cameras(state, insert, alternate) == (primary, secondary),
            "inputs changed",
        )
        need(code == version(late), "post changed")
        write(
            root / DOC,
            {
                "source": plate.SOURCE,
                "assembly": seal,
                "live_cues": live,
                "studio": primary,
                "alternate": secondary,
                "replacement_frames": changed,
                "macro": macro,
                "timeline": shots,
                "cues": cues,
                "pcm": sha,
                "code": code,
                "files": stock.tree(root),
            },
        )
        identity = digest(root / DOC)
        opened(root, identity)
        _publish(root, destination)
    print("PROJECT", identity, flush=True)
    return identity


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assembly", type=Path)
    parser.add_argument("seal")
    parser.add_argument("destination", type=Path)
    for name in ("insert", "alternate"):
        parser.add_argument("--" + name, nargs=3, metavar=("ROOT", "PIN", "RECEIPTS"))
    args = parser.parse_args()

    def owner(v):
        return (Path(v[0]).absolute(), v[1], v[2]) if v is not None else None

    prepare(
        args.assembly.absolute(),
        args.seal,
        args.destination.absolute(),
        insert=owner(args.insert),
        alternate=owner(args.alternate),
    )


if __name__ == "__main__":
    main()
