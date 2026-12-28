"""Pin an editorial observation to the address map that was actually screened.

All values passed in by reviewers are data. Commands only read explicit, local
arguments. This module cannot edit a project or confer release authority.
"""

import argparse
import hashlib
import json
import re
import stat
import unicodedata
from pathlib import Path

MAX_BOOK = 512 * 1024
MAX_NOTE = 8192
LIMIT = 1440
CUT = {"version", "show", "cut", "delivery", "fps", "rate", "rows"}
ROW = {"roll", "frame", "asset", "picture", "sound"}
NOTE = {"version", "index", "frame", "offset", "text"}


def require(ok, what):
    if not ok:
        raise ValueError(what)


def positive(value, maximum, start=1):
    return type(value) is int and start <= value <= maximum


def label(key):
    return type(key) is str and re.fullmatch("[a-z][a-z0-9_-]{0,47}", key) is not None


def pin(value):
    return type(value) is str and re.fullmatch("[a-f0-9]{64}", value) is not None


def check(book):
    require(type(book) is dict and book.keys() == CUT, "invalid index keys")
    require(
        positive(book["version"], 1)
        and positive(book["fps"], 24, 24)
        and positive(book["rate"], 48000, 48000),
        "unsupported version or time base",
    )
    require(label(book["show"]) and label(book["cut"]) and pin(book["delivery"]), "cut label")
    rows = book["rows"]
    require(type(rows) is list and 1 <= len(rows) <= LIMIT, "row count")
    sources = {}
    for row in rows:
        require(type(row) is dict and row.keys() == ROW, "invalid row keys")
        require(label(row["roll"]) and positive(row["frame"], 99_999_999), "source address")
        require(all(pin(row[k]) for k in ("asset", "picture", "sound")), "invalid digest")
        key = (row["roll"], row["frame"])
        require(sources.setdefault(key, row["asset"]) == row["asset"], "contradictory source")
    return book


def check_note(note):
    require(type(note) is dict and note.keys() == NOTE, "invalid note keys")
    require(positive(note["version"], 1) and pin(note["index"]), "invalid reference")
    require(positive(note["frame"], LIMIT) and positive(note["offset"], 1999, 0), "invalid time")
    text = note["text"]
    require(
        type(text) is str
        and 1 <= len(text) <= 1200
        and text.strip()
        and all(
            c == "\n" or unicodedata.category(c) not in {"Cc", "Cf", "Cs", "Zl", "Zp"} for c in text
        ),
        "invalid text",
    )
    return note


def canonical(doc):
    return (
        json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        + "\n"
    ).encode("utf-8")


def digest(doc):
    return hashlib.sha256(canonical(doc)).hexdigest()


def decode(raw, expected, *, note=False):
    """Bound and pin exact bytes before parsing. Reject duplicate keys and extra content."""
    require(type(raw) is bytes and len(raw) <= (MAX_NOTE if note else MAX_BOOK), "document size")
    require(pin(expected) and hashlib.sha256(raw).hexdigest() == expected, "wrong receipt")
    try:
        value = json.loads(raw.decode("utf-8", errors="strict"))
    except RecursionError as exc:
        raise ValueError("nested document") from exc
    (check_note if note else check)(value)
    require(canonical(value) == raw, "noncanonical document")
    return value


def read(path, expected, *, note=False):
    path = Path(path).absolute()
    first = path.lstat()
    require(
        path.resolve(strict=True) == path and stat.S_ISREG(first.st_mode) and first.st_nlink == 1,
        "physical document",
    )
    limit = MAX_NOTE if note else MAX_BOOK
    require(0 < first.st_size <= limit, "document size")
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    last = path.lstat()
    require(
        (first.st_dev, first.st_ino, first.st_size, first.st_mtime_ns, first.st_ctime_ns)
        == (last.st_dev, last.st_ino, last.st_size, last.st_mtime_ns, last.st_ctime_ns)
        and len(raw) == last.st_size,
        "document changed",
    )
    return decode(raw, expected, note=note)


def anchor(book, f, text, offset=0):
    check(book)
    require(positive(f, len(book["rows"])), "outside reviewed cut")
    return check_note(
        {"version": 1, "index": digest(book), "frame": f, "offset": offset, "text": text}
    )


def match(old, note, new):
    """Inputs are validated in memory. Use the CLI with external digests at a trust boundary."""
    from .carry import compare

    check_note(note)
    check(old)
    check(new)
    require(note["index"] == digest(old), "stale note")
    require(note["frame"] <= len(old["rows"]), "outside reviewed cut")
    require(old["show"] == new["show"], "different productions")
    require(old["cut"] != new["cut"] or old == new, "cut label reused")
    return compare(old, note, new)


def transfer(source, source_pin, note, note_pin, destination, destination_pin):
    return match(
        read(source, source_pin),
        read(note, note_pin, note=True),
        read(destination, destination_pin),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("source", "source_pin", "note", "note_pin", "revision", "revision_pin"):
        p.add_argument(name)
    a = p.parse_args()
    report = transfer(a.source, a.source_pin, a.note, a.note_pin, a.revision, a.revision_pin)
    print(json.dumps(report, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
