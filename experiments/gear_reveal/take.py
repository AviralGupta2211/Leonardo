"""Make a whole take: project, measurements, frames, sound and film.

A frame that another take already rendered is reused when nothing that can change its
pixels differs. The store refuses a picture that is not the one filed under its name.

python -m experiments.gear_reveal.take SHOT.json OUT --store STORE [--set light.world=0.7]
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from time import perf_counter

from experiments.gear_reveal import film, sound
from experiments.gear_reveal.keys import digest
from experiments.gear_reveal.stage import load, plan_for
from experiments.gear_reveal.store import Store, sha256

HERE = Path(__file__).resolve().parent


def _must(module, *args):
    """Each Blender step gets its own process, so nothing leaks from one take to the next."""
    command = [sys.executable, "-m", "experiments.gear_reveal." + module, *map(str, args)]
    done = subprocess.run(command, check=False, capture_output=True, text=True)
    if done.returncode:
        said = (done.stderr or done.stdout).strip().splitlines()
        raise ValueError(f"{module} refused the take: {' '.join(said[-3:])}")


def _write(path, value):
    part = path.with_name("part-" + path.name)
    part.write_text(json.dumps(value, indent=1) + "\n")
    os.replace(part, path)


def _name(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def commit():
    """The commit that holds this code, or None when a file here differs from it."""

    def git(*args):
        command = ["git", "-C", str(HERE), *args]
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()

    try:
        return None if git("status", "--porcelain", "--", ".") else git("rev-parse", "HEAD")
    except (OSError, subprocess.CalledProcessError):
        return None


def render(out, keys, store, workers=1, threads=0):
    """Render what the store does not hold. Interrupted work continues where it stopped."""
    missing = [r["frame"] for r in keys if store.get(r["key"], r["frame"]) is None]
    jobs = []
    for i in range(min(workers, len(missing))):
        command = [sys.executable, "-m", "experiments.gear_reveal.render", out / "take.blend"]
        command += [store.root, "--keys", out / "keys.json", "--threads", threads]
        command += ["--frames", ",".join(map(str, missing[i::workers]))]
        with (out / f"render-{i}.log").open("w") as log:
            jobs.append(subprocess.Popen(list(map(str, command)), stdout=log, stderr=log))
    codes = [job.wait() for job in jobs]
    if any(codes):
        raise ValueError("A render stopped early. Its log is in " + str(out))
    return missing


def make(source, out, store, changes=None, workers=1, threads=0):
    """Returns the record of the take, which is also written to OUT/take.json."""
    clock, times = perf_counter(), {}
    shot = load(source, changes)
    out, store = Path(out), Store(store)
    out.mkdir(parents=True, exist_ok=True)

    def lap(name):
        nonlocal clock
        now = perf_counter()
        times[name], clock = round(now - clock, 2), now

    code = {p.name: sha256(p) for p in sorted(HERE.glob("*.py"))}
    held = out / "shot.json"
    if held.exists() and json.loads(held.read_text()) != shot:
        raise ValueError(f"{out} holds another take. Choose a new folder.")
    _write(held, shot)
    if not (out / "take.blend").exists():
        _must("stage", out / "shot.json", out / "part.blend")
        os.replace(out / "part.blend", out / "take.blend")
    lap("project")
    _must("audit", out / "take.blend", out / "audit.json")
    # An interrupted take goes on with its saved project. Another plan's project is refused.
    if json.loads((out / "audit.json").read_text())["plan"] != digest(shot):
        raise ValueError(f"The project in {out} was built from another plan")
    lap("audit")
    _must("keys", out / "take.blend", out / "keys.json")
    keys = json.loads((out / "keys.json").read_text())
    lap("names")
    missing = render(out, keys, store, workers, threads)
    lap("render")

    folder = out / "frames"
    folder.mkdir(exist_ok=True)
    frames = []
    for row in keys:
        record = store.get(row["key"], row["frame"])
        link, part = folder / f"{row['frame']:04d}.png", folder / "part.png"
        part.unlink(missing_ok=True)
        os.link(store.picture(row["key"]), part)
        os.replace(part, link)
        part.unlink(missing_ok=True)
        frames.append({k: record[k] for k in ("frame", "key", "sha256", "seconds")})

    sound.make(shot, plan_for(shot), out / "sound")
    lap("sound")
    name = _name([f["sha256"] for f in frames], shot["finish"], code["film.py"], film.maker())
    track, coded = store.track(name)
    if not coded:
        film.picture_track(folder, shot, track)
        store.keep_track(name)
    film.join(track, out / "sound" / "mix.wav", out / "film.mp4")
    lap("film")
    record = {
        "shot_sha256": sha256(out / "shot.json"),
        "project_sha256": sha256(out / "take.blend"),
        "sound_sha256": sha256(out / "sound" / "mix.wav"),
        "film_sha256": sha256(out / "film.mp4"),
        "rendered": missing,
        "reused": len(frames) - len(missing),
        "picture_track": name,
        "picture_track_reused": coded,
        "seconds": times,
        "commit": commit(),
        "code": code,
        "frames": frames,
    }
    _write(out / "take.json", record)
    return record


def setting(text):
    name, _, value = text.partition("=")
    try:
        return name, json.loads(value)
    except json.JSONDecodeError as error:
        raise argparse.ArgumentTypeError("Write a setting as name=JSON") from error


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("shot", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--store", type=Path, required=True)
    p.add_argument("--set", type=setting, action="append", default=[], metavar="NAME=JSON")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--threads", type=int, default=0)
    a = p.parse_args()
    r = make(a.shot, a.out, a.store, dict(a.set), a.workers, a.threads)
    print(json.dumps({k: r[k] for k in ("rendered", "reused", "seconds", "film_sha256")}))
