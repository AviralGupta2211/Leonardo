"""Reproduce three disputed edit decisions and one half-float carry on pinned local copies.

Run only on trusted, inspected worktrees. This script never fetches a branch or runs a model.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

PREVIS = "c911de2dd97c01a39546098a55c3657b04243866"
FILMS = "7d58685f02146d1a9054ddf46e9e7b3a4b7ba03d"


def assert_checkout(root, expected):
    def git(*args):
        return subprocess.check_output(["git", "-C", root, *args], text=True).strip()

    if (
        not re.fullmatch(r"[0-9a-f]{40}", expected)
        or git("rev-parse", "HEAD") != expected
        or git("status", "--porcelain")
    ):
        raise ValueError(f"Use a clean checkout of {expected}")


def check_previs(root, revision=PREVIS):
    assert_checkout(root, revision)
    sys.path.insert(0, str(root / "previs" / "finish"))
    import match
    import numpy as np
    import sound

    # Isolate the ranker from perception. Supply determinate upstream check results.
    timeline = {
        "name": "two",
        "fps": 24,
        "shots": [{"index": 1, "id": "a", "frames": 48}, {"index": 2, "id": "b", "frames": 48}],
    }

    def rank(start, end, checks):
        report = {
            "shots": [
                {
                    "index": 2,
                    "film_s": [start, end],
                    "checks": checks,
                    "off": 4.0 if checks else 0,
                    "why": [],
                }
            ]
        }
        fake_draft = SimpleNamespace(timeline=timeline)
        with (
            patch.object(match.media.Draft, "open", return_value=fake_draft),
            patch.object(match, "match", return_value=report),
        ):
            return match.compare_takes("two", ["sole.mp4"])["shots"][0]

    cut = match.Check(
        "cut.in",
        2.0,
        None,
        "s",
        "required",
        "fail",
        "high",
        [2.0],
        "The cut into this shot is missing.",
        4.0,
    )
    missing = rank(2.0, 4.0, [cut.record()])
    offset = rank(61 / 30, 118 / 30, [])
    # A source impulse before the cut must never recur in subsequent silence.
    rate = sound.RATE
    sample = np.zeros((rate, 2), dtype=np.float32)
    sample[-1 - rate // 20, 0] = 1.0
    silent = np.zeros_like(sample)
    first = sound.piece(sample, 0, rate, mirror=False)
    second = sound.piece(silent, 0, rate, mirror=False)
    joined = sound.lay([first, second])
    peak = float(np.max(np.abs(joined[rate : rate + rate // 8])))
    return {
        "revision": revision,
        "ranker_only": {
            "missing_required_cut": {
                "observed": missing["action"],
                "expected": "redo or respec",
                "correctly_rejected": missing["action"] in {"redo", "respec"},
            },
            "end_exclusive": {
                "requested": round(offset["in"] * 24) + offset["frames"],
                "available": round(118 / 30 * 24),
            },
        },
        "mirror_false": {"expected_peak_after_cut": 0.0, "actual_peak": round(peak, 6)},
    }


def check_film(root, revision=FILMS):
    assert_checkout(root, revision)
    code = """
#include "film.h"
#include "io.h"
#include <cstdio>
int main() {
  for(float x : {1.0f, 1.9999f, -1.9999f, 2.0f, 7.9999f}) {
    std::printf("%.5f %.5f %.5f\\n", x, lk::half_to_float(lk::float_to_half(x)),
                lk::io::from_half(lk::io::to_half(x)));
  }
}
"""
    with TemporaryDirectory() as tmp:
        exe = Path(tmp) / "half"
        subprocess.run(
            ["c++", "-std=c++17", "-O2", "-I", root / "films/kit", "-x", "c++", "-", "-o", exe],
            input=code,
            text=True,
            check=True,
        )
        lines = subprocess.check_output([exe], text=True).splitlines()
    return {
        "revision": revision,
        "columns": ["input", "film_cache", "exr_helper"],
        "round_trip": [list(map(float, row.split())) for row in lines],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previs", required=True, type=Path)
    parser.add_argument("--films", required=True, type=Path)
    parser.add_argument(
        "--previs-head", default=PREVIS, help="Explicit trusted revision to inspect"
    )
    parser.add_argument("--films-head", default=FILMS, help="Explicit trusted revision to inspect")
    args = parser.parse_args()
    print(
        json.dumps(
            {
                "previs": check_previs(args.previs.resolve(), args.previs_head),
                "films": check_film(args.films.resolve(), args.films_head),
            },
            indent=2,
        )
    )
