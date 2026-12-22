"""Replay the six development probes against archived Direct. Never save a project."""

import argparse
import math
import subprocess
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from PIL import Image
from PIL import __version__ as pillow_version

from . import direct3_record, direct3_run, forge_design, reforge, reforge_cycles, window_film
from .alloy_cycles import digest, write
from .lathe_record import matches
from .lathe_schema import require
from .reforge import FRAMES, SIZE
from .reforge_cycles import publish, wait_for

SHOTS = ("original", "edit")
DIRECT = direct3_record.DISPATCH.parents[1] / "66-direct/study.json"
DIRECT_SHA = "dd29bb42d84d8bef92c994eeffefa6e62694a081ecd4d21c340744bdd6f4db26"


def pinned(path, expected):
    data, sha = forge_design.read_hashed(path)
    require(sha == expected, "Changed " + path.name)
    return data


def decode(folder, row):
    receipt = pinned(folder / "delivery.json", row["clock"]["receipt"])
    matches(row, receipt)
    movie = pinned(folder / "movie/result.json", row["movie_receipt"])
    path = folder / "movie/movie.mp4"
    hashes = row["rgb_sha256"]
    matches(
        movie["sink"],
        {
            "movie_sha256": row["movie"],
            "rgb_sha256": hashes,
            "decoded_rgb_sha256": hashes,
            "movie_bytes": path.stat().st_size,
        },
    )
    require(len(hashes) == len(set(hashes)) == 96 and digest(path) == row["movie"], "Changed movie")
    # Seek between frames 46 and 47. Verify the requested RGB identities after decoding.
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-threads",
            "2",
            "-ss",
            "1.9",
            "-i",
            str(path),
            "-frames:v",
            str(len(FRAMES)),
            "-fps_mode",
            "passthrough",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "pipe:1",
        ]
    )
    stride = 3 * math.prod(SIZE)
    require(len(raw) == stride * len(FRAMES), "Incomplete probes")
    images = {}
    for i, frame in enumerate(FRAMES):
        rgb = raw[i * stride : (i + 1) * stride]
        require(sha256(rgb).hexdigest() == hashes[frame - 1], f"Wrong RGB at {frame}")
        images[frame] = Image.frombytes("RGB", SIZE, rgb)
    return images


def prepare(root, dest):
    dispatch = pinned(direct3_record.DISPATCH, direct3_record.DISPATCH_SHA)
    plans, previews, jobs = {}, {}, {}
    for shot in SHOTS:
        start = perf_counter()
        (row,) = (r for r in dispatch["results"] if r["route"] == "rapid" and r["shot"] == shot)
        folder = root / "fresh" / f"rapid-{shot}"
        job = jobs[shot] = direct3_run.make_job(folder / "design", shot)
        matches(job, {"project": row["project"], "build_sha256": row["build_receipt"]})
        images = previews[shot] = decode(folder, row)
        tick = perf_counter()
        regions = {}
        for frame in FRAMES:
            neighbor = frame - 1 if frame != FRAMES[0] else frame + 1
            regions[frame] = {
                **reforge.plan(images[frame], images[neighbor]),
                "neighbor": neighbor,
                "preview_rgb": row["rgb_sha256"][frame - 1],
            }
        plans[shot] = {
            "regions": regions,
            "project": job["project"],
            "movie": row["movie"],
            "request": row["request"],
            "rapid_archive_96_wall_s": row["clock"]["wall_s"],
            "input_s": tick - start,
            "plan_s": perf_counter() - tick,
        }
    write(dest / "plan.json", plans)
    return plans, previews, jobs


def check_pose(pose, target):
    require(
        math.dist(pose["eye"], target["eye"]) <= 1e-5
        and math.dist(pose["key"], target["key"]) <= 1e-5
        and abs(pose["angle"] - target["angle"]) <= 1e-5,
        "Wrong hero pose",
    )


def probe(blender, design, folder, job, control, previews, regions, references):
    start = perf_counter()
    folder.mkdir()
    shot = job["shot"]
    write(folder / "job.json", job)
    command = [
        blender,
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        design / f"{shot}.blend",
        "--python-exit-code",
        "1",
        "-P",
        Path(reforge_cycles.__file__).resolve(),
        "--",
        folder,
    ]
    with (
        (folder / "blender.log").open("xb") as log,
        subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT
        ) as child,
    ):
        try:
            settings = wait_for(folder / "settings.json", child)
            require(settings == control["settings"], "Changed Direct profile or device")
            setup_s = perf_counter() - start
            index = 0

            def render(frame, kind, rect):
                nonlocal index
                tick = perf_counter()
                publish(folder / f"request-{index}.json", [frame, kind, rect])
                event = wait_for(folder / f"result-{index}.json", child)
                index += 1
                matches(
                    event,
                    {
                        "frame": frame,
                        "kind": kind,
                        "rect": list(rect),
                        "border_enabled": kind == "crop",
                    },
                )
                check_pose(event["pose"], control["poses"][frame - 1])
                event["round_trip_s"] = perf_counter() - tick
                tick = perf_counter()
                image = window_film.read_crop(folder / f"{kind}-{frame}.tga", rect)
                event["rgb_sha256"] = sha256(image.tobytes()).hexdigest()
                event["read_s"] = perf_counter() - tick
                return image, event

            result = reforge.evaluate(previews, regions, references, render)
            publish(folder / f"request-{index}.json", None)
            require(child.wait(timeout=30) == 0, "Blender failed")
        finally:
            if child.poll() is None:
                child.kill()
    result.update(
        session_wall_s=perf_counter() - start, setup_s=setup_s, settings=settings, job=job
    )
    require(job == direct3_run.make_job(design, shot), "Changed project")
    return result


def run(root, dest, blender):
    start = perf_counter()
    dest.mkdir(parents=True)
    plans, previews, jobs = prepare(root, dest)
    plan_hash = digest(dest / "plan.json")
    # Both shots are committed before loading even the Direct study metadata.
    direct = pinned(DIRECT, DIRECT_SHA)
    matches(direct, {"dispatch_sha256": direct3_record.DISPATCH_SHA})
    report = {
        "dispatch_sha256": direct3_record.DISPATCH_SHA,
        "direct_sha256": DIRECT_SHA,
        "plan_sha256": plan_hash,
        "plans": plans,
        "pillow": pillow_version,
        "scope": "Development probes only. Direct oracle controls escalation. No delivery claim.",
        "code": {p.name: digest(p) for p in Path(__file__).parent.glob("reforge*.py")},
        "shots": {},
    }
    for shot in SHOTS:
        tick = perf_counter()
        control = direct["shots"][shot]
        plan = plans[shot]
        matches(control, {"route": "direct3", "shot": shot, "request": plan["request"]})
        matches(control["job"], {"scene_sha256": jobs[shot]["scene_sha256"]})
        require(
            control["project"] != plan["project"] and control["movie"] != plan["movie"],
            "Shared control",
        )
        references = decode(root / "direct3" / f"direct3-{shot}", control)
        info = {
            "oracle_input_s": perf_counter() - tick,
            "direct_movie": control["movie"],
            "direct_rgb": [control["rgb_sha256"][f - 1] for f in FRAMES],
            "oracle_archive_96_wall_s": control["clock"]["wall_s"],
        }
        if blender:
            result = probe(
                blender,
                root / "fresh" / f"rapid-{shot}" / "design",
                dest / shot,
                jobs[shot],
                control,
                previews[shot],
                plan["regions"],
                references,
            )
            report["shots"][shot] = {**info, **result}
            write(dest / shot / "study.json", report["shots"][shot])
            print(
                shot,
                result["costs"],
                "selected pass",
                result["quality"]["selected"]["passed"],
                flush=True,
            )
        else:
            print(shot, "verified previews, project and control")
    require(digest(dest / "plan.json") == plan_hash, "Changed plan")
    if blender:
        report["wall_s"] = perf_counter() - start
        write(dest / "study.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("delivery", type=Path)
    parser.add_argument("dest", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--blender", type=Path)
    mode.add_argument("--check-inputs", action="store_true")
    args = parser.parse_args()
    run(args.delivery.resolve(), args.dest.resolve(), args.blender)
