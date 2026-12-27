"""Draw the takes and the sounds of the synthetic scene, and write the plan that cuts them into a film.

    python evidence/219-moving-edit/build.py output/shot                      the first film
    python evidence/219-moving-edit/build.py output/changed --set part__teeth=31    another wheel
    python evidence/219-moving-edit/build.py output/export --layers output/edit     also every layer, to edit elsewhere

Six seconds at 24 fps with 48 kHz sound: a wide shot, a cut at 48, and close on the wheel until the end. A hand
crosses in the close shot. `scene.json` has all the directions, `tracking.json` the camera, `plan.json` the
cut, the finishing cameras, the jolt and the sounds. The sounds are made here too. Choose fresh outputs.
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scene

sys.path.insert(0, str(scene.ROOT / "previs/finish"))
import layers
import reuse

FPS, RATE, SIZE = 24, 48_000, (1920, 822)
CUT = 48
TAKES = {"wide": (0, 56), "close": (40, 152)}  # frames of the film's clock, with eight to spare on each side
CODE = "".join((Path(__file__).resolve().parent / "scene.py").read_text("utf-8"))


NOTES = ("scene.json", "plan.json", "tracking.json")
STEMS = ("hum.wav", "strike.wav", "cloth.wav")


def check(folder: Path, names, refresh: bool) -> None:
    """Only the study and benchmark opt into updating files in their private scratch folders."""
    if folder.is_symlink():
        raise FileExistsError(f"{folder} is a link: choose a new folder")
    for name in names:
        path = folder / name
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if not refresh or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise FileExistsError(f"{path} exists: choose a new folder")


@contextmanager
def output(path: Path, refresh: bool):
    """Never let an encoder open an existing name for writing. Publish only on success."""
    check(path.parent, [path.name], refresh)
    with TemporaryDirectory(dir=path.parent, prefix=".shot-") as tmp:
        part = Path(tmp) / path.name
        yield part
        if refresh:
            check(path.parent, [path.name], True)
            part.replace(path)
        else:
            path.hardlink_to(part)


def write_sound(path: Path, sound: np.ndarray, *, refresh: bool = False) -> None:
    with output(path, refresh) as target:
        subprocess.run(["ffmpeg", "-v", "error", "-n", "-f", "f32le", "-ar", str(RATE), "-ac", "1", "-i", "-", "-c:a",
                        "pcm_f32le", str(target)], input=sound.astype("<f4").tobytes(), check=True)


def sounds(folder: Path, *, refresh: bool = False) -> None:
    """Three stems. Nothing in them depends on the directions: where they lie is in the plan."""
    check(folder, STEMS, refresh)
    t = np.arange(scene.FRAMES * RATE // FPS) / RATE
    write_sound(folder / "hum.wav", 0.035 * np.sin(2 * np.pi * 55 * t) * (1 + 0.25 * np.sin(2 * np.pi * 0.4 * t))
                + 0.012 * np.sin(2 * np.pi * 165 * t + 1), refresh=refresh)
    t = np.arange(RATE // 4) / RATE
    ring = sum(a * np.cos(2 * np.pi * f * t) * np.exp(-t / d)
               for a, f, d in ((0.5, 1730, 0.018), (0.3, 3170, 0.010), (0.15, 620, 0.05)))
    write_sound(folder / "strike.wav", 0.85 * ring, refresh=refresh)
    n = RATE * 3 // 2
    noise = np.fft.rfft(np.random.default_rng(12).standard_normal(n))
    f = np.fft.rfftfreq(n, 1 / RATE)
    cloth = np.fft.irfft(noise * np.exp(-((np.log(np.maximum(f, 1)) - np.log(420)) / 0.55) ** 2), n)
    write_sound(folder / "cloth.wav", 0.10 * cloth / np.abs(cloth).max() * np.sin(np.pi * np.arange(n) / n) ** 2,
                refresh=refresh)


def plan(given: dict, size: tuple[int, int], crf: int = 16) -> dict:
    """The film. Its cameras are bound to the takes, and the jolt to the strike in the close shot."""
    contact, middle = given["part"]["contact"], given["hand"]["middle"]
    return {
        "format": "previs-polish/2", "film": "behind-the-hand", "size": list(size), "fps": FPS, "crf": crf,
        "look": {"bloom": 0.05, "grain": 0.018, "vignette": 0.16},
        "cameras": {
            "wide": {"from": 0, "frames": CUT, "view": [[1.04, 0.5, 0.5], [1.09, 0.49, 0.49]], "hand": 0.5, "seed": 1001},
            "close": {"from": CUT - TAKES["close"][0], "frames": scene.FRAMES - CUT, "hand": 0.8, "seed": 1002,
                      "view": [[1.05, 0.5, 0.5], [1.12, 0.48, 0.5]]}},
        "pieces": [
            {"take": "wide", "from": 0, "frames": CUT, "camera": "wide", "fade": [8, 0]},
            {"take": "close", "from": CUT - TAKES["close"][0], "frames": scene.FRAMES - CUT, "camera": "close",
             "fade": [0, 10]}],
        "jolts": [{"id": "strike", "camera": "close", "frame": contact - TAKES["close"][0], "size": 4, "fade": 0.1}],
        "sound": [{"file": "hum.wav", "gain": -6, "fade": [0.3, 0.4]},
                  {"file": "cloth.wav", "at": round(middle / FPS - 0.75, 6), "gain": -4},
                  {"file": "strike.wav", "at": contact / FPS, "gain": 0, "fade": [0, 0.05]}]}


def draw(job: tuple) -> bytes:
    given, view, t, size = job
    cv2.setNumThreads(1)
    return layers.picture(scene.layers(given, view, t, size), size, CODE)[0].tobytes()


def build_kept(folder: Path, given: dict, store: Path, size: tuple[int, int] = SIZE, crf: int = 16, jobs: int = 4,
               cull: bool = True, *, refresh: bool = False) -> dict:
    """The same takes as lists of kept pictures. Draws only the layers that are new. Says what it did."""
    cv2.setNumThreads(1)
    check(folder, (*NOTES, *STEMS, *(v + ".json" for v in TAKES)), refresh)
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / "cloth.wav").exists():
        sounds(folder, refresh=refresh)
    kept, did = reuse.Store(store, packed=True), {}
    for view, (first, last) in TAKES.items():
        rows = layers.write_take(folder / f"{view}.json", [scene.layers(given, view, t, size) for t in range(first, last)],
                                 size, FPS, CODE, kept, jobs=jobs, cull=cull)
        did[view] = {first + n: row for n, row in enumerate(rows)}
    describe(folder, given, size, crf, ".json", refresh=refresh)
    return did


def write_take(path: Path, pictures, size: tuple[int, int], *, refresh: bool = False) -> None:
    """Lossless RGB."""
    with output(path, refresh) as target:
        command = ["ffmpeg", "-v", "error", "-n", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}", "-r",
                   str(FPS), "-i", "-", "-c:v", "libx264rgb", "-qp", "0", "-preset", "ultrafast", "-g", "12", "-bf", "0",
                   str(target)]
        with subprocess.Popen(command, stdin=subprocess.PIPE) as film:
            for one in pictures:
                film.stdin.write(one)
        if film.returncode:
            raise RuntimeError(f"ffmpeg could not write {path}")


def describe(folder: Path, given: dict, size: tuple[int, int], crf: int, ending: str, *, refresh: bool = False) -> None:
    """The directions, the tracking and the plan."""
    check(folder, NOTES, refresh)
    film = plan(given, size, crf)
    for piece in film["pieces"]:
        piece["take"] += ending
    for name, data in (("scene.json", given), ("plan.json", film), ("tracking.json", {
            view: {t - first: scene.track(given["views"][view], t, size).tolist() for t in range(first, last)}
            for view, (first, last) in TAKES.items()})):
        with output(folder / name, refresh) as target:
            target.write_text(json.dumps(data, indent=1), encoding="utf-8")


def build(folder: Path, given: dict, size: tuple[int, int] = SIZE, crf: int = 16, jobs: int = 4,
          *, refresh: bool = False) -> None:
    """Everything from nothing, and nothing kept: the plain way."""
    check(folder, (*NOTES, *STEMS, *(v + ".mp4" for v in TAKES)), refresh)
    folder.mkdir(parents=True, exist_ok=True)
    sounds(folder, refresh=refresh)
    with ProcessPoolExecutor(jobs, mp_context=get_context("spawn")) as pool:
        for view, (first, last) in TAKES.items():
            write_take(folder / f"{view}.mp4",
                       pool.map(draw, [(given, view, t, size) for t in range(first, last)], chunksize=4), size,
                       refresh=refresh)
    describe(folder, given, size, crf, ".mp4", refresh=refresh)


def save_layers(folder: Path, given: dict, size: tuple[int, int]) -> None:
    """Every layer of the close shot as pictures of its own with its cover, also where nobody can see it."""
    folder.mkdir(parents=True, exist_ok=False)
    first, last = TAKES["close"]
    for t in range(first, last):
        for layer in scene.layers(given, "close", t, size):
            data = layer.draw(layer.values())
            sheet = np.zeros((size[1], size[0], *data.shape[2:]), np.uint8)
            left, top, right, bottom = layer.box
            sheet[top:bottom, left:right] = data
            if data.ndim == 3:
                sheet = sheet[..., [2, 1, 0, 3][:data.shape[2]]]
            target = folder / layer.name.replace(" ", "-") / f"{t - first:04d}.png"
            target.parent.mkdir(parents=True, exist_ok=True)
            with output(target, False) as part:
                if not cv2.imwrite(str(part), sheet):
                    raise OSError(f"could not write {target}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--set", action="append", default=[], metavar="part__teeth=31", help="change a direction")
    parser.add_argument("--withheld", action="store_true", help="the second scene")
    parser.add_argument("--height", type=int, default=SIZE[1])
    parser.add_argument("--layers", type=Path, help="also write every layer of the close shot here, as PNG")
    args = parser.parse_args()
    changes = {name: json.loads(value) for name, _, value in (one.partition("=") for one in args.set)}
    size = (round(args.height * SIZE[0] / SIZE[1] / 2) * 2, args.height)
    try:
        given = scene.recipe(scene.WITHHELD if args.withheld else scene.RECIPE, **changes)
    except (ValueError, KeyError) as error:
        parser.error(str(error))
    if args.layers and (args.layers.exists() or args.layers.is_symlink() or args.layers.resolve() == args.out.resolve()):
        parser.error("choose a new, separate folder for the layers")
    try:
        build(args.out, given, size, jobs=os.cpu_count() or 1)
        if args.layers:
            save_layers(args.layers, given, size)
    except FileExistsError as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    sys.exit(main())
