"""Time the same five 1080p frames with fresh workers for both full-frame methods."""

import argparse
from pathlib import Path

from . import finish_record as finish
from .finish_run import identities
from .halo_run import write
from .lathe_record import Arm
from .rescue_predict import PROBES
from .rescue_repair import NAMES


def collect(work, original, oidn, blender=None):
    root = work / "controls"
    frames = ",".join(map(str, PROBES))
    films = {
        "native": finish.Film(Arm(1080, 8, 4, selected=frames), "color"),
        "control": finish.Film(Arm(1080, 8, threshold=0.05, selected=frames)),
    }
    if blender is not None:
        root.mkdir()
        for f in ("finish", "display.dylib", "agx.png"):
            (root / f).symlink_to(original / f)
    code = identities(finish.files(root, oidn, "color"))
    result = {}
    for name in NAMES:
        if blender is not None:
            for suffix in (".json", ".blend", "-audit.json"):
                (root / (name + suffix)).symlink_to(original / (name + suffix))
        result[name] = {}
        for label, film in films.items():
            if blender is not None:
                finish.render(root, name, label, film, blender, oidn)
            result[name][label] = finish.verify(root, name, label, film, code)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("original", type=Path)
    p.add_argument("oidn", type=Path)
    p.add_argument("blender")
    a = p.parse_args()
    write(
        a.work / "controls.json", collect(a.work.resolve(), a.original.resolve(), a.oidn, a.blender)
    )
