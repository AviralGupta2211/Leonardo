"""Cross-check the public summaries with Python's standard library. No media required.

Supply --job only with a retained private replay from this measurement. A new
production run has new file identities and costs, even on the same machine.
"""

import argparse
import hashlib
import json
import math
from pathlib import Path

CUTS = {"Forge": (96, 24, 120988, 3, 2), "Iris": (360, 174, 462191, 5, 1)}


def check(condition):
    if not condition:
        raise ValueError("inconsistent exchange measurement")


def verify(film, record, job=None):
    frames, parts, vertices, cameras, shifted = CUTS[film]
    r = record["replay"]
    stage, keys, deliveries = r["scene"], r["cameras"], r["edits"]
    moves = stage["poses"]
    check(r["passed"] and stage["passed"] and stage["film"] == film)
    check((stage["frames"], stage["parts"], stage["vertices"]) == (frames, parts, vertices))
    check(len(stage["cameras"]) == cameras and stage["rigid_mesh_checks"] == 2 * frames * parts)
    check(
        moves["passed"]
        and moves["rows"] == frames * parts
        and max(moves["max_matrix"], moves["max_translation_m"]) <= 0.00002
    )
    check(
        all(
            v["passed"]
            and v["screen_px"] <= 0.1
            and v["world_m"] <= 0.00002
            and v["lens_mm"] <= 0.001
            for v in stage["edits"].values()
        )
    )
    check(keys["passed"] and keys["optics"]["passed"] and keys["optics"]["keys"] == 2 * frames)
    check(not keys["if_centered"]["passed"] and keys["if_centered"]["screen_px"] > 0.1)
    for tag in ("source", "reopened"):
        check(
            keys[tag]["passed"]
            and keys[tag]["rows"] == 16 * frames
            and keys[tag]["screen_px"] <= 0.1
        )
    for name in ("OriginalScene", "ReopenedScene"):
        row = r["fallback"][name]
        check(row["keys"] == keys["sha256"] and row["points"] == stage[name + "_sha256"])
        check(
            row["passed"]
            and row["rows"] == 16 * frames
            and row["max_px"] <= 0.1 < row["rounded_max_px"]
        )
    markers = record["renders"]
    check(
        markers["keys"] == keys["sha256"] and markers["reference"] == stage["OriginalScene_sha256"]
    )
    check(markers["passed"] and len(markers["observations"]) == shifted)
    for trial in markers["observations"].values():
        check(
            trial["markers"] == 8
            and max(trial["native_shift_px"], trial["fractional_px"]) <= 0.1 < trial["rounded_px"]
        )
    relocated = record["relocation"]
    check(relocated["verified_keys_sha256"] == keys["sha256"] and relocated["landmarks"]["passed"])
    check(
        relocated["verified_manifest_sha256"] == r["bundle"]["manifest_sha256"]
        and r["bundle"]["passed"]
    )
    check(record["usd"]["strict"] and record["usd"]["load_only"])
    check(r["chart"]["passed"] and max(r["chart"]["max_abs"].values()) <= 0.0025)
    for name in ("Original", "Revision"):
        delivery = deliveries[name]
        check(delivery == relocated[name.lower()] and delivery["passed"])
        check((delivery["frames"], delivery["samples_per_channel"]) == (frames, frames * 2000))
        check(delivery["max_rgb_error"] <= 1 and delivery["max_pcm_error"] <= 1)
    check(
        not deliveries["one_sample_late"]["passed"]
        and deliveries["one_sample_late"]["max_pcm_error"] > 1
    )
    check(not deliveries["wrong_cut"]["passed"] and deliveries["wrong_cut"]["max_rgb_error"] > 1)
    negatives = record["controls"]
    optics = negatives["wrong_optics"]
    check(negatives["passed"] and optics["source"]["passed"] and not optics["optics"]["passed"])
    check(not negatives["offset_one_mm"]["passed"] and not negatives["half_float_return"]["passed"])
    check(negatives["half_float_return"]["card_sha256"] == record["card_sha256"])
    check(len(set(negatives["layers"]["swapped"])) == 2)
    check(negatives["layers"]["title_hold_rejected"] is (True if film == "Iris" else None))
    if job is not None:
        for name, field in (("Result.json", "result_sha256"), ("Chart/Card.exr", "card_sha256")):
            check(hashlib.sha256((job / name).read_bytes()).hexdigest() == record[field])
        check(json.loads((job / "Result.json").read_text()) == r)
    seconds = math.fsum(r["seconds"].values())
    check(0 < seconds < math.inf)
    return {
        "film": film,
        "poses": moves["rows"],
        "projection_rows": 16 * frames,
        "markers": 8 * shifted,
        "edited_pictures": 2 * frames,
        "replay_seconds": round(seconds, 3),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("film", choices=CUTS)
    parser.add_argument("--job", type=Path)
    args = parser.parse_args()
    path = Path(__file__).with_name(args.film + ".json")
    print(json.dumps(verify(args.film, json.loads(path.read_text()), args.job)))
