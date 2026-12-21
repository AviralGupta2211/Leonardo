"""Audit fresh Aster deliveries and compare every decoded frame against native."""

import argparse
from pathlib import Path

from . import optical_run, window_record
from .alloy_cycles import digest, write
from .alloy_record import positive
from .lathe_record import durations, matches, read
from .lathe_schema import require

PHASES = ("prep_s", "stage_s", "render_archive_s", "readback_s")


def check_clock(clock, delivery, stage, movie):
    phases = [delivery[k] for k in PHASES]
    positive(*phases, clock["cpu_s"], clock["peak_rss_bytes"], clock["driver_peak_rss_native"])
    durations(phases, clock["wall_s"])
    swap = clock["swap_before"], clock["swap_after"]
    require(
        swap == (None, None) or all(isinstance(v, str) and v.strip() for v in swap),
        "Incomplete swap readings",
    )
    durations([stage["wall_s"]], delivery["stage_s"])
    durations([movie["wall_s"]], delivery["render_archive_s"])
    build, audit, render = stage["worker"], stage["audit"], movie["worker"]
    for process in (build, audit, render):
        positive(process["wall_s"], process["cpu_s"], process["peak_rss_bytes"])
        require(process["peak_rss_bytes"] <= clock["peak_rss_bytes"], "Worker exceeds peak RSS")
    positive(stage["driver_cpu_s"], movie["plan_s"])
    durations([build["wall_s"], audit["wall_s"]], stage["wall_s"])
    window_record.costs(movie)
    # Still reads and encoder input overlap rendering. Only CPU is additive
    # across children. Window already accounts for its renderer and codec tools.
    durations([movie["plan_s"], *(r["seconds"] for r in movie["writes"])], render["wall_s"])
    durations([r[k] for r in movie["writes"] for k in ("read_s", "finish_s")], render["wall_s"])
    durations([render["cpu_s"]], movie["children_cpu_s"])
    durations(
        [
            stage["driver_cpu_s"],
            build["cpu_s"],
            audit["cpu_s"],
            movie["driver_cpu_s"],
            movie["children_cpu_s"],
        ],
        clock["cpu_s"],
    )


def inspect(root, shot, route):
    require(not root.is_symlink(), "Linked delivery directory")
    clock = read(root / "clock.json")
    path = root / "delivery.json"
    matches(clock, {"receipt": digest(path)})
    delivery = read(path)
    stage, movie = optical_run.checked(root, shot, route)
    matches(delivery, optical_run.bindings(root, shot, route))
    matches(delivery, {"project": stage["derived"], "movie": movie["sink"]["movie_sha256"]})
    matches(movie["job"], {"build_sha256": delivery["stage_receipt"]})
    check_clock(clock, delivery, stage, movie)
    matches(clock, {"receipt": digest(path)})
    return {
        **delivery,
        "clock": clock,
        "startup_receipt_exit_s": clock["wall_s"] - sum(delivery[k] for k in PHASES),
        "stage": stage,
        "window": movie,
        "render_write_s": sum(r["seconds"] for r in movie["writes"]),
    }


def check_independent(rows):
    """The recipe is shared within a shot. Each arm must own a fresh project."""
    seen = set()
    for row in rows:
        keys = [
            row["project"],
            row["stage_receipt"],
            row["movie_receipt"],
            row["clock"]["receipt"],
            row["stage"]["audit_sha256"],
        ]
        for section in ("stage", "window"):
            keys.extend(row[section][k] for k in ("job_sha256", "worker_sha256"))
        # The reopening worker deliberately reproduces the build worker byte for byte.
        require(seen.isdisjoint(keys), f"Reused artifact in {row['route']}-{row['shot']}")
        seen.update(keys)


def compare_shot(root, shot, routes):
    rows = [inspect(root / f"{route}-{shot}", shot, route) for route in routes]
    check_independent(rows)
    reference = rows[0]
    native = reference["window"]
    for row in rows[1:]:
        route, movie = row["route"], row["window"]
        matches(row["stage"], {"inventory": reference["stage"]["inventory"]})
        matches(movie, {"settings": native["settings"]})
        row.update(
            window_record.compare(
                window_record.verified(root / f"native-{shot}" / "movie", native),
                window_record.verified(root / f"{route}-{shot}" / "movie", movie),
                True,
            )
        )
        row["speedup_vs_native"] = reference["clock"]["wall_s"] / row["clock"]["wall_s"]
        print(shot, route, row["clock"]["wall_s"], row["quality"]["defects"], flush=True)
    return {"recipe": read(root / f"native-{shot}" / "stage/recipe.json"), "arms": rows}


def study(root, routes=optical_run.ROUTES):
    require(
        len(routes) == len(set(routes)) >= 2
        and "native" in routes
        and set(routes) <= set(optical_run.ROUTES),
        "Require native and distinct candidates",
    )
    routes = [r for r in optical_run.ROUTES if r in routes]
    shots = {shot: compare_shot(root, shot, routes) for shot in optical_run.SHOTS}
    arms = [arm for data in shots.values() for arm in data["arms"]]
    check_independent(arms)
    # Decoding and scoring can be long. Replay all receipt and file checks,
    # including the first pair, before publishing any results.
    for arm in arms:
        route, shot = arm["route"], arm["shot"]
        matches(arm, inspect(root / f"{route}-{shot}", shot, route))
    totals = {}
    for route in routes:
        selected = [a for a in arms if a["route"] == route]
        wall = sum(a["clock"]["wall_s"] for a in selected)
        totals[route] = {
            "wall_s": wall,
            "by_shot_s": {a["shot"]: a["clock"]["wall_s"] for a in selected},
            "phases_s": {
                key: sum(a[key] for a in selected) for key in (*PHASES, "startup_receipt_exit_s")
            },
            "film_fraction": {a["shot"]: a["window"]["fraction"] for a in selected},
            "speedup_vs_native": totals["native"]["wall_s"] / wall if route != "native" else 1,
            "quality_passed": all(a["quality"]["passed"] for a in selected)
            if route != "native"
            else None,
        }
    return {
        "scope": "Fresh interpreter through Aster construction, reopen and verified movie exit",
        "routes": totals,
        "shots": shots,
        "passed": all(totals[r]["quality_passed"] for r in routes[1:]),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--routes", nargs="+", choices=optical_run.ROUTES, default=optical_run.ROUTES
    )
    args = parser.parse_args(argv)
    if args.output.exists() or args.output.is_symlink():
        raise FileExistsError(args.output)
    result = study(args.root, args.routes)
    write(args.output, result)
    return int(not result["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
