"""Compare *decoded* pictures and audio on two trusted, already verified local IRIS cuts."""

import argparse
import json
import re
from hashlib import sha256
from pathlib import Path

from experiments.iris import delivery
from experiments.iris.finish import sha

from . import revision
from .contract import check


def table(data, width):
    rows = data.decode("ascii").splitlines()
    check("#tb 0: 1/24" in rows and "#hash: SHA256" in rows, "decode clock")
    result = []
    for row in rows:
        if row.startswith("#"):
            continue
        stream, dts, pts, duration, size, digest = map(str.strip, row.split(","))
        i = len(result)
        check(
            (int(stream), int(dts), int(pts), int(duration), int(size)) == (0, i, i, 1, width)
            and re.fullmatch("[a-f0-9]{64}", digest),
            "dropped or misordered frame",
        )
        result.append(digest)
    check(len(result) == 360, "incomplete movie")
    return result


def read(movie, digest):
    check(movie.absolute() == movie.resolve(strict=True) and sha(movie) == digest, "wrong movie")
    inputs = delivery._input(movie, "mov")
    master = movie.name == "Master.mov"
    frames = delivery._ff(
        *inputs,
        "-map",
        "0:v:0",
        "-fps_mode",
        "passthrough",
        "-c:v",
        "rawvideo",
        "-threads:v",
        "1",
        "-f",
        "framehash",
        "-hash",
        "sha256",
        "-",
    )
    audio = delivery._ff(*inputs, "-map", "0:a:0", "-f", "s16le", "-")
    n = 720000 * 4
    check(
        n <= len(audio) < n + 4096 and not len(audio) % 4 and (not master or n == len(audio)),
        "audio duration",
    )
    check(sha(movie) == digest, "changed movie")
    return table(frames, 1920 * 1080 * (6 if master else 1.5)), sha256(audio[:n]).hexdigest()


def compare(base, identity, changed, pin):
    base, changed = base.absolute(), changed.absolute()
    original, _ = revision.read_base(base, identity)
    new = revision._released(changed, pin)
    check(new["parent"] == identity, "unrelated movies")
    expected = {int(f) for f in new["affected_pixels"]}
    check(expected and min(expected) >= 277 and max(expected) <= 360, "unexpected title interval")
    outcome = {}
    for name in ("Master.mov", "Iris.mp4"):
        results = [
            read(root / "Delivery" / name, doc["delivery"]["files"][name]["sha256"])
            for root, doc in ((base, original), (changed, new))
        ]
        (a, x), (b, y) = results
        check(x == y, "changed soundtrack")
        diff = [f for f, (u, v) in enumerate(zip(a, b, strict=True), 1) if u != v]
        check(expected.intersection(diff), "no decoded revision")
        if name == "Master.mov":
            check(x == original["balance"]["pcm"], "wrong source")
            check(set(diff) <= expected, "changed unrelated master frames")
        # Inter-frame encoding and lookahead can alter earlier review frames.
        outcome[name] = {
            "changed": diff,
            "outside_lossless": sorted(set(diff) - expected),
            "unchanged_despite_lossless": sorted(expected - set(diff)),
            "same_audio_pairs": 720000,
        }
    check(
        sha(base / "report.json") == identity and sha(changed / "revision.json") == pin,
        "changed receipts",
    )
    return outcome


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("base", type=Path)
    p.add_argument("identity")
    p.add_argument("changed", type=Path)
    p.add_argument("pin")
    print(json.dumps(compare(**vars(p.parse_args()))))
