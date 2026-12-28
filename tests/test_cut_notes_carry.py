"""In-memory controls for the comparison of one externally bound note."""

import json
from copy import deepcopy
from hashlib import sha256

import pytest

from experiments.cut_notes.carry import compare

PLATE = {"roll": "a", "frame": 99999999, "asset": "a" * 64, "picture": "b" * 64, "sound": "c" * 64}
HANDLE = {"roll": "a", "frame": 1, "asset": "1" * 64, "picture": "2" * 64, "sound": "3" * 64}


def _cut(name, *rows):
    return {
        "version": 1,
        "show": "demo",
        "cut": name,
        "delivery": "d" * 64 if name == "first" else "e" * 64,
        "fps": 24,
        "rate": 48000,
        "rows": [row.copy() for row in rows],
    }


def _note(index, frame=1, offset=0):
    payload = json.dumps(index, sort_keys=True, separators=(",", ":")) + "\n"
    return {
        "version": 1,
        "index": sha256(payload.encode()).hexdigest(),
        "frame": frame,
        "offset": offset,
        "text": "private synthetic comment",
    }


def test_move_preserves_offset_and_keeps_the_note_private():
    original = _cut("first", HANDLE, PLATE)
    note = _note(original, frame=2, offset=1999)
    revision = _cut("second", PLATE, HANDLE)
    snapshot = deepcopy((original, note, revision))
    result = compare(original, note, revision)
    assert result == {
        "show": "demo",
        "source": {"roll": "a", "frame": 99999999},
        "offset": 1999,
        "original": {"cut": "first", "frame": 2, "sample": 3999, "count": 1, "frames": [2]},
        "revision": {"cut": "second", "frame": 1, "sample": 1999, "count": 1, "frames": [1]},
        "status": "moved",
        "moved": True,
        "asset_changed": False,
        "picture_changed": False,
        "sound_changed": False,
        "direct_reference": True,
    }
    assert result == compare(original, note | {"text": '{"direct_reference":false}'}, revision)
    result["source"]["frame"] = 3
    assert (original, note, revision) == snapshot


def test_unchanged_note_starts_at_zero_even_with_unrelated_repeats():
    original = _cut("first", PLATE, HANDLE, HANDLE)
    for revision in (deepcopy(original), _cut("second", PLATE)):
        result = compare(original, _note(original), revision)
        assert result["status"] == "unchanged"
        assert result["moved"] is False
        assert result["original"]["sample"] == result["revision"]["sample"] == 0
        assert result["direct_reference"] is True


@pytest.mark.parametrize(
    "changes, status",
    [
        ({"picture"}, "changed"),
        ({"sound"}, "changed"),
        ({"picture", "sound"}, "changed"),
        ({"asset"}, "substituted"),
        ({"asset", "picture"}, "substituted"),
        ({"asset", "sound"}, "substituted"),
        ({"asset", "picture", "sound"}, "substituted"),
    ],
)
@pytest.mark.parametrize("moved", [False, True])
def test_source_picture_and_sound_are_independent(changes, status, moved):
    original = _cut("first", PLATE)
    edited = PLATE | {field: "f" * 64 for field in changes}
    revision = _cut("second", HANDLE, edited) if moved else _cut("second", edited)
    result = compare(original, _note(original, offset=37), revision)
    assert result["status"] == status
    assert result["moved"] is moved
    assert result["revision"]["sample"] == (2037 if moved else 37)
    for field in ("asset", "picture", "sound"):
        assert result[f"{field}_changed"] is (field in changes)
    assert result["direct_reference"] is False


@pytest.mark.parametrize("replacement", [HANDLE, PLATE | {"roll": "b"}, PLATE | {"frame": 2}])
def test_missing_address_never_falls_back_to_position_or_matching_bytes(replacement):
    original = _cut("first", PLATE, HANDLE)
    result = compare(original, _note(original), _cut("second", replacement))
    assert result["status"] == "missing"
    assert result["revision"] == {
        "cut": "second",
        "frame": None,
        "sample": None,
        "count": 0,
        "frames": [],
    }
    for key in ("moved", "asset_changed", "picture_changed", "sound_changed"):
        assert result[key] is None
    assert result["direct_reference"] is False


@pytest.mark.parametrize("before, after", [(True, False), (False, True), (True, True)])
def test_even_one_exact_render_match_cannot_resolve_repeated_addresses(before, after):
    alternate = PLATE | {"picture": "0" * 64}
    original = _cut("first", PLATE, HANDLE, alternate) if before else _cut("first", PLATE)
    revision = _cut("second", PLATE, alternate) if after else _cut("second", PLATE)
    result = compare(original, _note(original), revision)
    assert result["status"] == "ambiguous"
    assert result["original"]["frames"] == ([1, 3] if before else [1])
    assert result["original"]["frame"] == 1
    assert result["revision"]["frames"] == ([1, 2] if after else [1])
    assert result["revision"]["frame"] is result["revision"]["sample"] is None
    assert result["moved"] is result["picture_changed"] is result["sound_changed"] is None
    assert result["asset_changed"] is False
    assert result["direct_reference"] is False


def test_same_cut_and_identical_bytes_do_not_override_repeats():
    original = _cut("first", PLATE, PLATE)
    note = _note(original, frame=2)
    result = compare(original, note, original)
    assert result["status"] == "ambiguous"
    assert result["original"]["frame"] == 2
    assert result["revision"]["frame"] is None
    assert result["direct_reference"] is False

    removed = compare(original, note, _cut("second", HANDLE))
    assert removed["status"] == "missing"
    assert removed["original"]["frames"] == [1, 2]
    assert removed["revision"]["count"] == 0
    assert removed["direct_reference"] is False


def test_full_length_repeats_keep_exact_counts_and_report_a_shared_asset_change():
    original = _cut("first", *([PLATE] * 1440))
    revision = _cut("second", *([PLATE | {"asset": "f" * 64}] * 1440))
    result = compare(original, _note(original, frame=1440, offset=1999), revision)
    assert result["status"] == "ambiguous"
    assert result["original"]["frame"] == 1440
    assert result["original"]["sample"] == 2_879_999
    for side in ("original", "revision"):
        assert result[side]["count"] == 1440
        assert result[side]["frames"] == list(range(1, 17))
    assert result["asset_changed"] is True
    assert result["revision"]["frame"] is None
    assert result["direct_reference"] is False


@pytest.mark.parametrize(
    "revision",
    [
        _cut("second", PLATE) | {"show": "other"},
        _cut("first", PLATE) | {"delivery": "f" * 64},
        _cut("first", PLATE, HANDLE),
    ],
)
def test_reject_cross_show_and_conflicting_cut_names(revision):
    original = _cut("first", PLATE)
    with pytest.raises(ValueError):
        compare(original, _note(original), revision)


@pytest.mark.parametrize("frame", [False, True, 1.0, -1, 0, 2])
def test_note_must_exist_in_the_original_even_if_revision_is_longer(frame):
    original = _cut("first", PLATE)
    with pytest.raises(ValueError):
        compare(original, _note(original, frame=frame), _cut("second", HANDLE, PLATE))


@pytest.mark.parametrize("offset", [False, 0.0, -1, 2000])
def test_offset_cannot_spill_into_another_interval(offset):
    original = _cut("first", PLATE, HANDLE)
    with pytest.raises(ValueError):
        compare(original, _note(original, offset=offset), original)
