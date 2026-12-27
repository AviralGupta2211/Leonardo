"""Time every way to the same film, one after the other on a machine that does nothing else.

    python evidence/219-moving-edit/bench.py output/bench            three paired rounds at 1920 x 822
    python evidence/219-moving-edit/bench.py output/bench --rounds 1 --height 206

Four ways, each from the direction to a film that is checked by its own tool, including the independent judge on every run:

    clean    everything from an empty folder, with the plain drawing and polish.py
    pieces   the takes are drawn again if the scene changed, polish.py keeps whole pieces
    reuse    the same, and --reuse keeps finished pictures too: issue 217, the best way that was right before
    parts    layers that are kept, and --parts

All four are given the same directions, cameras, size and quality. The first three give the same coded film. `parts`
codes it in short parts, so its coded pictures are held against its own rebuild from nothing, and its
pictures before coding against the plain way in study.py. Empty-store reference costs are recorded separately. The order of the ways turns with every round.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODULES = [str(HERE), str(HERE.parents[1] / "previs/finish")]
sys.path[:0] = MODULES
import scene
from judge import judge

WAYS = ("clean", "pieces", "reuse", "parts")
EDITS = {"first film": ({}, 0), "cut +3": ({}, 3), "undo": ({}, 0), "contact +3": ({"part__contact": 111}, 0),
         "another wheel behind the hand": ({"swap": {"at": 84, "teeth": 31, "spokes": 5}}, 0)}
# One step of a way, run in a program of its own, as a person would.
STEP = """
import sys, json; sys.path[:0] = {path!r}
from pathlib import Path
import build, scene, study, polish, parts
if __name__ == '__main__':
    way, folder, given, by, size, crf, draw = {args!r}
    folder = Path(folder)
    if way == 'parts':
        build.build_kept(folder / 'shot', given, folder / 'layers', tuple(size), crf, study.JOBS, refresh=True)
    elif draw:
        build.build(folder / 'shot', given, tuple(size), crf, study.JOBS, refresh=True)
    else:
        build.describe(folder / 'shot', given, tuple(size), crf, '.mp4', refresh=True)
    study.direct(folder / 'shot', by, 0.0)
    given = (folder / 'shot/plan.json', folder / 'shot', folder / 'film')
    if way == 'parts':
        parts.make(*given, jobs=study.JOBS, wav=True)
    else:
        polish.polish(*given, jobs=study.JOBS, wav=True, keep=way == 'reuse')
"""


DARWIN = platform.system() == "Darwin"


def memory(pid: int) -> int | None:
    """Sample the driver and descendants. macOS has RSS, not Linux proportional shares."""
    text = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,rss="], capture_output=True, text=True, check=True).stdout
    rows = [tuple(map(int, line.split())) for line in text.splitlines()]
    family, grew = {pid}, True
    while grew:
        more = {p for p, parent, _ in rows if parent in family} - family
        family |= more
        grew = bool(more)
    if DARWIN:
        return sum(rss for p, _, rss in rows if p in family) * 1024 or None
    total = 0
    for one in family:
        try:
            line = next(x for x in Path(f"/proc/{one}/smaps_rollup").read_text().splitlines() if x.startswith("Pss:"))
            total += int(line.split()[1]) * 1024
        except (OSError, StopIteration):
            if Path(f"/proc/{one}").exists():
                return None  # permissions or missing PSS for a live descendant
            # A short-lived process exited between ps and the read.
    return total or None


def run(way: str, folder: Path, given: dict, by: int, size: tuple, crf: int, draw: bool) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / "step.py"
    script.write_text(STEP.format(path=MODULES, args=(way, str(folder), given, by, size, crf, draw)))
    # Only in this benchmark's private scratch folder. A warm edit keeps reuse.json
    # and all cache entries, but must produce its own counters.
    counters = folder / "film/report.json"
    counters.unlink(missing_ok=True)
    subprocess.run([sys.executable, str(script)], stdout=subprocess.DEVNULL, check=True)
    out = {}
    report = json.loads(counters.read_text("utf-8")).get("reuse")
    if way in ("reuse", "parts") and not report:
        raise ValueError("missing work counts")
    if report:
        out |= {"pictures_made": report["pictures"]["made"], "sounds_made": report["sound"]["made"]}
        out |= {"pictures_coded": report["coded_again"]} if way == "parts" else {}
    return out


def disk(folder: Path) -> dict:
    """What lies there for the next edit. The film and its reports are not counted."""
    def size(path: Path) -> int:
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    return {name: size(folder / name) for name in ("shot", "layers", "film/pieces", "film/parts", "film/kept")
            if (folder / name).exists()}


def middle(values: list[float]) -> dict:
    return {"median": round(statistics.median(values), 1), "range": [round(min(values), 1), round(max(values), 1)]}


def film(folder: Path) -> tuple[Path, Path]:
    return folder / "film/film.mp4", folder / "film/sound.wav"


def hashes(folder: Path) -> dict:
    return {item.name: hashlib.sha256(item.read_bytes()).hexdigest() for item in film(folder)}


def measure(way: str, folder: Path, given: dict, by: int, size: tuple, draw: bool, reference: Path,
            active: dict) -> dict:
    done, samples = threading.Event(), []

    def watch() -> None:
        while not done.wait(0.4):
            try:
                sample = memory(os.getpid())
            except (OSError, subprocess.SubprocessError):
                return
            if sample is not None:
                samples.append(sample)

    watcher = threading.Thread(target=watch)
    watcher.start()
    try:
        began = time.perf_counter()
        work = run(way, folder, given, by, size, 16, draw)
        edited = time.perf_counter()
        active["stage"] = "judge"
        check = judge(film(reference), film(folder), scene.FRAMES, given["part"]["contact"] * 2000)
        end = time.perf_counter()
    finally:
        done.set()
        watcher.join()
    active["stage"] = "accounting"
    return {**work, "seconds": end - began, "editor_seconds": edited - began,
            "judge_seconds": end - edited, "memory": max(samples, default=None),
            "verification": check, "disk": disk(folder)}


def summary(rows: list[dict]) -> dict:
    ways = {way: [r for r in rows if r["way"] == way] for way in WAYS}
    entry = {}
    for way, runs in ways.items():
        peaks = [r["memory"] for r in runs if r["memory"] is not None]
        entry[way] = {key: middle([r[key] for r in runs])
                      for key in ("seconds", "editor_seconds", "judge_seconds")}
        entry[way]["peak_memory_mb"] = round(max(peaks) / 1e6) if len(peaks) == len(runs) else None
    if all(r["verification"]["right"] for r in rows):
        entry["faster_than_reuse"] = [round(a["seconds"] / b["seconds"], 2)
                                      for a, b in zip(ways["reuse"], ways["parts"], strict=True)]
    return entry


def checkpoint(out: Path, result: dict) -> None:
    """Keep the last complete record if a write is interrupted."""
    pending = out / "result.tmp"
    pending.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    pending.replace(out / "result.json")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--height", type=int, default=822)
    args = parser.parse_args()
    if args.rounds < 1 or args.height < 2 or args.height % 2:
        parser.error("use a positive number of rounds and an even, positive height")
    if args.out.exists():
        parser.error(f"{args.out} exists: choose a new folder")
    args.out.mkdir(parents=True)
    size = (round(args.height * 1920 / 822 / 2) * 2, args.height)
    result = {"machine": {"cpus": os.cpu_count(), "system": platform.system(), "arch": platform.machine(),
                          "python": platform.python_version(),
                          "ffmpeg": subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True,
                                                   check=True).stdout.split()[2]},
              "size": size, "crf": 16, "rounds": args.rounds, "faults": [], "steps_by_hand": 0,
              "seconds_include_judge": True, "memory_method": "summed RSS" if DARWIN else "summed PSS",
              "references": [], "runs": [], "edits": {}, "status": "incomplete"}
    try:
        compare(args.out, result, size)
    except (Exception, KeyboardInterrupt) as error:
        # Keep actionable failure evidence, never an exception message containing local paths.
        fault = {**result.pop("active", {}), "error": type(error).__name__}
        if isinstance(error, subprocess.CalledProcessError):
            fault["exit_code"] = error.returncode
        result["faults"].append(fault)
        result.update(status="failed", edits={})
        checkpoint(args.out, result)
        raise
    del result["active"]
    result["status"] = "rejected" if result["faults"] else "verified"
    checkpoint(args.out, result)
    return 1 if result["faults"] else 0


def compare(out: Path, result: dict, size: tuple) -> None:
    # Freeze both kinds of encoding from empty directories before touching any of the measured stores.
    for name, (changes, by) in EDITS.items():
        for way in ("clean", "parts"):
            result["active"] = {"stage": "reference", "edit": name, "way": way}
            checkpoint(out, result)
            target = out / "references" / name / way
            (target / "film").mkdir(parents=True)
            with tempfile.TemporaryDirectory(dir=out) as scratch:
                began = time.perf_counter()
                run(way, Path(scratch), scene.recipe(**changes), by, size, 16, True)
                seconds = time.perf_counter() - began
                for source, dest in zip(film(Path(scratch)), film(target), strict=True):
                    shutil.copyfile(source, dest)
            result["references"].append({"edit": name, "way": way, "seconds": seconds, "sha256": hashes(target)})
            print(f"Reference {name:30} {way:7} {seconds:6.1f} s", flush=True)

    for turn in range(result["rounds"]):
        with tempfile.TemporaryDirectory(dir=out) as scratch:
            drawn = None
            for name, (changes, by) in EDITS.items():
                given = scene.recipe(**changes)
                for way in WAYS[turn % 4:] + WAYS[:turn % 4]:
                    place = Path(scratch) / (f"clean {name}" if way == "clean" else way)
                    reference = out / "references" / name / ("parts" if way == "parts" else "clean")
                    active = {"stage": "editor", "round": turn + 1, "edit": name, "way": way}
                    result["active"] = active
                    checkpoint(out, result)
                    one = measure(way, place, given, by, size, way == "clean" or drawn != changes, reference, active)
                    result["runs"].append({"round": turn + 1, "edit": name, "way": way, **one})
                    check = one["verification"]
                    if not check["right"]:
                        result["faults"].append({"round": turn + 1, "edit": name, "way": way, "faults": check["faults"]})
                    print(f"{turn + 1} {name:30} {way:7} {one['seconds']:6.1f} s including "
                          f"{one['judge_seconds']:.1f} s judge, right={check['right']}", flush=True)
                drawn = changes

    result["active"] = {"stage": "reference verification"}
    checkpoint(out, result)
    for ref in result["references"]:
        if hashes(out / "references" / ref["edit"] / ref["way"]) != ref["sha256"]:
            raise RuntimeError("a reference changed during the benchmark")
    result["active"] = {"stage": "summary"}
    for name in EDITS:
        result["edits"][name] = summary([r for r in result["runs"] if r["edit"] == name])


if __name__ == "__main__":
    sys.exit(main())
