"""Run serial, fresh-process paired trials. See the frozen protocol before using holdouts."""

import argparse
import hashlib
import json
import random
import time
from pathlib import Path

from leonardo.studio.images import compare
from leonardo.studio.language import interpret
from leonardo.studio.runtime import cpu, read, sha, write

from .measure_take import measure
from .take_search import benchmark, choose, fit

REFERENCE = 12
SHOWCASE = (
    "A slow push in on a glazed ceramic mug, brushed metal spoon and linen under moving daylight"
)
TRAINING = {
    "glaze": "Orbit around a blue bowl under moving daylight",
    "vase": "A slow push in toward a white vase under moving daylight",
    "tea": "A teapot in moving daylight, camera pulls back",
}
MODES = ("procedural", "hybrid")


def panel(briefs, assets, samples, seed):
    """Balance first positions. Seeding fixes order independently of measurements."""
    rng = random.Random(seed)
    pairs = [(key, mode) for key in briefs for mode in assets]
    rng.shuffle(pairs)
    order = list(samples)
    rng.shuffle(order)
    for i, (key, mode) in enumerate(pairs):
        n = i % len(order)
        yield key, mode, order[n:] + order[:n]


def identifier(brief):
    return hashlib.sha256(brief.encode()).hexdigest()


def compare_runs(a, b, frames, width, *, variable="samples"):
    ar, br = read(a / "report.json"), read(b / "report.json")
    first, second = a / ar["selected"], b / br["selected"]
    if ar["plan"] != br["plan"]:
        raise ValueError("Mismatched plans")

    def context(take):
        settings = read(take / "settings.json")
        settings.setdefault("reuse", False)
        if variable not in {"samples", "reuse"}:
            raise ValueError("Unknown variable")
        rendered = read(take / "render.json")
        geometry = read(take / "geometry.json")
        actual = (settings.get("samples"), rendered.get("samples"), geometry.get("render_samples"))
        if (
            any(type(x) is not int or x < 1 for x in actual)
            or len(set(actual)) != 1
            or geometry.get("passed") is not True
            or geometry.get("resolution") != [width, width * 9 // 16]
            or geometry.get("frame_end") != frames
            or geometry.get("engine") != rendered.get("engine")
            or geometry.get("version") != rendered.get("version")
            or bool(rendered.get("sensor")) != settings.get("reuse")
        ):
            raise ValueError("Mismatched render, observation or sample count")
        value = settings.pop(variable, None)
        if (variable == "samples" and (type(value) is not int or value < 1)) or (
            variable == "reuse" and type(value) is not bool
        ):
            raise ValueError("Invalid trial setting")
        if settings.get("width") != width or settings.get("frames") != frames:
            raise ValueError("Mismatched resolution or duration")
        return settings, {k: rendered[k] for k in ("engine", "version", "device", "assets")}

    first_value = read(first / "settings.json").get(variable, False)
    second_value = read(second / "settings.json").get(variable, False)
    if (
        first_value == second_value
        or context(first) != context(second)
        or (variable == "reuse" and (first_value is not False or second_value is not True))
    ):
        raise ValueError("Mismatched device, settings or resources")
    return compare(first / "frames", second / "frames", frames, (width, width * 9 // 16))


def experiment(
    out,
    briefs,
    *,
    width,
    frames,
    device,
    assets=MODES,
    seed=41,
    candidates=(4, 8),
    model=None,
    repairs=0,
    run=measure,
    evaluation=False,
    directed=False,
):
    if not briefs or len({identifier(b) for b in briefs.values()}) != len(briefs):
        raise ValueError("Expected distinct briefs")
    if any(not key.isascii() or not key.isalnum() for key in briefs):
        raise ValueError("Use simple identifiers for these trials")
    if (
        not candidates
        or len(set(candidates)) != len(candidates)
        or any(type(c) is not int or not 1 <= c < REFERENCE for c in candidates)
    ):
        raise ValueError("Use unique candidates below the reference")
    if not assets or set(assets) - set(MODES) or len(set(assets)) != len(assets):
        raise ValueError("Invalid asset modes")
    out.mkdir(parents=True)
    start, process = time.perf_counter(), cpu()
    manifest = {
        "width": width,
        "frames": frames,
        "briefs": briefs,
        "device": device,
        "assets": list(assets),
        "seed": seed,
        "planner": "directed" if directed else "strict",
        "reference": REFERENCE,
        "repairs": repairs,
        "candidates": list(candidates),
        "model": model,
        "type": "evaluation" if model is not None or evaluation else "pilot",
    }
    write(out / "inputs.json", manifest)
    if directed:
        from leonardo.studio.intent import parse

        def planner(brief):
            return parse(brief, strict=True)
    else:
        planner = interpret
    jobs = []
    paired = 0
    for key, mode, order in panel(briefs, assets, [REFERENCE, *candidates], seed):
        brief = briefs[key]
        request = {"scene": key, "assets": mode, "reference": REFERENCE}
        before = time.perf_counter()
        try:
            plan = planner(brief)
        except ValueError as err:
            jobs.append(
                {
                    **request,
                    "status": "unsupported",
                    "reason": str(err),
                    "planning_s": time.perf_counter() - before,
                    "attempts": [],
                }
            )
            write(out / f"{key}-{mode}.json", jobs[-1])
            continue
        request.update(family=plan["family"], moving_light=plan["moving_light"])
        if model is not None:
            selected = choose(model, request)
            if selected not in order:
                raise ValueError("Unregistered schedule")
            order = [REFERENCE]
            if selected != REFERENCE:
                order = [REFERENCE, selected] if paired % 2 == 0 else [selected, REFERENCE]
                paired += 1
        job = {
            **request,
            "planning_s": time.perf_counter() - before,
            "attempts": [],
            "status": "pending",
            "matched_quality": "inconclusive",
        }
        folders = {}
        for samples in order:
            name = f"{key}-{mode}-{samples}"
            print(name, flush=True)
            folder = folders[samples] = out / name
            record = run(
                folder,
                brief,
                assets=mode,
                device=device,
                frames=frames,
                width=width,
                samples=samples,
                repairs=repairs,
                **({"extra": ("--directed",)} if directed else {}),
            )
            attempt = {"samples": samples, "run": record, "folder": name}
            if record["status"] in {"technical_pass", "unresolved"}:
                try:
                    selected = read(folder / "report.json")["selected"]
                    saved = read(folder / selected / "settings.json")
                    measured = record["settings"]
                    if any(
                        type(v) is not int or v != samples
                        for v in (saved["samples"], measured["samples"])
                    ):
                        raise ValueError("Actual samples differ from request")
                    attempt["observed_samples"] = saved["samples"]
                except (TypeError, KeyError, ValueError, OSError) as exc:
                    record.update(status="error", measurement_error=type(exc).__name__)
            job["attempts"].append(attempt)
            write(out / f"{name}.json", attempt)
        reference = next(t for t in job["attempts"] if t["samples"] == REFERENCE)
        job["status"] = "reference_only" if len(order) == 1 else "measured"
        if reference["run"]["status"] != "technical_pass":
            job["status"] = "reference_failed"
        for item in job["attempts"]:
            if item is reference:
                continue
            if item["run"]["status"] not in ("technical_pass", "unresolved") or reference["run"][
                "status"
            ] not in ("technical_pass", "unresolved"):
                continue
            check = time.perf_counter()
            try:
                item["metrics"] = compare_runs(
                    folders[REFERENCE], folders[item["samples"]], frames, width
                )
            except (OSError, RuntimeError, ValueError, KeyError) as err:
                item["comparison_error"] = type(err).__name__
            item["comparison_s"] = time.perf_counter() - check
        jobs.append(job)
        write(out / f"{key}-{mode}.json", job)
    report = {
        "type": manifest["type"],
        "input_sha256": sha(out / "inputs.json"),
        "jobs": jobs,
        "total_s": time.perf_counter() - start,
        "cpu_s": cpu() - process,
        "completed": sum(
            t["run"]["status"] == "technical_pass" for j in jobs for t in j["attempts"]
        ),
        "unsupported": sum(j["status"] == "unsupported" for j in jobs),
    }
    write(out / "summary.json", report)
    return report


def train(report):
    if any(j["status"] != "measured" for j in report["jobs"]):
        raise ValueError("Incomplete reference panel")
    if report.get("type") != "pilot":
        raise ValueError("Training accepts only labelled development pilots")
    rows = []
    for j in report["jobs"]:
        for attempt in j["attempts"]:
            if attempt["run"]["status"] in {"technical_pass", "unresolved"}:
                measured = (attempt["run"].get("settings") or {}).get("samples")
                if any(
                    type(v) is not int or v != attempt["samples"]
                    for v in (measured, attempt.get("observed_samples"))
                ):
                    raise ValueError("Unverified trial sample count")
            rows.append(
                {
                    **{
                        key: j[key]
                        for key in ("family", "assets", "scene", "reference", "moving_light")
                    },
                    "samples": attempt["samples"],
                    "wall_s": attempt["run"]["wall_s"],
                    "passed": attempt["run"]["status"] == "technical_pass",
                    "metrics": attempt.get("metrics"),
                    "physics": attempt["run"].get("physics"),
                }
            )
    for row in rows:
        if (
            row["samples"] != row["reference"]
            and row["metrics"]
            and "protocol_passed" not in row["metrics"]
        ):
            raise ValueError("Missing block-level measurements")
    return {"model": fit(rows), "cross_validation": benchmark(rows)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--directed", action="store_true")
    p.add_argument("--briefs", type=Path)
    p.add_argument("--width", type=int, default=480)
    p.add_argument("--frames", type=int, default=5)
    p.add_argument("--device", choices=["METAL", "CPU"], default="CPU")
    p.add_argument("--assets", nargs="+", choices=MODES, default=MODES)
    p.add_argument("--samples", nargs="+", type=int, default=[4, 8])
    p.add_argument("--model", type=Path)
    p.add_argument("--repairs", type=int, default=0)
    args = p.parse_args()
    result = experiment(
        args.out,
        read(args.briefs) if args.briefs else TRAINING,
        width=args.width,
        frames=args.frames,
        assets=args.assets,
        candidates=args.samples,
        device=args.device,
        repairs=args.repairs,
        evaluation=bool(args.briefs),
        directed=args.directed,
        model=read(args.model)["model"] if args.model else None,
    )
    if not args.briefs and not args.model:
        before = time.perf_counter()
        evaluation = train(result)
        evaluation["search_s"] = time.perf_counter() - before
        write(args.out / "selection.json", evaluation)
    print(json.dumps({k: v for k, v in result.items() if k != "jobs"}))


if __name__ == "__main__":
    main()
