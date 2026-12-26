"""Show one direction to a person: pictures before and after, a map of what was made again, and both films in one.

    python evidence/219-moving-edit/show.py output/show

"Change the mechanism behind the moving hand." Writes before-after.jpg, map.png and before-after.mp4.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build
import media
import scene
import study
from PIL import Image, ImageDraw, ImageFont

INK, QUIET, PAPER = (11, 11, 11), (82, 81, 78), (252, 252, 251)
MADE, KEPT = (42, 120, 214), (222, 221, 216)


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.load_default(size)


def change_map(desk: study.Desk, target: Path, middle: int) -> None:
    """One row for each kind of work, one column for each picture of the film."""
    first, rows = build.TAKES["close"][0], []
    for name in ("hand", "hand shadow", "mechanism", "reflection", "contact shadow", "panel"):
        states = [desk.did["wide" if t < build.CUT else "close"][t].get(name) for t in range(scene.FRAMES)]
        rows.append((name, ["none" if s is None else "made" if s == "made" else "hidden" if s == "hidden" else "kept"
                            for s in states]))
    told = json.loads((desk.folder / "film/reuse.json").read_text("utf-8"))["pictures"]
    rows.append(("lens, light and grain", ["made" if r["did"] == "made" else "kept" for r in told]))
    rows.append(("coding", ["kept" if r["did"] == "in kept pieces" else "made" for r in told]))
    left, wide, tall, gap, top = 300, 11, 34, 10, 150
    sheet = Image.new("RGB", (left + scene.FRAMES * wide + 50, top + len(rows) * (tall + gap) + 70), PAPER)
    draw = ImageDraw.Draw(sheet)
    draw.text((30, 24), "Another wheel behind the hand: what was made again", INK, font=font(32))
    x = 30
    for colour, words, line in ((MADE, "made again", None), (KEPT, "kept", None), (PAPER, "covered, not drawn", QUIET)):
        draw.rectangle([x, 88, x + 22, 110], fill=colour, outline=line)
        draw.text((x + 32, 85), words, QUIET, font=font(22))
        x += 60 + round(draw.textlength(words, font=font(22))) + 20
    for k, (name, states) in enumerate(rows):
        y = top + k * (tall + gap)
        draw.text((left - 16, y + tall / 2), name, INK, font=font(22), anchor="rm")
        for t, state in enumerate(states):
            if state == "none":
                continue
            box = [left + t * wide, y, left + (t + 1) * wide - 2, y + tall]
            if state == "hidden":
                draw.rectangle(box, fill=PAPER, outline=QUIET)
            else:
                draw.rectangle(box, fill=MADE if state == "made" else KEPT)
    y = top + len(rows) * (tall + gap)
    for t in range(0, scene.FRAMES + 1, 24):
        draw.text((left + t * wide, y + 6), str(t), QUIET, font=font(20), anchor="ma")
    draw.text((left + build.CUT * wide, y + 32), "cut", QUIET, font=font(20), anchor="ma")
    draw.text((left + middle * wide, y + 32), "the wheel is swapped", QUIET, font=font(20), anchor="ma")
    sheet.save(target)
    assert first < build.CUT


def main() -> int:
    out = Path(sys.argv[1])
    if out.exists():
        sys.exit(f"{out} exists: choose a new folder")
    base = scene.RECIPE
    middle = base["hand"]["middle"]
    desk = study.Desk(out / "desk", build.SIZE, crf=16)
    desk.make(base)
    shutil.copy(desk.film[0], out / "before.mp4")
    desk.make(scene.recipe(swap={"at": middle, "teeth": 31, "spokes": 5}))
    change_map(desk, out / "map.png", middle)
    numbers = [70, 77, 84, 91, 92, 97, 110]
    w, h = 460, 197
    sheet = Image.new("RGB", (len(numbers) * (w + 8) + 100, 3 * (h + 8) + 60), PAPER)
    draw, rows = ImageDraw.Draw(sheet), []
    for film in (out / "before.mp4", desk.film[0]):
        rows.append({n: one for n, one in enumerate(media.read_frames(film)) if n in numbers})
    rows.append({n: np.uint8(np.clip(np.abs(rows[0][n].astype(int) - rows[1][n]) * 3, 0, 255)) for n in numbers})
    for k, name in enumerate(("before", "after", "change")):
        draw.text((10, 50 + k * (h + 8) + h / 2), name, INK, font=font(22), anchor="lm")
        for c, n in enumerate(numbers):
            one = Image.fromarray(rows[k][n]).resize((w, h), Image.Resampling.LANCZOS)
            sheet.paste(one, (100 + c * (w + 8), 50 + k * (h + 8)))
            if k == 0:
                draw.text((100 + c * (w + 8) + w / 2, 26), str(n), QUIET, font=font(22), anchor="mm")
    sheet.save(out / "before-after.jpg", quality=88)
    media.run([*media.FFMPEG, "-i", str(out / "before.mp4"), "-i", str(desk.film[0]), "-filter_complex",
               "[0:v][1:v]vstack,scale=1280:-2[v]", "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-crf", "18", "-pix_fmt",
               "yuv420p", "-c:a", "copy", "-movflags", "+faststart", str(out / "before-after.mp4")])
    return 0


if __name__ == "__main__":
    sys.exit(main())
