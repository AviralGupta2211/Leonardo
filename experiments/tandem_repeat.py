"""Score a reversed pair of fresh builds against the same verified native take."""

import argparse
from pathlib import Path

from . import studio_record, studio_run, tandem_record, tandem_truth, window_record
from .halo_run import digest, write
from .lathe_record import matches, read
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


def audit_vertices(arm, path, row):
    proof = read(path)
    binding, shot, route, _, writes = tandem_truth.inputs(arm)
    matches(
        proof,
        {
            "binding": binding,
            "shot": shot,
            "route": route,
            "frames_checked": 96,
            "passed": True,
            "size": list(tandem_truth.SIZE),
            "trim": tandem_truth.TRIM,
            "guard": tandem_truth.GUARD,
        },
    )
    matches(row["clock"], {"receipt": binding["delivery"]})
    for index, frame, rendered in zip(range(1, 97), proof["frames"], writes, strict=True):
        matches(frame, {"frame": index, "rect": rendered["rect"]})
        require(
            frame["meshes"] > 0
            and frame["vertices"] > 0
            and frame["clearance_px"]
            == tandem_truth.coverage(rendered, frame["bounds"], route == "native"),
            "Inconsistent vertex clearance",
        )
    return proof


def study(studio, root, repeat, other, audits):
    controls = studio_record.study(studio)
    rows = [r for v in controls["shots"].values() for r in v["arms"]]
    result = {}
    for shot in studio_run.SHOTS:
        group = controls["shots"][shot]
        first = tandem_record.compare(studio, root, shot, group)
        second = tandem_record.compare(studio, other, shot, group)
        later = alternate(studio, repeat, shot, group)
        prior = next(r for r in group["arms"] if r["route"] == "interval")
        native = audit_vertices(
            studio / f"native-{shot}", audits / f"native-{shot}.json", group["arms"][0]
        )
        proofs = {"native": native}
        for label, folder, row in (("first", root, first), ("second", other, second)):
            proof = audit_vertices(folder / f"tandem-{shot}", audits / f"{label}-{shot}.json", row)
            tandem_truth.compare(native, proof)
            proofs[label] = proof
        rows.extend([first, second, later])
        arms = [first, second, prior, later]
        ratios = pair(*arms) if all(r["quality"]["passed"] for r in arms) else None
        result[shot] = {
            "first": first,
            "second": second,
            "studio": prior,
            "studio_repeat": later,
            "studio_over_tandem": ratios,
            "independent_reopen": proofs,
        }
        print(shot, ratios, flush=True)
    studio_record.check_independent(rows)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("studio", "root", "repeat", "other", "audits", "output"):
        parser.add_argument(k, type=Path)
    a = parser.parse_args()
    evidence = study(a.studio, a.root, a.repeat, a.other, a.audits)
    write(a.output, evidence)
    raise SystemExit(int(any(v["studio_over_tandem"] is None for v in evidence.values())))
