"""AFTER RAIN. Private local post-production commands. See evidence/after-rain."""

import argparse
import json
import time
from pathlib import Path

from . import production, records


def arguments(argv):
    main = argparse.ArgumentParser(description=__doc__)
    commands = main.add_subparsers(dest="mode", required=True)
    for command in ("lock", "edit", "verify", "copy", "recover"):
        p = commands.add_parser(command)
        p.add_argument("source", type=Path)
        p.add_argument("digest", help="scene.json for lock and recover, release.json otherwise")
        if command != "verify":
            p.add_argument("destination", type=Path)
        if command in ("lock", "edit", "verify"):
            p.add_argument("--blender", type=Path, required=True)
        if command in ("lock", "edit"):
            p.add_argument("--note", type=production.note_json, default="{}")
    return main.parse_args(argv)


def main(argv=None):
    cfg = arguments(argv)
    src, seal = cfg.source.absolute(), cfg.digest
    if cfg.mode != "verify":
        out = cfg.destination.absolute()
    if cfg.mode in ("lock", "edit", "verify"):
        records.need(
            cfg.blender.is_absolute() and cfg.blender.is_file(),
            "provide the full path of your trusted Blender installation",
        )
    start = time.monotonic()
    if cfg.mode == "recover":
        key = "missing"
        result = records.recover(src, seal, out)
    else:
        key = "release"
        if cfg.mode == "verify":
            production.verify(src, seal, cfg.blender)
            result = seal
        elif cfg.mode == "copy":
            result = production.relocate(src, seal, out)
        else:
            result = production.make(
                src, seal, out, cfg.blender, cfg.note, revision=cfg.mode == "edit"
            )
    print(
        json.dumps({"action": cfg.mode, key: result, "seconds": round(time.monotonic() - start, 4)})
    )


if __name__ == "__main__":
    main()
