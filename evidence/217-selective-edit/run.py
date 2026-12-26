"""Make the test shot, edit it, compare every result with a clean rebuild and time each way.

    python evidence/217-selective-edit/run.py output/217              three repeats at 1920 x 822
    python evidence/217-selective-edit/run.py output/217 --quick      one repeat at 640 x 274

Three ways to the same film: `clean` starts from an empty folder, `pieces` is polish.py as it was, with
the pieces of the film before, and `reuse` adds --reuse. Writes result.json and frames.png in the folder.
It exits with 1 if any film differs from its clean rebuild.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np
from compare import compare
from shot import make

POLISH = Path(__file__).resolve().parents[2] / "previs/finish/polish.py"
EDITS = {"cold": {}, "cut +3": {"cut_offset": 3}, "undo": {}, "contact +3": {"contact": 51}}


def family_memory(pid: int) -> int:
    """Resident bytes of a process and all it started. Pages that they share count more than once."""
    text = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,rss="], capture_output=True, text=True, check=True).stdout
    rows = [tuple(map(int, line.split())) for line in text.splitlines()]
    family, grew = {pid}, True
    while grew:
        more = {p for p, parent, _ in rows if parent in family} - family
        family |= more
        grew = bool(more)
    return 1024 * sum(rss for p, _, rss in rows if p in family)


def finish(shot: Path, out: Path, *options: str) -> dict:
    """One film through export and polish.py's own checks: seconds, memory and what was made."""
    began = time.perf_counter()
    with subprocess.Popen([sys.executable, str(POLISH), str(shot / "polish.json"), "--takes", str(shot),
                           "--out", str(out), "--wav", *options], stdout=subprocess.DEVNULL) as process:
        top, done = [0], threading.Event()

        def watch() -> None:
            while not done.wait(0.25):
                top[0] = max(top[0], family_memory(process.pid))

        watcher = threading.Thread(target=watch)
        watcher.start()
        code = process.wait()
        seconds = time.perf_counter() - began
        done.set()
        watcher.join()
    if code:
        raise RuntimeError(f"polish.py failed on {shot}")
    report = json.loads((out / "report.json").read_text("utf-8"))
    return {"seconds": seconds, "memory": top[0], **({"reuse": report["reuse"]} if "reuse" in report else {})}


def folder_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def middle(values: list[float], digits: int = 1) -> dict:
    return {"median": round(statistics.median(values), digits),
            "range": [round(min(values), digits), round(max(values), digits)]}


def sheet(before: Path, after: Path, target: Path) -> None:
    """Pictures around both cuts, before and after. A red line marks the ones that were made."""
    numbers, rows = [47, 48, 49, 50, 51, 71, 72, 73, 74, 75], []
    for film in (before, after):
        reader, tiles = cv2.VideoCapture(str(film)), []
        for n in range(96):
            _, picture = reader.read()
            if n in numbers:
                small = cv2.resize(picture, (288, 124), interpolation=cv2.INTER_AREA)
                cv2.putText(small, str(n), (8, 116), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
                if film is after and (48 <= n <= 50 or 72 <= n <= 74):
                    small[:5] = (40, 40, 230)
                tiles.append(np.pad(small, ((2, 2), (2, 2), (0, 0))))
        rows += [np.hstack(tiles[:5]), np.hstack(tiles[5:])]
    cv2.imwrite(str(target), np.vstack([rows[0], rows[2], rows[1], rows[3]]))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--crf", type=int, default=16, help="0 is lossless, 16 is what polish.py uses")
    args = parser.parse_args()
    size, repeats = ((640, 274), 1) if args.quick else ((1920, 822), 3)
    if args.out.exists():
        parser.error(f"{args.out} exists: choose a new folder")
    for name, direction in EDITS.items():
        folder = args.out / "shots" / name
        make(folder, "watch", size, **direction)
        plan = json.loads((folder / "polish.json").read_text("utf-8"))
        (folder / "polish.json").write_text(json.dumps({**plan, "crf": args.crf}, indent=1), encoding="utf-8")

    runs, checks, same = {}, {}, True
    for turn in range(repeats):
        films = args.out / f"films-{turn}"
        for name in EDITS:
            shot = args.out / "shots" / name
            ways = {"clean": ("clean " + name, ()), "pieces": ("pieces", ()), "reuse": ("reuse", ("--reuse",))}
            # Another way goes first in every repeat, so that none always finds the files in memory.
            for way in [*ways][turn % 3:] + [*ways][:turn % 3]:
                folder, options = ways[way]
                run = finish(shot, films / folder, *options)
                runs.setdefault(name, {}).setdefault(way, []).append(run)
                print(f"{turn + 1} {name:11} {way:7} {run['seconds']:6.1f} s", flush=True)
            began = time.perf_counter()
            for way in ("pieces", "reuse"):
                click = json.loads((shot / "edit.json").read_text("utf-8"))["cue_sample"]
                answer = compare(films / f"clean {name}", films / way, click)
                same &= answer["same"]
                checks.setdefault(name, {}).setdefault(way, []).append(answer)
            runs[name].setdefault("comparison", []).append((time.perf_counter() - began) / 2)
        storage = {way: folder_size(films / way) for way in ("pieces", "reuse")}
        if turn == 0:
            # A film that kept its old pictures is the unedited film. The comparison must refuse it.
            broken = compare(films / "clean cut +3", films / "clean cold")
            sheet(films / "clean cold/film.mp4", films / "clean cut +3/film.mp4", args.out / "frames.png")
        if turn + 1 < repeats:
            shutil.rmtree(films)

    result = {
        "machine": {"cpus": os.cpu_count(), "system": platform.system(), "arch": platform.machine(),
                    "python": platform.python_version(), "opencv": cv2.__version__, "numpy": np.__version__},
        "size": size, "crf": args.crf, "repeats": repeats, "all_equal_to_clean_rebuilds": same,
        "stale_film_refused": not broken["same"], "stale_film_differs_at": broken["different_pictures"],
        "storage_bytes_after_all_edits": storage, "edits": {},
    }
    for name, ways in runs.items():
        entry = {way: {"seconds": middle([r["seconds"] for r in ways[way]]),
                       "peak_memory_mb": round(max(r["memory"] for r in ways[way]) / 1e6)}
                 for way in ("clean", "pieces", "reuse")}
        entry["reuse"]["made"] = [r["reuse"] for r in ways["reuse"]][-1]
        entry["comparison_seconds_per_film"] = middle(ways["comparison"])
        entry["click"] = checks[name]["reuse"][0]["sound"]["click"][1]
        result["edits"][name] = entry
    (args.out / "result.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1))
    return 0 if same and result["stale_film_refused"] else 1


if __name__ == "__main__":
    sys.exit(main())
