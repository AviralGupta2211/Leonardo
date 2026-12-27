"""Time every way to the same film, one after the other on a machine that does nothing else.

    python evidence/219-moving-edit/bench.py output/bench            three paired rounds at 1920 x 822, about half an hour
    python evidence/219-moving-edit/bench.py output/bench --rounds 1 --height 206

Four ways, each from the direction to a film that is checked by its own tool, plus the judge on top for all of them:

    clean    everything from an empty folder, with the plain drawing and polish.py
    pieces   the takes are drawn again if the scene changed, polish.py keeps whole pieces
    reuse    the same, and --reuse keeps finished pictures too: issue 217, the best way that was right before
    parts    layers that are kept, and --parts

All four are given the same directions, cameras, size and quality. The first three give the same coded film. `parts`
codes it in short parts, so its coded pictures are held against its own rebuild from nothing, and its
pictures before coding against the plain way in study.py. The order of the ways turns with every round.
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

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "previs/finish")]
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


def memory(pid: int) -> int:
    """Proportional share of the memory of a process and all it started, so that shared pages count once."""
    text = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True, check=True).stdout
    rows, family, grew = [tuple(map(int, line.split())) for line in text.splitlines()], {pid}, True
    while grew:
        more = {p for p, parent in rows if parent in family} - family
        family |= more
        grew = bool(more)
    total = 0
    for one in family:
        try:
            line = next(x for x in Path(f"/proc/{one}/smaps_rollup").read_text().splitlines() if x.startswith("Pss:"))
            total += int(line.split()[1]) * 1024
        except (OSError, StopIteration):
            pass
    return total


def run(way: str, folder: Path, given: dict, by: int, size: tuple, crf: int, draw: bool) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / "step.py"
    script.write_text(STEP.format(path=sys.path[:2], args=(way, str(folder), given, by, size, crf, draw)))
    began, top, done = time.perf_counter(), [0], threading.Event()
    with subprocess.Popen([sys.executable, str(script)], stdout=subprocess.DEVNULL) as process:
        def watch() -> None:
            while not done.wait(0.4):
                top[0] = max(top[0], memory(process.pid))
        watcher = threading.Thread(target=watch)
        watcher.start()
        code = process.wait()
        seconds = time.perf_counter() - began
        done.set()
        watcher.join()
    if code:
        raise RuntimeError(f"{way} failed in {folder}")
    out = {"seconds": seconds, "memory": top[0]}
    report = json.loads((folder / "film/report.json").read_text("utf-8")).get("reuse")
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--height", type=int, default=822)
    args = parser.parse_args()
    if args.out.exists():
        parser.error(f"{args.out} exists: choose a new folder")
    size = (round(args.height * 1920 / 822 / 2) * 2, args.height)
    times, faults, storage = {}, [], {}
    for turn in range(args.rounds):
        folder = args.out / f"round-{turn}"
        drawn = None
        for name, (changes, by) in EDITS.items():
            given = scene.recipe(**changes)
            for way in WAYS[turn % 4:] + WAYS[:turn % 4]:
                # A trim does not change the takes, so no way draws them again. Only `clean` starts from nothing.
                place = folder / (f"clean {name}" if way == "clean" else way)
                one = run(way, place, given, by, size, 16, way == "clean" or drawn != changes)
                times.setdefault(name, {}).setdefault(way, []).append(one)
                print(f"{turn + 1} {name:30} {way:7} {one['seconds']:6.1f} s {one['memory'] / 1e6:6.0f} MB", flush=True)
            drawn = changes
            cue = given["part"]["contact"] * 2000

            def film(where: Path) -> tuple[Path, Path]:
                return where / "film/film.mp4", where / "film/sound.wav"
            began = time.perf_counter()
            for way in ("pieces", "reuse"):
                faults += judge(film(folder / f"clean {name}"), film(folder / way), scene.FRAMES, cue)["faults"]
            times[name].setdefault("judge", []).append((time.perf_counter() - began) / 2)
            if turn == 0:
                run("parts", folder / f"fresh {name}", given, by, size, 16, True)
                faults += judge(film(folder / f"fresh {name}"), film(folder / "parts"), scene.FRAMES, cue)["faults"]
                storage[name] = {way: disk(folder / way) for way in WAYS[1:]}
                shutil.rmtree(folder / f"fresh {name}")
            shutil.rmtree(folder / f"clean {name}")
        shutil.rmtree(folder)
    result = {"machine": {"cpus": os.cpu_count(), "system": platform.system(), "arch": platform.machine(),
                          "python": platform.python_version(),
                          "ffmpeg": subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True,
                                                   check=True).stdout.split()[2]},
              "size": size, "crf": 16, "rounds": args.rounds, "faults": faults, "steps_by_hand": 0, "edits": {}}
    for name, ways in times.items():
        entry = {"judge_seconds_a_film": middle(ways.pop("judge")), "disk_after_it": storage[name]}
        for way, runs in ways.items():
            entry[way] = {"seconds": middle([r["seconds"] for r in runs]),
                          "peak_memory_mb": round(max(r["memory"] for r in runs) / 1e6),
                          **{k: v for k, v in runs[-1].items() if k.endswith(("made", "coded"))}}
        entry["faster_than_reuse"] = [round(a["seconds"] / b["seconds"], 2)
                                      for a, b in zip(ways["reuse"], ways["parts"], strict=True)]
        result["edits"][name] = entry
    (args.out / "result.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main())
