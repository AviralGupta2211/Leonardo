"""Synthetic owner records and browser votes for blind motion review."""

import hashlib
import json

import pytest

from experiments.screening.ballot import decode

OWNER = {
    "id": "ab" * 16,
    "frames": 24,
    "order": {"A": "first", "B": "second"},
    "sources": {"first": "1" * 64, "second": "2" * 64},
    "nonce": "cd" * 32,
}
NOTE = {"take": "A", "frame": 1, "sample": 0, "category": "motion", "text": "Early recoil"}


def _json(value):
    return json.dumps(value).encode()


KEY = _json(OWNER)


def _vote(key=KEY, **changes):
    return {
        "id": OWNER["id"],
        "commitment": hashlib.sha256(key).hexdigest(),
        "frames": OWNER["frames"],
        "reviewer": "person",
        "viewed": ["A", "B"],
        "choice": "A",
        "reason": "Clearer motion",
        "notes": [],
        **changes,
    }


@pytest.mark.parametrize(
    "choice,expected", [("A", "second"), ("B", "first"), ("tie", "tie"), ("neither", "neither")]
)
def test_reversed_order_maps_each_note_and_returns_only_review_fields(choice, expected):
    key = _json({**OWNER, "frames": 1440, "order": {"A": "second", "B": "first"}})
    last = {**NOTE, "take": "B", "frame": 1440, "sample": 2_878_000, "category": "sound"}
    vote = _vote(
        key,
        frames=1440,
        reviewer="agent",
        viewed=["B", "A"],
        choice=choice,
        reason=" 確認 🎬 ",
        notes=[NOTE, last],
    )
    result = decode(key, json.dumps(vote, ensure_ascii=False).encode())
    assert result == {
        "id": OWNER["id"],
        "reviewer": "agent",
        "choice": expected,
        "reason": " 確認 🎬 ",
        "notes": [{**NOTE, "take": "second"}, {**last, "take": "first"}],
    }
    assert json.loads(_json(result)) == result


def test_commitment_uses_original_bytes_even_for_empty_notes():
    key = _json({**OWNER, "frames": 2})
    vote = _json(_vote(key, frames=2))
    assert decode(key, vote)["choice"] == "first"
    with pytest.raises(ValueError):
        decode(key + b"\n", vote)
    assert decode(key + b"\n", _json(_vote(key + b"\n", frames=2)))["notes"] == []


def test_maximum_escaped_text_and_note_count():
    notes = [
        {**NOTE, "category": category, "text": "🎬" * 500}
        for category in ("look", "motion", "sound", "cut", "other")
    ] * 20
    result = decode(KEY, _json(_vote(reason="🎬" * 1000, notes=notes)))
    assert result["notes"] == [{**note, "take": "first"} for note in notes]


@pytest.mark.parametrize(
    "changes",
    [
        {"id": "A" * 32},
        {"id": "1" * 31},
        {"nonce": "g" * 64},
        {"nonce": None},
        {"frames": True},
        {"frames": 24.0},
        {"frames": 1},
        {"frames": 1441},
        {"order": {"A": "first", "B": "first"}},
        {"order": ["first", "second"]},
        {"order": {**OWNER["order"], "C": "third"}},
        {"sources": {"first": "a" * 64, "second": "a" * 64}},
        {"sources": {**OWNER["sources"], "first": "F" * 64}},
        {"sources": {**OWNER["sources"], "second": "a" * 63}},
        {"sources": {**OWNER["sources"], "first": []}},
        {"sources": {**OWNER["sources"], "extra": "a" * 64}},
        {"extra": None},
    ],
)
def test_reject_invalid_owner_even_when_vote_matches(changes):
    owner = {**OWNER, **changes}
    key = _json(owner)
    with pytest.raises(ValueError):
        decode(key, _json(_vote(key, id=owner["id"], frames=owner["frames"])))


@pytest.mark.parametrize(
    "changes",
    [
        {"id": "d" * 32},
        {"commitment": "0" * 64},
        {"commitment": []},
        {"frames": 23},
        {"frames": 24.0},
        {"reviewer": "human"},
        {"reviewer": {}},
        {"viewed": ["A"]},
        {"viewed": ["B", "B"]},
        {"viewed": ["A", "B", "A"]},
        {"viewed": "AB"},
        {"viewed": [["A"], "B"]},
        {"choice": "first"},
        {"choice": []},
        {"reason": " \n\t"},
        {"reason": "x" * 1001},
        {"reason": 1},
        {"reason": "\ud800"},
        {"notes": {}},
        {"notes": [None]},
        {"notes": [NOTE] * 101},
        {"nonce": OWNER["nonce"]},
    ],
)
def test_reject_invalid_vote(changes):
    with pytest.raises(ValueError):
        decode(KEY, _json(_vote(**changes)))


@pytest.mark.parametrize(
    "changes",
    [
        {"take": "first"},
        {"take": {}},
        {"category": "audio"},
        {"category": []},
        {"frame": True},
        {"frame": 1.0},
        {"frame": 0, "sample": -2000},
        {"frame": 25, "sample": 48000},
        {"frame": 2, "sample": 1999},
        {"sample": False},
        {"sample": 0.0},
        {"sample": float("nan")},
        {"sample": None},
        {"text": " \u2003 "},
        {"text": "x" * 501},
        {"text": []},
        {"path": "extra"},
    ],
)
def test_reject_invalid_note_after_valid_note(changes):
    with pytest.raises(ValueError):
        decode(KEY, _json(_vote(notes=[NOTE, {**NOTE, **changes}])))


def test_reject_missing_fields():
    key = _json({k: v for k, v in OWNER.items() if k != "nonce"})
    with pytest.raises(ValueError):
        decode(key, _json(_vote(key)))
    vote = _vote()
    del vote["notes"]
    with pytest.raises(ValueError):
        decode(KEY, _json(vote))
    note = NOTE.copy()
    del note["sample"]
    with pytest.raises(ValueError):
        decode(KEY, _json(_vote(notes=[note])))


def test_reject_shadowed_fields_including_nested_objects():
    key = KEY.replace(b'"A":', b'"A": "second", "A":')
    with pytest.raises(ValueError):
        decode(key, _json(_vote(key)))
    vote = _json(_vote(notes=[NOTE]))
    for field in (b'"choice":', b'"frame":'):
        with pytest.raises(ValueError):
            decode(KEY, vote.replace(field, field + b" null, " + field))


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "{}",
        b"\xff",
        b"[]",
        b"null",
        b"{",
        b"{}{}",
        b"[" * 1500 + b"]" * 1500,
    ],
)
def test_reject_malformed_inputs(bad):
    with pytest.raises(ValueError):
        decode(bad, _json(_vote()))
    with pytest.raises(ValueError):
        decode(KEY, bad)


def test_require_bounded_utf8_bytes():
    vote = _json(_vote())
    with pytest.raises(ValueError):
        decode(KEY.decode(), vote)
    with pytest.raises(ValueError):
        decode(KEY, vote.decode())
    for key in (KEY.decode().encode("utf-16"), KEY + b" " * 4096):
        with pytest.raises(ValueError):
            decode(key, _json(_vote(key)))
    for raw in (vote.decode().encode("utf-16"), vote + b" " * 1024**2):
        with pytest.raises(ValueError):
            decode(KEY, raw)
