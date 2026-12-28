"""Drive the offline Sequencer recorder with synthetic or preverified local inputs."""

import argparse
import hashlib
import json
import math
import random
import time
from bisect import bisect_right
from pathlib import Path

from experiments.studio_exchange import camera_keys, media

from . import editor, recorder, verify


def fixture(film, seed=264):
    """Procedural paths, asymmetric landmarks and different cut lengths per edit."""
    rng = random.Random(seed)
    spec = media.plan(film)
    rotations = [rng.uniform(-2.9, 2.9) for _ in spec["shots"]]
    rows = [camera_keys.HEADER]
    for edit, starts in [("Original", spec["cuts"]), ("Revision", spec["revised"])]:
        for tick in range(spec["frames"]):
            lens = bisect_right(starts, tick + 1)
            yaw = rotations[lens - 1] + 0.013 * tick
            c, s = math.cos(yaw), math.sin(yaw)
            shift = 0 if lens == 1 else 342.3
            values = [
                edit,
                tick + 1,
                tick,
                f"Lens{lens:02}",
                41 * math.sin(tick / 80),
                -20 * lens,
                tick * 0.1,
                c,
                s,
                0,
                -s,
                c,
                0,
                0,
                0,
                1,
                32 + tick / 16,
                36,
                20.25,
                960 + shift,
                540 - shift / 4,
            ]
            rows.append(",".join(map(str, values)))
    return ("\n".join(rows) + "\n").encode()


def run(film, data, pin):
    results = []
    for edit in ("Original", "Revision"):
        start = time.perf_counter()
        plan = editor.plan_for(data, pin, film, edit)
        host = recorder.Recorder()
        _, _, returned, report = editor._write(host, plan, data)
        replay = json.loads(json.dumps(returned, allow_nan=False))
        editor.require(verify.check(data, replay) == report, "JSON return discrepancy")
        moved = sum(s["stop"] - s["start"] for s in replay["shots"] if s["crop"] != [384.0, 216.0])
        report.update(
            runtime="in-memory recorder only",
            keys=7 * report["frames"],
            off_axis_frames=moved,
            seconds=time.perf_counter() - start,
            shifted_crop_required=bool(moved),
        )
        results.append(report)
    return results


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--trusted", nargs=3, metavar=("FILM", "CAMERAS_CSV", "SHA256"))
    p.add_argument("--seed", type=int, default=264)
    a = p.parse_args()
    if a.trusted:
        film, name, pin = a.trusted
        path = Path(name)
        editor.require(
            path.absolute() == path.resolve(strict=True)
            and path.is_file()
            and path.stat().st_size <= 371000
            and path.stat().st_nlink == 1,
            "local CSV only",
        )
        with path.open("rb") as f:
            data = f.read(371001)
        results = run(film, data, pin)
    else:
        results = []
        for film in ("Forge", "Iris"):
            data = fixture(film, a.seed)
            results.extend(run(film, data, hashlib.sha256(data).hexdigest()))
    print(json.dumps(results, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
