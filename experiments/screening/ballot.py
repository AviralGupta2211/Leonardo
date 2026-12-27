"""Validate and unblind a single motion review using the owner's private key."""

import hashlib
import json
import re

_SAMPLES_PER_FRAME = 48_000 // 24


def _unique(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("duplicate JSON field")
    return record


def _load(raw, limit, name):
    if type(raw) is not bytes or len(raw) > limit:
        raise ValueError(f"expected at most {limit} bytes for {name}")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise ValueError(f"invalid {name} JSON") from None


def _fields(record, expected, name):
    if not isinstance(record, dict) or record.keys() != expected:
        raise ValueError(f"invalid {name} fields")


def _hex(value, length=64):
    return (
        isinstance(value, str)
        and len(value) == length
        and re.fullmatch("[0-9a-f]+", value) is not None
    )


def _text(value, limit):
    if not isinstance(value, str) or len(value) > limit or not value.strip():
        raise ValueError(f"expected nonblank text up to {limit} characters")
    if re.search(r"[\ud800-\udfff]", value):
        raise ValueError("unpaired surrogate in review text")


def _owner(key):
    owner = _load(key, 4096, "key")
    _fields(owner, {"id", "frames", "order", "sources", "nonce"}, "key")
    if not _hex(owner["id"], 32) or not _hex(owner["nonce"]):
        raise ValueError("invalid session id or nonce")
    if type(owner["frames"]) is not int or not 2 <= owner["frames"] <= 1440:
        raise ValueError("invalid frame count")
    if owner["order"] not in ({"A": "first", "B": "second"}, {"A": "second", "B": "first"}):
        raise ValueError("invalid take order")
    sources = owner["sources"]
    _fields(sources, {"first", "second"}, "source")
    first, second = sources["first"], sources["second"]
    if not _hex(first) or not _hex(second) or first == second:
        raise ValueError("expected two distinct source digests")
    return owner


def _note(note, order, frames):
    _fields(note, {"take", "frame", "sample", "category", "text"}, "note")
    if note["take"] not in ("A", "B"):
        raise ValueError("invalid note take")
    frame, sample = note["frame"], note["sample"]
    if type(frame) is not int or not 1 <= frame <= frames:
        raise ValueError("invalid note frame")
    if type(sample) is not int or sample != (frame - 1) * _SAMPLES_PER_FRAME:
        raise ValueError("invalid note sample")
    if note["category"] not in ("look", "motion", "sound", "cut", "other"):
        raise ValueError("invalid note category")
    _text(note["text"], 500)
    return {**note, "take": order[note["take"]]}


def decode(key: bytes, vote: bytes) -> dict:
    """Map a vote and its notes to source order or raise ValueError.

    Supply the exact UTF-8 key bytes (up to 4 KiB) and the downloaded vote (up to
    1 MiB). The reviewer attests to viewing both takes. No media is inspected.
    """
    owner = _owner(key)
    # Allow even 100 full notes with every non-BMP character escaped as a surrogate pair.
    review = _load(vote, 1024 * 1024, "vote")
    fields = {"id", "commitment", "frames", "reviewer", "viewed", "choice", "reason", "notes"}
    _fields(review, fields, "vote")
    if review["id"] != owner["id"] or review["commitment"] != hashlib.sha256(key).hexdigest():
        raise ValueError("vote does not match the key")
    if type(review["frames"]) is not int or review["frames"] != owner["frames"]:
        raise ValueError("vote frame count does not match the key")
    if review["reviewer"] not in ("person", "agent"):
        raise ValueError("invalid reviewer")
    if review["viewed"] not in (["A", "B"], ["B", "A"]):
        raise ValueError("expected both takes to be reviewed")
    choice = review["choice"]
    if choice not in ("A", "B", "tie", "neither"):
        raise ValueError("invalid choice")
    _text(review["reason"], 1000)
    notes = review["notes"]
    if not isinstance(notes, list) or len(notes) > 100:
        raise ValueError("expected a list of at most 100 notes")
    order = owner["order"]
    return {
        "id": owner["id"],
        "reviewer": review["reviewer"],
        "choice": order.get(choice, choice),
        "reason": review["reason"],
        "notes": [_note(note, order, owner["frames"]) for note in notes],
    }
