"""Timeline stress against one native ray per 257 pixels on the full image grid."""

import argparse
import json
import subprocess
from pathlib import Path
from time import perf_counter

from .cards_movie import encode
from .flux_render import FILES, HERE, MODES, display, distribution, save, unpack
from .halo_run import digest, write
from .lathe_record import archive, matches
from .lathe_schema import require


def timeline(dest, binary):
    start = perf_counter()
    subset = []
    folder = dest / "images"
    folder.mkdir(parents=True)
    for frame in range(1, 97):
        begin = perf_counter()
        r = subprocess.run(
            [binary, HERE, "1080", str(frame), "focus"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=True,
        )
        receipt = json.loads(r.stderr)
        matches(receipt, {"stride": 257, "method": "focus"})
        require([v["mode"] for v in receipt["arms"]] == list(MODES), "Wrong arm order")
        color, ref, arms = unpack(r.stdout, 1920 * 1080, 257)
        selected = (ref >= 0) & (color[:, 3] > 0)
        value = arms[8]
        err = distribution(ref[selected], value[selected])
        image = display(color, value, 1080)
        sha = save(folder, f"frame_{frame:04d}", image)
        subset.append(
            {
                "frame": frame,
                "sha256": sha,
                "error": err,
                "worker": receipt["arms"][3],
                "device": receipt["device"],
                "projection_s": receipt["projection_s"],
                "all_methods_and_checks_s": perf_counter() - begin,
            }
        )
        del color, ref, value, arms, r, image
        if frame % 24 == 0:
            print(frame, round(perf_counter() - start, 3), flush=True)
    duration = perf_counter() - start
    require(
        len({row["sha256"] for row in subset}) == 96 and len({v["device"] for v in subset}) == 1,
        "Repeated image or mixed devices",
    )
    target = dest / "lossless"
    encode(folder, target, height=1080)
    verified = archive(folder, target, [v["sha256"] for v in subset])
    report = {
        "binary": digest(binary),
        "sources": {k: digest(HERE / k) for k in FILES},
        "qualified": False,
        "frames": subset,
        "validation_s": duration,
        "movie": verified,
    }
    write(dest / "timeline.json", report)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dest", type=Path)
    p.add_argument("binary", type=Path)
    a = p.parse_args()
    timeline(a.dest, a.binary.resolve())
