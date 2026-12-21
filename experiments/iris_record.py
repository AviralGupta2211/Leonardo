"""Recheck an independent Aster project and matched full-film and selective takes."""

import argparse
from pathlib import Path

from . import iris_model, iris_run, iris_stage, window_record
from .halo_run import digest, write
from .lathe_record import matches, read
from .lathe_schema import require


def shot(root, name, movie):
    stage = root / "stage"
    project = iris_run.check(stage, name)
    recipe = read(stage / "recipe.json")
    prefix = "film" if movie else "pilot"
    full = root / f"{prefix}-native"
    control, native = window_record.audit(stage, full, name, "native", movie)
    poses = [r["pose"] for r in control["writes"]]
    for row in control["writes"]:
        frame = row["frame"]
        iris_stage.witness(frame, iris_model.pose(recipe, frame), row["pose"])
    rows = [native]
    bounds = None
    for mode in ("interval", "fixed") if movie else ("interval",):
        dest = root / f"{prefix}-{mode}"
        data, row = window_record.audit(stage, dest, name, mode, movie)
        matches(data, {"settings": control["settings"]})
        projected = read(dest / "plan.json")["bounds"]
        if bounds is None:
            bounds = projected
        require(projected == bounds, "Mismatched support")
        row.update(
            window_record.compare(
                window_record.verified(full, control),
                window_record.verified(dest, data),
                movie,
            )
        )
        rows.append(row)
        print(name, mode, row["wall_s"], row.get("quality", {}).get("defects"), flush=True)
    for record in rows:
        path = root / f"{prefix}-{record['job']['mode']}" / "result.json"
        require(digest(path) == record["receipt_sha256"], "Changed arm receipt")
    require(iris_run.check(stage, name) == project, "Changed project")
    return {
        "recipe": recipe,
        "stage": project,
        "settings": control["settings"],
        "poses": poses,
        "bounds": bounds,
        "arms": rows,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--full", action="store_true")
    args = p.parse_args(argv)
    results = {n: shot(args.root / n, n, args.full) for n in ("original", "edit")}
    write(args.output, results)
    if not args.full:
        return 0
    # The native arm is the reference and has no quality score.
    comparisons = (arm for result in results.values() for arm in result["arms"][1:])
    return int(any(not arm["quality"]["passed"] for arm in comparisons))


if __name__ == "__main__":
    raise SystemExit(main())
