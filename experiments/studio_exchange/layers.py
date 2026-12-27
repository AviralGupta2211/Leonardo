"""Capture the approved sound and titles at authoring time, ahead of any transfer."""

import argparse
import hashlib
import json
import re
from pathlib import Path

from . import media
from .stage import digest, require


def fingerprint(film, records):
    """Bind each relative name to its exact bytes. A stem swap changes this digest."""
    names = [
        p.as_posix() for p in media._paths(media.plan(film)) if p.parts[0] in ("Sound", "Titles")
    ]
    entries = {k: records[k] for k in names}
    require(
        all(type(v) is str and re.fullmatch("[a-f0-9]{64}", v) for v in entries.values()),
        "invalid layer hashes",
    )
    value = json.dumps([film, entries], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def capture(film, source):
    media._directory(source)
    records = {}
    for dest, path in media._paths(media.plan(film)).items():
        if dest.parts[0] in ("Sound", "Titles"):
            media._directory(source / path.parent)
            records[dest.as_posix()] = digest(source / path)
    return fingerprint(film, records)


def check(film, source, expected):
    require(capture(film, source) == expected, "sound or titles differ from approved layers")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("film", choices=("Forge", "Iris"))
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    print(capture(args.film, args.source))


if __name__ == "__main__":
    main()
