"""Record a rendered preview and verified 24 fps H.264 viewing copy. No blind approvals."""

import argparse
import json
import tempfile
from pathlib import Path
from time import perf_counter

from PIL import ImageChops

from . import paper_series
from .lumen_run import save, sha
from .lumen_score import _load, _read


def export(folder):
    start = perf_counter()
    data = _load(folder)
    if data["frames"] != list(range(1, 97)):
        raise ValueError("Full take required")
    size = tuple(data["size"])
    movie = folder / "Lumen.mp4"
    if movie.exists():
        raise FileExistsError(movie)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        raw = Path(tmp) / "take.rgb"
        previous = None
        with raw.open("xb") as stream:
            for row in data["writes"]:
                frame = _read(folder, row, size)
                if previous and not ImageChops.difference(frame, previous).getbbox():
                    raise ValueError("Duplicate adjacent frames")
                stream.write(frame.tobytes())
                previous = frame
        transfer = perf_counter() - start
        timing, info = paper_series._encode(raw, movie, size, 96)
    result = {
        "render_sha256": sha(folder / "result.json"),
        "movie_sha256": sha(movie),
        "video": info,
        "encode": timing,
        "decode_hash_transfer_s": transfer,
        "export_s": perf_counter() - start,
        "render_s": data["wall_s"],
    }
    save(folder / "delivery.json", result)
    print(folder.name, json.dumps(result))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    export(p.parse_args().folder)
