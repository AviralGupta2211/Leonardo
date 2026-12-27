"""Check the two visible optical actions in each delivered stream on its real clock.

Use only our own verified local exports. The decode tests timing and visibility in
a specified BT.709 conversion. Approval of the grade requires a viewing test.
"""

import argparse
import json
import tempfile
from pathlib import Path

from . import delivery, edit
from .finish import require, sha

FIRST, LAST = 65, 195


def extract(movie, folder, first=FIRST, last=LAST, *, offset=0):
    """Count decoded frames from zero, including all inter-frame dependencies."""
    require(
        1 <= first <= last <= 360 and type(offset) is int and 0 <= offset <= 360 - last,
        "invalid action span",
    )
    edit.regular(movie)
    folder.mkdir(mode=0o700)
    pattern = Path(str(folder.absolute()).replace("%", "%%")) / "%04d.png"
    graph = (
        f"trim=start_frame={first - 1}:end_frame={last},"
        "scale=in_color_matrix=bt709:in_range=tv:out_range=pc,format=rgb48be"
    )
    delivery._ff(
        *delivery._input(movie, "mov"),
        "-map",
        "0:v:0",
        "-an",
        "-vf",
        graph,
        "-threads",
        "2",
        "-compression_level",
        "1",
        "-fps_mode",
        "passthrough",
        "-start_number",
        str(first + offset),
        "-f",
        "image2",
        pattern,
    )
    require(
        {p.name for p in folder.iterdir()}
        == {f"{f + offset:04}.png" for f in range(first, last + 1)},
        "incomplete viewing sequence",
    )


def run(folder, receipt):
    from . import focus_check, pupil

    require(folder.is_dir() and not folder.is_symlink(), "expected delivery")
    record = folder / "delivery.json"
    require(sha(record) == receipt, "different release")
    released = json.loads(record.read_text())["files"]
    results = {}
    for name in ("Iris.mp4", "Master.mov"):
        movie = folder / name
        signature = sha(movie)
        require(signature == released[name]["sha256"], "different movie")
        delivery._probe(movie, 360, (1920, 1080))
        with tempfile.TemporaryDirectory() as tmp:
            pictures = Path(tmp) / "Decoded"
            extract(movie, pictures)
            ring = focus_check.run(pictures)
            blades = pupil.run(pictures)
        require(sha(movie) == signature, "movie changed")
        results[name] = {
            "sha256": signature,
            "ring": ring,
            "blades": blades,
            "ok": ring["ok"] and blades["ok"],
        }
    require(sha(record) == receipt, "release changed")
    return {
        "receipt": receipt,
        "movies": results,
        "ok": all(item["ok"] for item in results.values()),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("delivery", type=Path)
    parser.add_argument("receipt", help="Approved SHA-256 of delivery.json")
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    require(
        not args.out.resolve().is_relative_to(args.delivery.resolve()), "write outside delivery"
    )
    data = run(args.delivery, args.receipt)
    with args.out.open("x") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")
    if not data["ok"]:
        raise SystemExit("Inspect the visible action report.")
