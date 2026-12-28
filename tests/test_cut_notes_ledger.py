"""All cue sheets and editorial words here are synthetic."""

import copy
import hashlib
import os

import pytest

from experiments.cut_notes import ledger


def book():
    return {
        "version": 1,
        "fps": 24,
        "rate": 48000,
        "show": "synthetic",
        "cut": "cut1",
        "delivery": "d" * 64,
        "rows": [
            {"roll": "stage", "frame": i, "asset": "a" * 64, "picture": "b" * 64, "sound": "c" * 64}
            for i in (2, 3, 5, 3)
        ],
    }


def sign(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.mark.parametrize(
    "field,bad",
    [
        ("cut", ""),
        ("version", True),
        ("version", 1.0),
        ("fps", 25),
        ("rate", "48000"),
        ("delivery", "A" * 64),
        ("show", "A"),
        ("show", "bad\n"),
        ("cut", "x" * 49),
        ("rows", []),
        ("rows", {}),
        ("rows", [None]),
        ("rows", ()),
        ("path", "/tmp/age"),
    ],
)
def test_index_schema(field, bad):
    with pytest.raises(ValueError):
        ledger.check({**book(), field: bad})


@pytest.mark.parametrize(
    "field,bad",
    [
        ("frame", True),
        ("frame", 0),
        ("frame", 100_000_000),
        ("roll", "é"),
        ("roll", "../stage"),
        ("sound", False),
        ("asset", "e" * 65),
        ("picture", "g" * 64),
        ("other", 1),
    ],
)
def test_row_schema(field, bad):
    q = book()
    q["rows"][0][field] = bad
    with pytest.raises(ValueError):
        ledger.check(q)


def test_handles_and_repeats():
    q = book()
    q["rows"][-1]["sound"] = "e" * 64
    q["rows"][-1]["picture"] = "f" * 64
    assert ledger.check(q) == q
    q["rows"][-1]["asset"] = "e" * 64
    with pytest.raises(ValueError, match="contradictory"):
        ledger.check(q)


def test_exact_capacity():
    q = book()
    row = dict(q["rows"][0], frame=99999999, roll="z" * 48)
    q["rows"] = [row] * 1440
    raw = ledger.canonical(q)
    assert len(raw) <= ledger.MAX_BOOK
    assert ledger.decode(raw, sign(raw)) == q
    note = ledger.anchor(q, 1440, "😄" * 1200, 1999)
    assert ledger.decode(ledger.canonical(note), ledger.digest(note), note=True) == note
    q["rows"].append(row)
    with pytest.raises(ValueError):
        ledger.check(q)


@pytest.mark.parametrize(
    "field,bad",
    [
        ("version", False),
        ("frame", -1),
        ("frame", 1441),
        ("offset", 2000),
        ("offset", 0.0),
        ("offset", -1),
        ("offset", True),
        ("text", None),
        ("text", {}),
        ("text", "   "),
        ("text", "a" * 1201),
        ("text", "F\0"),
        ("text", "a\u202e"),
        ("text", "x\ud800"),
        ("text", "\t"),
        ("text", "\u2069"),
        ("index", "0" * 63),
        ("alt", 5),
    ],
)
def test_note_schema(field, bad):
    mark = ledger.anchor(book(), 4, "a")
    mark[field] = bad
    with pytest.raises(ValueError):
        ledger.check_note(mark)


def test_external_bytes_checked_before_parse(tmp_path):
    path = tmp_path.resolve() / "read"
    q = book()
    text = "</script>\n🌐 $('#thing')\n<video>"
    note = ledger.anchor(q, 1, text)
    data = ledger.canonical(note)
    assert ledger.digest(note) == sign(data)
    assert data.endswith(b"\n") and b"\\n" in data
    path.write_bytes(data)
    assert ledger.read(path, sign(data), note=True) == note
    with pytest.raises(ValueError, match="receipt"):
        ledger.read(path, ledger.digest(q), note=True)
    with pytest.raises(ValueError):
        ledger.read(path, sign(data))
    for bad in (
        data + b"\n",
        data[:-1],
        b"\xff",
        b"[]",
        data.replace(b'{"frame":', b'{"frame":2,"frame":'),
        b"[" * 1600 + b"]" * 1600,
    ):
        with pytest.raises(ValueError):
            ledger.decode(bad, sign(bad), note=True)


def test_origin_is_pinned():
    q = book()
    mark = ledger.anchor(q, 2, "note", 1999)
    r = copy.deepcopy(q)
    r["cut"] = "two"
    with pytest.raises(ValueError, match="stale"):
        ledger.match(r, mark, q)
    with pytest.raises(ValueError, match="productions"):
        ledger.match(q, mark, {**r, "show": "other"})
    with pytest.raises(ValueError, match="reused"):
        ledger.match(q, mark, {**q, "delivery": "0" * 64})
    with pytest.raises(ValueError, match="outside"):
        ledger.match(q, {**mark, "frame": 5}, r)
    with pytest.raises(ValueError):
        ledger.anchor(q, 5, "not here")


def test_document_alias(tmp_path):
    root = tmp_path.resolve()
    source = root / "book"
    body = ledger.canonical(book())
    source.write_bytes(body)
    alias = root / "symlink"
    alias.symlink_to(source)
    with pytest.raises(ValueError, match="physical"):
        ledger.read(alias, sign(body))
    os.link(source, root / "another")
    with pytest.raises(ValueError, match="physical"):
        ledger.read(source, sign(body))
    big = root / "big"
    big.write_bytes(b"x" * (ledger.MAX_NOTE + 1))
    with pytest.raises(ValueError, match="size"):
        ledger.read(big, "0" * 64, note=True)


def test_cli_receipts(tmp_path, capsys, monkeypatch):
    root = tmp_path.resolve()
    origin = book()
    rev = {**origin, "cut": "second", "rows": origin["rows"][1:]}
    note = ledger.anchor(origin, 3, "Keep private.", 1998)
    cli = ["tool"]
    for name, item in zip(["origin", "note", "revision"], (origin, note, rev), strict=True):
        path = root / name
        path.write_bytes(ledger.canonical(item))
        cli.extend((str(path), ledger.digest(item)))
    assert ledger.transfer(*cli[1:]) == ledger.match(origin, note, rev)
    monkeypatch.setattr("sys.argv", cli)
    ledger.main()
    out = capsys.readouterr().out
    assert "Keep private." not in out
    for i in (2, 4, 6):
        with pytest.raises(ValueError, match="receipt"):
            ledger.transfer(*(cli[1:i] + ["0" * 64] + cli[i + 1 :]))
