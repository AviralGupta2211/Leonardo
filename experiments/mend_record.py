"""Offline full-frame Mend replay. Every image is already rendered."""

import argparse
import hashlib
import resource
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter, process_time

from PIL import __version__ as pillow_version

from . import direct3_record, forge_design, mend, rescue_metric, take_metrics, window_record
from .alloy_cycles import digest, write
from .lathe_record import matches, read
from .lathe_schema import require
from .stream_relay import FRAMES, SIZE

DIRECT = direct3_record.DISPATCH.parents[1] / "66-direct/study.json"
DIRECT_SHA = "dd29bb42d84d8bef92c994eeffefa6e62694a081ecd4d21c340744bdd6f4db26"
CANDIDATES = ("rapid", "cycles4", "quality")
ROUTES = ("candidate", "focus", "expand", "rectangles", "guarded", "full_fresh")


def bindings(candidate):
    """Only the pinned development deliveries may play these three distinct roles."""
    require(candidate in CANDIDATES, "Unsupported candidate")
    dispatch, sha = forge_design.read_hashed(direct3_record.DISPATCH)
    require(sha == direct3_record.DISPATCH_SHA, "Changed Dispatch evidence")
    direct, sha = forge_design.read_hashed(DIRECT)
    require(sha == DIRECT_SHA, "Changed Direct evidence")
    matches(direct, {"dispatch_sha256": direct3_record.DISPATCH_SHA})
    shots = {}
    for shot in ("original", "edit"):
        rows = {r["route"]: r for r in dispatch["results"] if r["shot"] == shot}
        control = direct["shots"][shot]
        donor = rows["cycles8"]
        matches(control, {"request": donor["request"], "route": "direct3", "shot": shot})
        matches(rows[candidate], {"request": donor["request"]})
        matches(control["control"], {k: donor[k] for k in ("movie", "project", "rgb_sha256")})
        sources = shots[shot] = (rows[candidate], donor, control)
        for key in ("project", "movie", "movie_receipt"):
            require(len({r[key] for r in sources}) == 3, f"Reused {key}")
    return shots


def archive(root, row):
    """Verify the signed-off movie receipt and exact decoded RGB timeline."""
    route, shot = row["route"], row["shot"]
    folder = root / ("direct3" if route == "direct3" else "fresh") / f"{route}-{shot}"
    receipt, sha = forge_design.read_hashed(folder / "delivery.json")
    matches(row, receipt)
    matches(row["clock"], {"receipt": sha})
    require(read(folder / "clock.json") == row["clock"], "Changed clock")
    dest = folder / "movie"
    movie, sha = forge_design.read_hashed(dest / "result.json")
    matches(row, {"movie_receipt": sha})
    hashes = row["rgb_sha256"]
    require(len(hashes) == len(set(hashes)) == len(FRAMES), "Bad RGB timeline")
    sink = movie["sink"]
    matches(
        sink, {"movie_sha256": row["movie"], "rgb_sha256": hashes, "decoded_rgb_sha256": hashes}
    )
    path = dest / "movie.mp4"
    require(path.is_file() and not path.is_symlink(), "Expected regular movie")
    matches(sink, {"movie_bytes": path.stat().st_size})
    return dest, {
        "job": {"movie": True},
        "sink": sink,
        "writes": [{"frame": f, "rgb_sha256": h} for f, h in zip(FRAMES, hashes, strict=True)],
    }


def frames(root, row):
    dest, movie = archive(root, row)
    require(digest(dest / "movie.mp4") == row["movie"], "Changed input movie")
    # Existing probe, strict length, per-frame hash and final movie hash checks.
    for event, image in window_record.verified(dest, movie):
        yield event["frame"], image


@contextmanager
def timed(clocks, key):
    start, cpu = perf_counter(), process_time()
    yield
    elapsed, host = perf_counter() - start, process_time() - cpu
    entry = clocks.setdefault(key, {"wall_s": 0.0, "process_cpu_s": 0.0})
    entry["wall_s"] += elapsed
    entry["process_cpu_s"] += host


def failed_blocks(reference, image):
    """Label local failures for diagnostics only, after all routing decisions."""
    return bytes(s < mend.FLOOR for s in rescue_metric.scores(reference, image))


def count_hits(mask, failures):
    return sum(bad for chosen, bad in zip(mask, failures, strict=True) if chosen)


def ratio(n, d):
    return n / d if d else None


class Trial:
    """One continuous residual history per route, including transitions to full refresh."""

    def __init__(self):
        self.rows = []
        self.previous = None
        self.totals = Counter()
        self.rgb = hashlib.sha256()

    def measure(self, frame, reference, image, mask, failed, donor_failed):
        row, self.previous = take_metrics._measure(frame, reference, image, self.previous)
        selected = mask.count(255)
        hits = count_hits(mask, failed)
        missed = sum(failed) - hits
        residual = missed + count_hits(mask, donor_failed)
        # Aligned hard copies cannot affect any unselected SSIM block.
        require((row["min_block_ssim"] < mend.FLOOR) == bool(residual), "Grid mismatch")
        self.rgb.update(image.tobytes())
        row.update(
            refreshed_pixels=mend.area(image.size, mask),
            refreshed_blocks=selected,
            captured_blocks=hits,
            missed_blocks=missed,
            residual_blocks=residual,
            mask_sha256=hashlib.sha256(mask).hexdigest(),
        )
        self.rows.append(row)
        self.totals.update(
            {
                k: row[k]
                for k in (
                    "refreshed_pixels",
                    "refreshed_blocks",
                    "captured_blocks",
                    "missed_blocks",
                    "residual_blocks",
                )
            }
        )
        # Expected number under uniform selection of the same block count per frame.
        self.totals["random_expected_hits"] += selected * sum(failed) / len(mask)

    def summary(self, size):
        quality = take_metrics._summary(self.rows, size)
        totals = self.totals
        hits = totals["captured_blocks"]
        return {
            "quality": quality,
            "rgb_sequence_sha256": self.rgb.hexdigest(),
            **totals,
            "refreshed_fraction": totals["refreshed_pixels"] / (len(self.rows) * size[0] * size[1]),
            "precision": ratio(hits, totals["refreshed_blocks"]),
            "recall": ratio(hits, hits + totals["missed_blocks"]),
            "failed_local_frames": sum(r["residual_blocks"] > 0 for r in self.rows),
            "frames_with_misses": sum(r["missed_blocks"] > 0 for r in self.rows),
        }


def evaluate(candidates, donors, controls, timeline=FRAMES, size=SIZE):
    trials = {name: Trial() for name in ROUTES}
    history = None
    plans, clocks = [], {}
    decisions = Counter()
    submitted = 0
    for f, (index, image), (d, donor), (c, reference) in zip(
        timeline, candidates, donors, controls, strict=True
    ):
        require(f == index == d == c, "Mismatched frame order")
        require(
            all(i.size == size and i.mode == "RGB" for i in (image, donor, reference)),
            "Invalid frame",
        )
        with timed(clocks, "plan"):
            proposal = mend.plan(image, history)
            history = image
        outputs = {"candidate": image, "full_fresh": donor}
        for name, mask in proposal.masks.items():
            with timed(clocks, "copy_" + name):
                outputs[name] = mend.composite(image, donor, mask)
        with timed(clocks, "evaluation"):
            failed = failed_blocks(reference, image)
            donor_failed = failed_blocks(reference, donor)
            n = len(failed)
            masks = dict(proposal.masks, candidate=bytes(n), full_fresh=bytes([255]) * n)
            for name, trial in trials.items():
                trial.measure(f, reference, outputs[name], masks[name], failed, donor_failed)
            decisions[proposal.decision] += 1
            pixels = sum(
                (u - x) * (v - y) for rect in proposal.crops for x, y, u, v in [rect["submit"]]
            )
            submitted += pixels
            plans.append(
                {
                    "frame": f,
                    "spatial_alerts": proposal.spatial,
                    "temporal_alerts": proposal.temporal,
                    "alert_blocks": proposal.alerts.count(255),
                    "unflagged_failures": sum(failed) - count_hits(proposal.alerts, failed),
                    "decision": proposal.decision,
                    "crops": proposal.crops,
                    "submitted_pixels": pixels,
                }
            )
    return {
        "routes": {key: trial.summary(size) for key, trial in trials.items()},
        "decisions": dict(decisions),
        "fallback_frames": decisions["cold"] + decisions["overflow"],
        "unflagged_failures": sum(p["unflagged_failures"] for p in plans),
        "rectangle_submissions": sum(len(p["crops"]) for p in plans),
        "rectangle_submitted_fraction": submitted / (len(plans) * size[0] * size[1]),
        "plans": plans,
        "timing": clocks,
    }


def shot_study(root, sources):
    clocks = {}
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    with timed(clocks, "offline_total"):
        result = evaluate(*(frames(root, row) for row in sources))
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    clocks["offline_total"]["child_cpu_s"] = (
        after.ru_utime - before.ru_utime + after.ru_stime - before.ru_stime
    )
    result["timing"].update(clocks)
    # Direct used the reverse order. All six gate values are symmetric.
    published = sources[2]["quality"]
    matches(
        result["routes"]["full_fresh"]["quality"],
        {key: published[key] for key in (*published["worst_frames"], "thresholds")},
    )
    result["sources"] = {
        role: {
            "route": row["route"],
            "shot": row["shot"],
            "movie_sha256": row["movie"],
            "movie_receipt_sha256": row["movie_receipt"],
            "delivery_sha256": row["clock"]["receipt"],
            "historical_delivery_wall_s": row["clock"]["wall_s"],
            "historical_delivery_cpu_s": row["clock"]["cpu_s"],
        }
        for role, row in zip(("candidate", "replacement", "reference"), sources, strict=True)
    }
    return result


def study(root, candidate):
    shots = bindings(candidate)
    return {
        "scope": "Offline 1080p composites from complete pre-rendered Forge development takes",
        "delivery_qualified": False,
        "live_acceleration_measured": False,
        "held_out_layout": "edit",
        "pillow": pillow_version,
        "dispatch_sha256": direct3_record.DISPATCH_SHA,
        "direct_sha256": DIRECT_SHA,
        "code_sha256": {
            p.name: digest(p)
            for p in (
                Path(__file__),
                Path(mend.__file__),
                Path(take_metrics.__file__),
                Path(rescue_metric.__file__),
            )
        },
        "shots": {shot: shot_study(root, rows) for shot, rows in shots.items()},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("delivery", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--candidate", required=True, choices=CANDIDATES)
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error("Use a new report path")
    result = study(args.delivery, args.candidate)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write(args.output, result)
    for shot, data in result["shots"].items():
        print(
            shot,
            data["decisions"],
            "padded fraction",
            round(data["rectangle_submitted_fraction"], 4),
        )
        for name, trial in data["routes"].items():
            q = trial["quality"]
            print(
                name,
                f"refresh={trial['refreshed_fraction']:.3%}",
                f"missed={trial['missed_blocks']}",
                f"floor={q['min_block_ssim']:.5f}",
                q["defects"] or "passed",
            )


if __name__ == "__main__":
    main()
