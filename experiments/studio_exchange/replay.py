"""Exercise a Leonardo production locally. Only use an owned build with its recorded scene digest."""

import argparse
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import bundle, cameras, chart, conform, layers, media, rehearse, stage

HERE = Path(__file__).resolve().parent


def blender(binary, script, *args):
    subprocess.run(
        [
            binary,
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "--python",
            HERE / (script + ".py"),
            "--",
            *args,
        ],
        stdin=subprocess.DEVNULL,
        check=True,
    )


def late(film, handoff, source):
    """Keep duration and pictures unchanged while delaying both channels by exactly one sample."""
    count, codec = (192000, "pcm_s24le") if film == "Forge" else (720000, "pcm_s16le")
    with tempfile.TemporaryDirectory(dir=source.parent) as folder:
        shifted = Path(folder)
        for frame in source.glob("*.png"):
            shutil.copyfile(frame, shifted / frame.name)
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-nostdin",
                "-xerror",
                "-n",
                "-protocol_whitelist",
                "file",
                "-f",
                "wav",
                "-i",
                source / "Mix.wav",
                "-af",
                f"adelay=1S:all=1,atrim=end_sample={count}",
                "-c:a",
                codec,
                shifted / "Mix.wav",
            ],
            check=True,
        )
        return conform.conform(film, "Original", handoff, shifted)


def editorial(film, handoff, target):
    layers = rehearse.clocks(media.plan(film), handoff)
    target.mkdir(mode=0o700)
    result = {}
    for name, stack in layers.items():
        folder = target / name
        rehearse.render(handoff, folder, stack)
        match = conform.conform(film, name, handoff, folder)
        stage.require(match["passed"], f"Wrong {name} return")
        result[name] = match
    other = conform.conform(film, "Original", handoff, target / "Revision")
    delay = late(film, handoff, target / "Original")
    stage.require(not other["passed"] and other["max_pcm_error"] <= 1, "Missed wrong cut")
    stage.require(not delay["passed"] and delay["max_rgb_error"] <= 1, "Missed delay")
    return dict(**result, wrong_cut=other, one_sample_late=delay)


def run(film, source, identity, job, binary, *, approved_layers):
    media._directory(job.parent)
    stage.require(not job.resolve().is_relative_to(source.resolve()), "Keep run outside source")
    stage.require(bundle.source_id(source, film) == identity, "Check the source scene identity")
    project = source / ("Scene.blend" if film == "Iris" else "Studio/Forge-Studio.blend")
    job.mkdir(mode=0o700)
    layers.check(film, source, approved_layers)
    timings = {}
    start = time.perf_counter()

    def mark(part):
        nonlocal start
        now = time.perf_counter()
        timings[part] = round(now - start, 3)
        print(part, timings[part], flush=True)
        start = now

    folder, track = job / "Stage", job / "Cameras.csv"
    blender(binary, "stage", film, project, identity, folder)
    receipt = stage.digest(folder / "exchange.json")
    keys = cameras.run("create", film, folder, receipt, track)
    scene = media._receipt(folder / "exchange.json")
    mark("stage_and_keys")
    projection = {}
    for label in ("OriginalScene", "ReopenedScene"):
        report = job / (label + ".json")
        blender(
            binary,
            "reframe",
            film,
            track,
            keys["sha256"],
            folder / (label + ".csv"),
            scene[label + "_sha256"],
            report,
        )
        projection[label] = media._receipt(report)
        stage.require(projection[label]["passed"], "Inaccurate centered camera")
    mark("centered_projection")
    test = job / "Chart"
    stage.require(chart.create(test)["passed"], "Failed EXR source")
    blender(binary, "over", test, stage.digest(test / "Card.exr"))
    linear = chart.check(test)
    stage.require(linear["passed"], "Failed EXR composites")
    mark("chart")
    handoff = job / "Handoff"
    proof = bundle.create(film, source, folder, handoff, receipt, approved_layers)
    mark("bundle_and_verify")
    edits = editorial(film, handoff, job / "Returns")
    mark("rehearsal_and_faults")
    stage.require(bundle.source_id(source, film) == identity, "Scene changed")
    layers.check(film, source, approved_layers)
    checked = bundle.verify(film, handoff, proof["manifest_sha256"])
    stage.require(checked == proof, "Package changed")
    mark("recheck")
    result = {
        "scope": "Blender, offline projection, mock layer decisions and local composites",
        "scene": scene,
        "stage_receipt": receipt,
        "cameras": keys,
        "fallback": projection,
        "chart": linear,
        "bundle": proof,
        "edits": edits,
        "seconds": timings,
        "passed": True,
    }
    stage.write(job / "Result.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("film", choices=("Forge", "Iris"))
    parser.add_argument("root", type=Path)
    parser.add_argument("scene_sha256", help="Expected digest from the trusted local authoring run")
    parser.add_argument("destination", type=Path)
    parser.add_argument("--blender", required=True, type=Path)
    parser.add_argument("--layers", required=True, help="approved sound and title digest")
    args = parser.parse_args()
    result = run(
        args.film,
        args.root.absolute(),
        args.scene_sha256,
        args.destination.absolute(),
        args.blender.resolve(strict=True),
        approved_layers=args.layers,
    )
    print("Manifest SHA-256", result["bundle"]["manifest_sha256"])


if __name__ == "__main__":
    main()
