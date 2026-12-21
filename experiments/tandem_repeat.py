"""Score a reversed pair of fresh builds against the same verified native take."""

import argparse
from pathlib import Path

from . import studio_record, studio_run, tandem_record, window_record
from .halo_run import digest, write
from .lathe_schema import require


def alternate(studio, repeat, shot, controls):
    native = studio / f"native-{shot}"
    arm = repeat / f"interval-{shot}"
    audits = studio.with_name(studio.name + "-audits")
    again = repeat.with_name(repeat.name + "-audits")
    control, baseline, identity = studio_record.audited(native, shot, "native", audits)
    require(
        controls["arms"][0] == baseline and controls["identity"] == identity, "Changed controls"
    )
    movie, row, candidate = studio_record.audited(arm, shot, "interval", again)
    require(candidate == identity, "Different repeat settings, motion or geometry")
    row.update(
        window_record.compare(
            window_record.verified(native / "movie", control),
            window_record.verified(arm / "movie", movie),
            True,
        )
    )
    studio_record.recheck(arm, row, again)
    studio_record.recheck(native, baseline, audits)
    for path, data in ((arm, row), (native, baseline)):
        require(digest(path / "movie/movie.mp4") == data["movie"], "Changed movie")
    return row


def pair(first, second, studio, repeat):
    require(all(r["quality"]["passed"] for r in (first, second, studio, repeat)), "Failed quality")
    for a, b in ((first, second), (studio, repeat)):
        require(a["window"]["rects"] == b["window"]["rects"], "Different repeat schedule")
    require(first["window"]["geometry"] == second["window"]["geometry"], "Different repeat support")
    return [
        a["clock"]["wall_s"] / b["clock"]["wall_s"] for a, b in ((studio, first), (repeat, second))
    ]


def study(studio, root, repeat, other):
    controls = studio_record.study(studio)
    rows = [r for v in controls["shots"].values() for r in v["arms"]]
    result = {}
    for shot in studio_run.SHOTS:
        group = controls["shots"][shot]
        first = tandem_record.compare(studio, root, shot, group)
        second = tandem_record.compare(studio, other, shot, group)
        later = alternate(studio, repeat, shot, group)
        prior = next(r for r in group["arms"] if r["route"] == "interval")
        rows.extend([first, second, later])
        arms = [first, second, prior, later]
        ratios = pair(*arms) if all(r["quality"]["passed"] for r in arms) else None
        result[shot] = {
            "first": first,
            "second": second,
            "studio": prior,
            "studio_repeat": later,
            "studio_over_tandem": ratios,
        }
        print(shot, ratios, flush=True)
    studio_record.check_independent(rows)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("studio", "root", "repeat", "other", "output"):
        parser.add_argument(k, type=Path)
    a = parser.parse_args()
    evidence = study(a.studio, a.root, a.repeat, a.other)
    write(a.output, evidence)
    raise SystemExit(int(any(v["studio_over_tandem"] is None for v in evidence.values())))
