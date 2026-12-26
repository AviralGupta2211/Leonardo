"""A test shot that anybody can make: a hand sweeps, a toothed wheel turns, and there is one click.

    python evidence/217-selective-edit/shot.py output/shot --contact 48 --cut-offset 3

Four seconds at 24 fps on the timing model of experiments/iv_timeline.py. Nothing is downloaded. It
writes three lossless takes, two sounds, `edit.json` with the direction and its timeline, and
`polish.json`, the plan that previs/finish/polish.py turns into the film. The hand moves on the clock
of the footage and the wheel on its own, which slows down around the contact.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.iv_timeline import FRAME_COUNT, INSERT_FRAMES, SAMPLE_RATE, make_timeline

SIZE = (1920, 822)
# Two different shots, so that a range of frames written into the code by hand cannot pass both.
SHOTS = {
    "watch": {"ground": (46, 40, 34), "wheel": (212, 164, 74), "teeth": 18, "turn": 0.05, "hand": 0.021,
              "look": {}, "piece": {}},
    # Rain, grain, an engine that shakes the camera, a jolt on the contact and a fade at the end.
    "engine": {"ground": (24, 34, 46), "wheel": (150, 176, 190), "teeth": 11, "turn": -0.08, "hand": 0.034,
               "look": {"rain": 0.6, "grain": 0.03, "contrast": 1.1}, "piece": {"rumble": 0.7}},
}


def at(x: float, y: float) -> tuple[int, int]:
    return round(x * 256), round(y * 256)


def wheel(picture: np.ndarray, shot: dict, clock: float, x: float, y: float, radius: float) -> None:
    turn = np.arange(shot["teeth"] * 4) // 2 * (np.pi / shot["teeth"]) + clock * shot["turn"]
    turn += np.tile([0, 0.4, 0, 0.4], shot["teeth"]) * np.pi / shot["teeth"]
    reach = radius * np.tile([1.0, 1.0, 0.84, 0.84], shot["teeth"])
    rim = np.stack([x + reach * np.cos(turn), y + reach * np.sin(turn)], 1)
    cv2.fillPoly(picture, [np.int32(np.round(rim * 256))], shot["wheel"], cv2.LINE_AA, 8)
    for k in range(5):
        a = clock * shot["turn"] + k * 2 * np.pi / 5
        spot = at(x + 0.5 * radius * np.cos(a), y + 0.5 * radius * np.sin(a))
        cv2.circle(picture, spot, round(radius * 0.17 * 256), shot["ground"], -1, cv2.LINE_AA, 8)


def draw(shot: dict, view: str, source: float, clock: float, size: tuple[int, int]) -> np.ndarray:
    """One picture. The plate has only the hand, the insert is close on the wheel, the composite has both."""
    w, h = size
    fall = np.linspace(1.25, 0.7, h, dtype=np.float32)[:, None, None]
    picture = np.uint8(np.broadcast_to(np.float32(shot["ground"]) * fall, (h, w, 3)) + 0.5).copy()
    if view != "plate":
        wheel(picture, shot, clock, w * 0.5, h * 0.52, h * (0.44 if view == "insert" else 0.2))
    a, near = -2.2 + source * shot["hand"], view == "insert"
    x, y, long = w * (0.5 if near else 0.3), h * 0.52, h * (0.6 if near else 0.4)
    tip = at(x + long * np.cos(a), y + long * np.sin(a))
    cv2.line(picture, at(x, y), tip, (232, 226, 214), max(2, h // 60), cv2.LINE_AA, 8)
    return picture


def write_take(path: Path, shot: dict, view: str, rows: list[dict], size: tuple[int, int]) -> None:
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}",
               "-r", "24", "-i", "-", "-c:v", "libx264rgb", "-qp", "0", "-preset", "ultrafast", str(path)]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as film:
        for row in rows:
            film.stdin.write(draw(shot, view, row["source_frame"], row["cg_frame"], size).tobytes())
        film.stdin.close()
    if film.returncode:
        raise RuntimeError(f"ffmpeg could not write {path}")


def write_sound(path: Path, sound: np.ndarray) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", "-",
                    "-c:a", "pcm_f32le", str(path)], input=sound.astype("<f4").tobytes(), check=True)


def plan(edit: dict, name: str, size: tuple[int, int]) -> dict:
    """The film that the timeline describes. Every take is as long as the film and on the same clock."""
    cut, shot = edit["cut"], SHOTS[name]
    parts = [("composite", 0, FRAME_COUNT)] if edit["variant"] == "continuous" else [
        ("plate", 0, cut), ("insert", cut, cut + INSERT_FRAMES), ("plate", cut + INSERT_FRAMES, FRAME_COUNT)]
    pieces = [{"take": f"{take}.mp4", "from": first, "frames": last - first, "view": [[1.04, 0.5, 0.5]],
               **shot["piece"]} for take, first, last in parts]
    film = {"format": "previs-polish/1", "film": name, "size": list(size), "fps": edit["fps"], "crf": 0,
            "look": shot["look"], "pieces": pieces,
            "sound": [{"file": "bed.wav", "gain": -8},
                      {"file": "click.wav", "at": edit["cue_sample"] / SAMPLE_RATE, "fade": [0, 0]}]}
    if name == "engine":
        film["jolts"] = [{"at": edit["contact"] / edit["fps"], "size": 6}]
        pieces[-1]["fade"] = [0, 6]
    return film


def make(folder: Path, name: str = "watch", size: tuple[int, int] = SIZE, **direction) -> dict:
    """Write everything. A direction that the timing model does not cover is an error, and writes nothing."""
    edit = make_timeline(**direction)
    folder.mkdir(parents=True, exist_ok=True)
    for view in ("composite",) if edit["variant"] == "continuous" else ("plate", "insert"):
        write_take(folder / f"{view}.mp4", SHOTS[name], view, edit["frames"], size)
    t = np.arange(4 * SAMPLE_RATE) / SAMPLE_RATE
    write_sound(folder / "bed.wav", 0.05 * np.sin(2 * np.pi * 110 * t))
    t = np.arange(SAMPLE_RATE // 10) / SAMPLE_RATE
    write_sound(folder / "click.wav", 0.8 * np.cos(2 * np.pi * 1800 * t) * np.exp(-t / 0.012))
    (folder / "edit.json").write_text(json.dumps(edit, indent=1), encoding="utf-8")
    (folder / "polish.json").write_text(json.dumps(plan(edit, name, size), indent=1), encoding="utf-8")
    return edit


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--shot", choices=SHOTS, default="watch")
    parser.add_argument("--contact", type=int, default=48)
    parser.add_argument("--cut-offset", type=int, default=0)
    parser.add_argument("--variant", choices=("cut", "continuous"), default="cut")
    args = parser.parse_args()
    try:
        make(args.out, args.shot, contact=args.contact, cut_offset=args.cut_offset, variant=args.variant)
    except ValueError as error:
        print(f"shot: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
