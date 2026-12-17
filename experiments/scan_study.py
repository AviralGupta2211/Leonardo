"""Measure a new static-scene optical scan against the same Cycles animation."""

import argparse
import subprocess
import time
from pathlib import Path

from leonardo.studio.runtime import cpu, read, write

from .measure_take import measure
from .studio_evidence import collect
from .study import compare_runs

BRIEF = "A horizontal lens shift across a blue teapot and mug in daylight"


def pair(
    out,
    *,
    samples=12,
    frames=96,
    width=1280,
    assets="hybrid",
    device="CPU",
    reverse=False,
    brief=BRIEF,
):
    out.mkdir(parents=True)
    started, start_cpu = time.perf_counter(), cpu()
    options = {
        "assets": assets,
        "device": device,
        "frames": frames,
        "samples": samples,
        "width": width,
    }
    rows = {}
    for method in ["reuse", "full"] if reverse else ["full", "reuse"]:
        print(method, flush=True)
        folder = out / method
        record = measure(folder, brief, extra=("--reuse",) if method == "reuse" else (), **options)
        if record["selected"]:
            try:
                audited = collect(folder)["run"]
                if audited["selected"] != record["selected"]:
                    raise ValueError("Unexpected selection")
                take = folder / record["selected"]
                detail = read(take / "render.json")
                record["sensor"] = detail.get("sensor")
                record["hashes"] = read(take / "checksums.json")
                record["expansion_s"] = read(folder / "report.json")["takes"][0]["expansion_s"]
            except (
                OSError,
                RuntimeError,
                ValueError,
                KeyError,
                TypeError,
                IndexError,
                subprocess.SubprocessError,
            ) as err:
                record.update(status="error", evidence_error=type(err).__name__)
        rows[method] = record
        write(out / f"{method}.json", record)
    start = time.perf_counter()
    comparison = error = None
    if all(r["status"] in {"technical_pass", "unresolved"} for r in rows.values()):
        try:
            comparison = compare_runs(out / "full", out / "reuse", frames, width, variable="reuse")
        except (OSError, RuntimeError, ValueError, KeyError, TypeError) as err:
            error = type(err).__name__
    report = {
        "brief": brief,
        "settings": options,
        "order": list(rows),
        "runs": rows,
        "comparison": comparison,
        "comparison_error": error,
        "comparison_s": time.perf_counter() - start,
        "matched_quality": "inconclusive",
        "total_s": time.perf_counter() - started,
        "cpu_s": cpu() - start_cpu,
    }
    write(out / "pair.json", report)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--samples", type=int, default=12)
    p.add_argument("--frames", type=int, default=96)
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--device", choices=("METAL", "CPU"), default="CPU")
    p.add_argument("--assets", choices=("hybrid", "procedural"), default="hybrid")
    p.add_argument("--reverse", action="store_true")
    p.add_argument("--brief", default=BRIEF)
    result = pair(**vars(p.parse_args()))
    for method, row in result["runs"].items():
        print(method, row["status"], round(row["wall_s"], 3))
    print("Technical comparison", (result["comparison"] or {}).get("protocol_passed"))
    if not result["comparison"]:
        raise SystemExit(2)
    if not result["comparison"]["protocol_passed"] or any(
        r["status"] != "technical_pass" for r in result["runs"].values()
    ):
        raise SystemExit(3)


if __name__ == "__main__":
    main()
