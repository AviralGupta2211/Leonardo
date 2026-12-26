"""Build a local, read-only still comparison with python -m experiments.continuation_view."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
from statistics import fmean
from urllib.parse import quote

from PIL import Image

from . import continuation_bench as bench
from . import continuation_ladder as ladder
from . import continuation_quality as quality
from . import continuation_score as scoring
from . import continuation_verify as verify
from .continuation_run import DEPTHS
from .lathe_record import read
from .lathe_schema import require, unique

SIZE = (1920, 1080)
BLOCK = 16
COUNT = 8160
ZOOMS = (1, 5, 15)
CONTROLS = (101, 211)
SCREEN = ("full", "shallow", "extra", "uniform", "adaptive", "tiered")
LADDER = ("full4", "full8", "full16", "deep4", "deep8", "deep16")
STAGES = ladder.STAGES


def _number(value):
    require(type(value) in (int, float) and math.isfinite(value), "Invalid measurement")
    return value


def _same_json(left, right):
    """Ignore object key order but distinguish booleans from numeric zero and one."""
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(
        right, sort_keys=True, allow_nan=False
    )


def _count(value):
    require(type(value) is int and 0 <= value <= COUNT, "Invalid block count")
    return value


def _index(rows, fields, expected):
    """Reject duplicates as well as missing cells, regardless of report ordering."""
    result = {}
    for row in rows:
        key = tuple(row[k] for k in fields)
        require(all(type(v) in (int, str) for v in key), f"Invalid keys for {fields}")
        require(key in expected and key not in result, f"Unexpected or duplicate {fields}")
        result[key] = row
    require(result.keys() == expected, f"Incomplete grid for {fields}")
    return result


def _windows(box):
    """Map half-open raster edges directly. The last block row is only eight pixels tall."""
    if box is None:
        return [[0, 0, *SIZE]]
    x, y, right, bottom = box
    width, height = SIZE
    require(
        all(type(n) is int for n in box)
        and 0 <= x < width
        and 0 <= y < height
        and x % BLOCK == y % BLOCK == 0
        and right == min(x + BLOCK, width)
        and bottom == min(y + BLOCK, height),
        "Invalid recurrent block",
    )
    windows = []
    for zoom in ZOOMS:
        w, h = width // zoom, height // zoom
        left = max(0, min((x + right - w) // 2, width - w))
        top = max(0, min((y + bottom - h) // 2, height - h))
        windows.append([left, top, w, h])
    return windows


def _asset(parent, root, path, frame, pin):
    """Only emit URL-encoded relative paths to verified files inside the intended tree."""
    name = f"frame_{frame:04d}.png"
    require(
        path.name == name
        and path.is_relative_to(root)
        and path.resolve() == path
        and path.is_file(),
        f"Missing or unsafe asset {name}",
    )
    with path.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == pin, f"SHA mismatch in {name}")
        stream.seek(0)
        with Image.open(stream, formats=["PNG"]) as image:
            require(image.size == SIZE, f"Expected 1920 × 1080 in {name}")
    return quote(Path(os.path.relpath(path, parent)).as_posix(), safe="/")


def _metrics(row):
    values = {key: row[field] for key, field in scoring.FIELDS.items()}
    for key, value in values.items():
        if key != "max_temporal_mae":
            _number(value)
    gates = scoring._gates(values)
    require(all(row["gates"][k] is v for k, v in gates.items()), "Incorrect spatial gates")
    return {**values, "gates": gates, "peak_rgb8": _number(row["peak_rgb8"])}


def _check_screen(timing):
    """Rebuild both clocks from every batch, dropping the first frame of each job only once."""
    groups = {arm: [] for arm in SCREEN}
    for run in timing["runs"]:
        cost = bench.costs(run["receipt"])
        require(_same_json(cost, run["cost"]), "Stale screen batch cost")
        groups[run["run_id"].rsplit("-", 1)[1]].append(cost)
    require(set(timing["summary"]) == set(groups), "Unexpected screen timing summary")
    for arm, costs in groups.items():
        count = len(costs) * len(bench.frames(bench.SELECTED))
        expected = {
            "frame_count": count,
            "batch_wall_per_frame_s": math.fsum(c["batch_wall_s"] for c in costs) / count,
            "post_first_per_frame_s": {
                k: fmean(c["post_first_mean"][k] for c in costs) for k in bench.SPANS
            },
            "all_per_frame_s": {
                k: math.fsum(c["all_frames"][k] for c in costs) / count for k in bench.SPANS
            },
        }
        require(
            _same_json(timing["summary"][arm], expected), f"Stale screen timing summary for {arm}"
        )


def _run_id(arm, shot, seed):
    prefix = f"{seed}-{shot}"
    if arm == "full4":
        return f"{prefix}-full"
    return f"{prefix}-{arm}" if arm in SCREEN else f"ladder-{prefix}-{arm}"


def _check_ladder(depth, runs):
    """Compare the same three frame numbers, including frame one, even in nine-frame jobs."""

    def stages_at(tag, frame):
        _, writes = runs[tag]
        worker = writes[frame,]["worker"]
        return {k: worker[k] for k in STAGES}

    require(set(depth["summary"]) == set(LADDER), "Unexpected ladder timing summary")
    require(set(depth["results"]) == set(LADDER), "Unexpected ladder results")
    expected_poses = {(shot, frame) for shot in ladder.SHOTS for frame in ladder.FRAMES}
    seeds = {(seed,) for seed in ladder.SEEDS}
    for arm in LADDER:
        rows = []
        poses = _index(depth["results"][arm], ("shot", "frame"), expected_poses)
        for (shot, frame), pose in poses.items():
            for row in _index(pose["seeds"], ("seed",), seeds).values():
                tag = _run_id(arm, shot, row["seed"])
                base = _run_id("full4", shot, row["seed"])
                require(row["run_id"] == tag, f"Wrong run for {tag}")
                stages = stages_at(tag, frame)
                control = stages_at(base, frame)
                delta = {k: stages[k] - control[k] for k in STAGES}
                require(
                    _same_json(row["gpu_stages"], stages)
                    and _same_json(row["gpu_delta_vs_full4"], delta),
                    f"Mismatched ladder stages for {tag} frame {frame}",
                )
                rows.append(row)
        for field in ("gpu_stages", "gpu_delta_vs_full4"):
            expected = {k: fmean(row[field][k] for row in rows) for k in STAGES}
            require(
                _same_json(depth["summary"][arm][f"mean_{field}"], expected),
                f"Stale ladder timing summary for {arm}",
            )


def _receipt_order(value, template):
    """Restore the writer's field order after ladder.json sorted the embedded objects."""
    if isinstance(template, dict):
        require(isinstance(value, dict) and value.keys() == template.keys(), "Wrong receipt fields")
        return {k: _receipt_order(value[k], v) for k, v in template.items()}
    if isinstance(template, list):
        # The ladder has fewer frames. Keep every value and its position from the ladder.
        require(isinstance(value, list) and template, "Invalid receipt array")
        return [_receipt_order(item, template[0]) for item in value]
    return value


def _bind_receipt(parent, tag, record, template):
    receipt = record["receipt"]
    if parent is None:
        # Offline public evidence has no result.json files. Recreate halo_run.write's bytes.
        ordered = receipt if template is None else _receipt_order(receipt, template)
        raw = (json.dumps(ordered, allow_nan=False, indent=2) + "\n").encode()
    else:
        path = parent / tag / "result.json"
        require(
            not path.parent.is_symlink() and not path.is_symlink() and path.is_file(),
            f"Missing or unsafe receipt for {tag}",
        )
        raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == record.get("sha256"), f"Bad receipt SHA for {tag}")
    if parent is not None:
        retained = json.loads(raw, object_pairs_hook=unique)
        require(_same_json(receipt, retained), f"Embedded receipt mismatch for {tag}")


def _timed_runs(timing, depth, *, parent=None):
    """Validate all receipt frames before publishing any of the three visible poses."""
    screen = dict(bench.plan())
    shared = {key: spec for key, spec in screen.items() if key.endswith("-full")}
    runs = {}
    for report, plan in ((timing, screen), (depth, {**shared, **dict(ladder.plan())})):
        records = _index(report["runs"], ("run_id",), {(key,) for key in plan})
        for tag, spec in plan.items():
            record = records[tag,]
            receipt = record["receipt"]
            bench.settings_valid(receipt, spec)
            require(
                type(receipt["mode"]) is int and receipt["mode"] == DEPTHS[spec["policy"]],
                "Wrong continuation depth",
            )
            writes = _index(receipt["writes"], ("frame",), {(f,) for f in receipt["frames"]})
            require(
                [w["frame"] for w in receipt["writes"]] == receipt["frames"],
                "Wrong timing frame order",
            )
            verify.check_costs(receipt)
            template = None
            if parent is None and report is depth:
                template = runs[_run_id("full4", spec["name"], spec["seed"])][0]
            _bind_receipt(parent, tag, record, template)
            if tag in runs:
                require(_same_json(runs[tag][0], receipt), "Mismatched full4 baseline")
            else:
                runs[tag] = receipt, writes
    _check_screen(timing)
    _check_ladder(depth, runs)
    return runs


def _sample(parent, row, runs, run_id, frame):
    # Run names come from the study plans, never from an arbitrary path in a report.
    require(row["run_id"] == run_id, f"Wrong run for {run_id}")
    receipt, writes = runs[run_id]
    write = writes[frame,]
    require(write["sha256"] == row["sha256"], "Quality and timing disagree on frame SHA")
    path = parent / run_id / f"frame_{frame:04d}.png"
    src = _asset(parent, parent, path, frame, row["sha256"])
    box, worst = row["worst_recurrent_xyxy"], row["worst_recurrent_ssim"]
    count = _count(row["recurrent"])
    require(
        (count == 0 and box is None and worst is None)
        or (count > 0 and box is not None and _number(worst) < scoring.LIMITS["min_block_ssim"]),
        "Inconsistent worst recurrent block",
    )
    settings = ("policy", "samples", "mode", "probability", "coin_seed", "stratum", "capture")
    return {
        "src": src,
        "box": box,
        "windows": _windows(box),
        "worst": worst,
        "count": count,
        "a": _metrics(row["a"]),
        "b": _metrics(row["b"]),
        "settings": {key: receipt[key] for key in settings},
        "stages": [_number(write["worker"][k]) for k in STAGES],
        "signed": _number(row["signed_mse"]),
        "wins": _count(row["vs_full"]["wins"]),
        "losses": _count(row["vs_full"]["losses"]),
    }


def _read(parent, name):
    path = parent / f"{name}.json"
    require(not path.is_symlink(), f"Unexpected link for {name}.json")
    doc = read(path)
    require(
        doc["schema"] == f"continuation-{name}/1"
        and doc["speed_credit"] is False
        and doc["includes_final_delivery"] is False,
        f"Unexpected {name} report or delivery status",
    )
    if name != "timing":
        cfg = doc["settings"]
        require(
            doc["protocol_passed"] is None
            and cfg["thresholds"] == scoring.LIMITS
            and cfg["size"] == list(SIZE)
            and cfg["blocks_per_frame"] == COUNT
            and cfg["seeds"] == list(ladder.SEEDS)
            and cfg.get("reference_frames", cfg["frames"]) == list(ladder.FRAMES)
            and cfg.get("block_side", BLOCK) == BLOCK
            and cfg["reference_seeds"] == list(CONTROLS),
            f"Unexpected {name} protocol",
        )
    return doc


def manifest(parent: Path, output: Path) -> dict:
    parent, output = parent.resolve(), output.resolve()
    main, timing, depth = (_read(parent, key) for key in ("quality", "timing", "ladder"))
    runs = _timed_runs(timing, depth, parent=parent)
    poses = {(shot, frame) for shot in ladder.SHOTS for frame in ladder.FRAMES}
    seeds = {(seed,) for seed in ladder.SEEDS}
    controls = _index(main["controls"], ("shot", "frame"), poses)
    require(controls == _index(depth["controls"], ("shot", "frame"), poses), "Controls differ")
    cases = {}
    for (shot, frame), control in controls.items():
        refs = quality.references(output, shot, frame)
        require(not refs[0].samefile(refs[1]), "Expected two independent controls")
        links = [
            _asset(parent, output, path, frame, pin)
            for path, pin in zip(refs, control["sha256"], strict=True)
        ]
        qualified = control["references_qualified"]
        ab = _metrics(control["ab"])
        require(qualified is (False not in ab["gates"].values()), "Wrong control qualification")
        for seed in ladder.SEEDS:
            cases[f"{shot}-{frame}-{seed}"] = {
                "refs": links,
                "ab": ab,
                "qualified": qualified,
                "disputed": _count(control["disagreement"]),
                "arms": {},
            }

    for report, arms in ((main, SCREEN), (depth, LADDER)):
        require(set(report["results"]) == set(arms), "Unexpected arm grid")
        for arm in arms:
            rows = _index(report["results"][arm], ("shot", "frame"), poses)
            for (shot, frame), pose in rows.items():
                samples = _index(pose["seeds"], ("seed",), seeds)
                for (seed,), row in samples.items():
                    cell = cases[f"{shot}-{frame}-{seed}"]["arms"]
                    key = "full4" if arm == "full" else arm
                    run_id = _run_id(arm, shot, seed)
                    detail = _sample(parent, row, runs, run_id, frame)
                    require(key not in cell or cell[key] == detail, "Mismatched full4 baseline")
                    cell[key] = detail
    for case in cases.values():
        baseline = case["arms"]["full4"]["count"]
        for arm in case["arms"].values():
            retained = baseline - arm["wins"]
            require(
                0 <= retained == arm["count"] - arm["losses"]
                and baseline + arm["losses"] + case["disputed"] <= COUNT,
                "Invalid paired block counts",
            )
    return {"cases": cases, "limits": scoring.LIMITS, "blocks": COUNT}


def render(parent: Path, output: Path) -> str:
    data = json.dumps(manifest(parent, output), allow_nan=False, separators=(",", ":"))
    # JSON in a script element is still parsed by the HTML tokenizer, even for application/json.
    data = data.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    page = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    return page.replace("__STUDY_DATA__", data)


def build(parent: Path, output: Path) -> Path:
    target = parent / "view.html"
    if target.exists() or target.is_symlink():
        raise FileExistsError("view.html already exists. Choose a fresh study directory.")
    page = render(parent, output)
    with target.open("x", encoding="utf-8") as out:
        out.write(page)
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parent", type=Path, help="Directory of the three study reports")
    parser.add_argument("output", type=Path, help="Root containing the Witness controls")
    args = parser.parse_args(argv)
    try:
        build(args.parent, args.output)
    except (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError) as exc:
        parser.error(f"Cannot build view.html: {exc}")
    print("Built view.html")


if __name__ == "__main__":
    main()
