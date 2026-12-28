"""Locate one note in two validated cut indexes without authorizing an edit."""

_SAMPLES_PER_FRAME = 2_000
_FRAME_LIMIT = 16


def _occurrences(index: dict, source: dict) -> list[int]:
    return [
        position
        for position, row in enumerate(index["rows"], start=1)
        if row["roll"] == source["roll"] and row["frame"] == source["frame"]
    ]


def _location(cut: str, frames: list[int], frame: int | None, offset: int) -> dict:
    return {
        "cut": cut,
        "frame": frame,
        "sample": None if frame is None else (frame - 1) * _SAMPLES_PER_FRAME + offset,
        "count": len(frames),
        "frames": frames[:_FRAME_LIMIT],
    }


def compare(original: dict, note: dict, revision: dict) -> dict:
    """Compare externally pinned inputs after validation and binding note.index to original.

    Each cut lists the first 16 one-based timeline frames at the source address
    and their full count. Samples are zero-based per channel. A missing address
    takes precedence over repeats in the original. Repeats in either cut block
    pairing even if the finished bytes single out one candidate.

    For a unique pair, moved describes the address even if its asset changed.
    Substitution takes precedence over picture or sound changes, which in turn
    take precedence over movement. A direct reference requires matching bytes
    for all three fields and conveys no human approval.
    """
    if original["show"] != revision["show"]:
        raise ValueError("different shows")
    if original["cut"] == revision["cut"] and original != revision:
        raise ValueError("conflicting indexes for the same cut")

    frame, offset = note["frame"], note["offset"]
    if type(frame) is not int or not 1 <= frame <= len(original["rows"]):
        raise ValueError("note frame outside original cut")
    if type(offset) is not int or not 0 <= offset < _SAMPLES_PER_FRAME:
        raise ValueError("note offset outside frame")

    source = original["rows"][frame - 1]
    before = _occurrences(original, source)
    after = _occurrences(revision, source)
    target = None
    moved = asset_changed = picture_changed = sound_changed = None
    if not after:
        status = "missing"
    else:
        # All occurrences at a validated address share one asset per cut.
        # Their finished pictures and mixes can differ independently.
        asset_changed = any(revision["rows"][i - 1]["asset"] != source["asset"] for i in after)
        if len(before) != 1 or len(after) != 1:
            status = "ambiguous"
        else:
            (target,) = after
            row = revision["rows"][target - 1]
            moved = target != frame
            picture_changed = row["picture"] != source["picture"]
            sound_changed = row["sound"] != source["sound"]
            if asset_changed:
                status = "substituted"
            elif picture_changed or sound_changed:
                status = "changed"
            else:
                status = "moved" if moved else "unchanged"

    return {
        "show": original["show"],
        "source": {"roll": source["roll"], "frame": source["frame"]},
        "offset": offset,
        "original": _location(original["cut"], before, frame, offset),
        "revision": _location(revision["cut"], after, target, offset),
        "status": status,
        "moved": moved,
        "asset_changed": asset_changed,
        "picture_changed": picture_changed,
        "sound_changed": sound_changed,
        "direct_reference": status in ("moved", "unchanged"),
    }
