"""Rebuild the film from the shot and stereo sources. Verify on return.

Trusted local operation. Keep supplied digests, source trees, approvals and
Blender installation under the operator's control. A transmission from
another party is outside this exercise.
"""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from time import monotonic

from experiments.iris import delivery

from . import cut, plate, project, stock, weave
from .plate import digest, need, read, write

WATCH = "Review.mp4"
MASTER = "Master.mov"
RELEASE = "release.json"


def version(late):
    return {**project.version(late), **stock.sources(("screen", "cut"), ("delivery", "tile_color"))}


def check_clock(result, macro):
    count = 142 if macro is None else 216
    probes = sorted({i for _, _, _, start, n in cut.clips(macro) for i in (start, start + n - 1)})
    expected = list(cut.STEMS) + ([] if macro is None else ["cam"])
    mix = result.get("native_mix", {})
    need(
        result.get("size") == [1920, 1080]
        and result.get("fps") == 24
        and result.get("mapped_frames") == result.get("frames") == count
        and result.get("macro") == macro
        and result.get("stems") == expected
        and result.get("sample_rate") == 48000
        and result.get("samples_per_channel") == count * 2000
        and result.get("audible") in ("stems", "master")
        and result.get("reopened") is True
        and result.get("stem_sum_exact") is True
        and result.get("rgb16_exact_frames") == probes
        and mix.get("pcm16_matches") is True
        and mix.get("format") == "F32"
        and mix.get("pcm_scale") == 32767
        and 0 <= mix.get("extra_samples_per_channel", -1) <= cut.BLOCK
        and 0 <= mix.get("max_error_lsb", -1) <= 0.5,
        "native readback clock, picture or mix",
    )


def command(app, root, macro, pin=None):
    need(app.is_absolute() and app.is_file(), "expected trusted Blender executable")
    args = [
        str(app),
        "--background",
        "--factory-startup",
        "--disable-autoexec",
        "--python-exit-code",
        "1",
        "-P",
        str(stock.HERE / "cut.py"),
        "--",
        str(root),
    ]
    if macro is not None:
        args += ["--macro", str(macro)]
    if pin is not None:
        args += ["--verify", pin]
    output = subprocess.run(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        timeout=720,
        check=False,
    )
    text = output.stdout.decode("utf-8", "replace")
    rows = [s[4:] for s in text.splitlines() if s.startswith("CUT ")]
    if output.returncode or len(rows) != 1:
        raise ValueError(f"native verification {output.returncode} {text[-1600:]}")
    result = json.loads(rows[0])
    need(
        result["sha256"] == digest(root / "Cut.blend")
        and result["reopened"]
        and result["stem_sum_exact"]
        and result["macro"] == macro
        and result["mapped_frames"] == (142 if macro is None else 216),
        "native edit",
    )
    need(pin is None or result["sha256"] == pin, "changed native project")
    check_clock(result, macro)
    return result


def conform(root, plan, folder):
    """Use actual frame bytes, not links or guessed numbering through the cut."""
    folder.mkdir(mode=0o700)
    result = []
    for i, (name, f) in enumerate(plan["timeline"], 1):
        relative = f"{name}/{f:04d}.png"
        need("//" + relative == cut.source_at(i, plan["macro"]), "edit map disagrees")
        dst = weave.tile(folder, i)
        src = root / relative
        expected = plan["files"][relative]
        need(digest(src) == expected, "different frame")
        shutil.copyfile(src, dst)
        need(digest(dst) == expected, "conform changed")
        result.append(expected)
    return result


def sound(root, plan):
    """Independently reproduce all stems and the mix, including any retime."""
    stems, mix = project.sounds(
        plan["live_cues"], plan["macro"] is not None, plan["alternate"] is not None
    )
    audio = root / "Audio"
    count = len(mix)
    raw = cut.pcm(audio / "Mix.wav", count).tobytes()
    need(
        raw == mix.astype("<i2").tobytes() and hashlib.sha256(raw).hexdigest() == plan["pcm"], "mix"
    )
    for name, stem in stems.items():
        need(
            cut.pcm(audio / "Stems" / (name + ".wav"), count).tobytes()
            == stem.astype("<i2").tobytes(),
            "stem",
        )


def outputs(root, plan, temp, *, create):
    paths = conform(root, plan, temp / "Frames")
    sound(root, plan)
    dest = root / "Delivery"
    job = delivery.deliver if create else delivery.verify
    result = job(
        temp / "Frames",
        root / "Audio" / "Mix.wav",
        dest,
        count=len(paths),
        review=WATCH,
        aac="independent",
    )
    need(result["pcm_sha256"] == plan["pcm"], "different approved audio")
    captions = root / "license.json"
    if create:
        shutil.copyfile(captions, dest / "license.json")
    need(digest(captions) == digest(dest / "license.json"), "rights record")
    need(json.loads((dest / "delivery.json").read_bytes()) == result, "export receipt")
    return {"lossless": paths, "export": result}


def opened(root, pin):
    receipt = root / RELEASE
    need(digest(receipt) == pin, "release identity")
    report = read(receipt)
    original = root / project.DOC
    need(digest(original) == report["project"], "project identity")
    plan = read(original)
    checked = stock.sealed(root, pin, RELEASE, version(plan["alternate"] is not None))
    need(checked == report and report["format"] == "contact-1", "film version")
    need(
        all(report["files"].get(k) == v and k in report["files"] for k, v in plan["files"].items()),
        "post changed source",
    )
    need(
        plan["source"] == plate.SOURCE and report["native"]["sha256"] == digest(root / "Cut.blend"),
        "ownership",
    )
    project.check_plan(root, plan)
    check_clock(report["native"], plan["macro"])
    need(
        digest(root / "license.json") == digest(root / "Delivery" / "license.json"), "rights record"
    )
    return plan, report


def publish(root, pin, dest, blender):
    work, seal = root, pin
    start = monotonic()
    stock.target(dest, work)
    plan = project.opened(work, seal)
    code = version(plan["alternate"] is not None)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".studio-") as folder:
        temp = Path(folder)
        root = temp / "Film"
        stock.duplicate(work, root, {**plan["files"], project.DOC: seal})
        need(project.opened(root, seal) == plan, "bad backup")
        native = command(blender, root, plan["macro"])
        edited = monotonic()
        report = outputs(root, plan, temp, create=True)
        printed = monotonic()
        need(
            project.opened(work, seal) == plan and version(plan["alternate"] is not None) == code,
            "inputs changed",
        )
        write(
            root / RELEASE,
            {
                "format": "contact-1",
                "project": seal,
                "code": code,
                "native": native,
                **report,
                "files": stock.tree(root),
                "times": {"copy_and_native": edited - start, "conform_and_print": printed - edited},
            },
        )
        result = digest(root / RELEASE)
        opened(root, result)
        delivery._publish(root, dest)
    print("FILM", result, flush=True)
    return result


def verify(root, pin, blender):
    plan, report = opened(root, pin)
    test = command(blender, root, plan["macro"], report["native"]["sha256"])
    # A float mix can differ in the last bit. Demand the same approved PCM16,
    # audible mode and timeline. cut verifies these directly on each reopen.
    for k in (
        "sha256",
        "frames",
        "macro",
        "audible",
        "sample_rate",
        "samples_per_channel",
        "rgb16_exact_frames",
    ):
        need(test[k] == report["native"][k], "native readback")
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".replay-") as folder:
        state = outputs(root, plan, Path(folder), create=False)
        need(all(report[k] == v for k, v in state.items()), "fresh comparison failed")
    need(opened(root, pin) == (plan, report), "changed during playback")
    print("REPLAY", pin, flush=True)


def restore(root, pin, dest):
    stock.target(dest, root)
    _, report = opened(root, pin)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".undo-") as tmp:
        restored = Path(tmp) / "Original"
        stock.duplicate(root, restored, {**report["files"], RELEASE: pin})
        need(opened(restored, pin)[1] == report and opened(root, pin)[1] == report, "inexact undo")
        delivery._publish(restored, dest)
    print("RESTORED", pin, flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_subparsers(dest="mode", required=True)
    for k in ("publish", "verify", "restore"):
        arg = modes.add_parser(k)
        arg.add_argument("root", type=Path)
        arg.add_argument("pin")
        if k != "verify":
            arg.add_argument("dest", type=Path)
        if k != "restore":
            arg.add_argument("--blender", type=Path, required=True)
    args = vars(p.parse_args())
    job = {"publish": publish, "verify": verify, "restore": restore}[args.pop("mode")]
    job(**{k: (v.absolute() if isinstance(v, Path) else v) for k, v in args.items()})


if __name__ == "__main__":
    main()
