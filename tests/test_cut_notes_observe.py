"""Private temporary files with synthetic marker bytes only."""

import hashlib
import importlib.util
import os
import wave
from collections import Counter
from pathlib import Path, PurePath

import pytest

_MODULE = Path(__file__).resolve().parents[1] / "experiments" / "cut_notes" / "observe.py"
_SPEC = importlib.util.spec_from_file_location("cut_notes_observe", _MODULE)
assert _SPEC is not None and _SPEC.loader is not None
observe = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(observe)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _wave(path, pcm):
    with wave.open(str(path), "wb") as output:
        output.setparams((2, 2, 48_000, 0, "NONE", "not compressed"))
        output.writeframes(pcm)


@pytest.fixture
def files(tmp_path):
    root = tmp_path.resolve()
    movie, mix, plate, still = (root / name for name in ("movie", "mix", "plate", "still"))
    movie.write_bytes(b"delivery")
    _wave(mix, bytes(8000))
    plate.write_bytes(b"source")
    still.write_bytes(b"final")
    return movie, mix, plate, still


def _capture(movie, mix, plate, still):
    return observe.capture("show", "cut", movie, mix, [("roll", 1, plate, still)])


def test_byte_identities_and_stereo_boundary(files):
    movie, mix, plate, still = files
    second = still.with_name("second")
    second.write_bytes(b"title")
    left = bytes(7996) + b"\x01\x02\x03\x04"
    right = b"\x05\x06\x07\x08" + bytes(7996)
    _wave(mix, left + right)
    slots = [("r-1", 99_999_999, plate, still), ("r-1", 99_999_999, plate, second)]
    original = slots.copy()
    inputs = {path: path.read_bytes() for path in (*files, second)}

    result = observe.capture("s" * 48, "cut_1", movie, mix, slots)
    assert result == {
        "version": 1,
        "show": "s" * 48,
        "cut": "cut_1",
        "delivery": _sha(b"delivery"),
        "fps": 24,
        "rate": 48_000,
        "rows": [
            {
                "roll": "r-1",
                "frame": 99_999_999,
                "asset": _sha(b"source"),
                "picture": _sha(b"final"),
                "sound": _sha(left),
            },
            {
                "roll": "r-1",
                "frame": 99_999_999,
                "asset": _sha(b"source"),
                "picture": _sha(b"title"),
                "sound": _sha(right),
            },
        ],
    }
    assert slots == original
    assert {path: path.read_bytes() for path in inputs} == inputs


def test_source_by_digest_and_address(files):
    movie, mix, plate, still = files
    copy = plate.with_name("copy")
    copy.write_bytes(plate.read_bytes())
    _wave(mix, bytes(16_000))
    slots = [("r", 1, plate, still), ("r", 1, copy, still)]
    rows = observe.capture("s", "c", movie, mix, slots)["rows"]
    assert rows[0] == rows[1] and rows[0] is not rows[1]
    copy.write_bytes(b"changed")
    with pytest.raises(ValueError):
        observe.capture("s", "c", movie, mix, slots)
    slots[1] = ("other", 1, copy, still)
    assert observe.capture("s", "c", movie, mix, slots)["rows"][1]["asset"] == _sha(b"changed")


def test_full_cut_hashes_repeated_inputs_once(files, monkeypatch):
    movie, mix, plate, still = files
    _wave(mix, bytes(8000 * 1440))
    sizes = Counter()
    digest = observe._digest

    def counted(stream, size):
        sizes[size] += 1
        return digest(stream, size)

    monkeypatch.setattr(observe, "_digest", counted)
    slots = [("r", 1, plate, still)] * 1440
    assert len(observe.capture("s", "c", movie, mix, slots)["rows"]) == 1440
    assert sizes == Counter({8000: 1440, 8: 1, 6: 1, 5: 1})


@pytest.mark.parametrize("bad", ["", "Upper", "1a", "a.", "a\n", "aß", "x" * 49, None, True])
def test_strict_slugs(files, bad):
    movie, mix, plate, still = files
    for show, cut, roll in ((bad, "c", "r"), ("s", bad, "r"), ("s", "c", bad)):
        with pytest.raises(ValueError):
            observe.capture(show, cut, movie, mix, [(roll, 1, plate, still)])


@pytest.mark.parametrize("bad", [True, False, 1.0, "1", 0, -1, 100_000_000, None])
def test_source_frame(files, bad):
    movie, mix, plate, still = files
    with pytest.raises(ValueError):
        observe.capture("s", "c", movie, mix, [("r", bad, plate, still)])


def test_exact_exposure_shape(files):
    movie, mix, plate, still = files
    slot = ("r", 1, plate, still)
    for bad in (None, [], (slot,), [slot] * 1441, [list(slot)], [slot[:-1]], [(*slot, "extra")]):
        with pytest.raises(ValueError):
            observe.capture("s", "c", movie, mix, bad)


def test_only_exact_producer_header(files):
    _, mix, _, _ = files
    good = mix.read_bytes()
    for offset in range(44):
        bad = bytearray(good)
        bad[offset] ^= 1
        mix.write_bytes(bad)
        with pytest.raises(ValueError):
            _capture(*files)


@pytest.mark.parametrize("delta", [-4, 4, 8000])
def test_reject_wrong_sample_count_even_with_consistent_header(files, delta):
    _wave(files[1], bytes(8000 + delta))
    with pytest.raises(ValueError):
        _capture(*files)


def test_trailing_or_truncated_bytes(files):
    mix = files[1]
    good = mix.read_bytes()
    for data in (good[:-1], good + b"\x00", good[:43], b""):
        mix.write_bytes(data)
        with pytest.raises(ValueError):
            _capture(*files)


@pytest.mark.parametrize("index", range(4))
def test_require_physical_absolute_paths(files, index):
    path = files[index]
    root = path.parent
    link = root / "alias"
    link.symlink_to(path)
    ancestor = root / "linked-directory"
    ancestor.symlink_to(root, target_is_directory=True)
    fifo = root / "pipe"
    os.mkfifo(fifo)
    for bad in (
        None,
        str(path),
        PurePath(path),
        Path(path.name),
        root / ".." / root.name / path.name,
        root / "absent",
        root / "bad\x00name",
        root,
        path / "child",
        link,
        ancestor / path.name,
        fifo,
    ):
        args = list(files)
        args[index] = bad
        with pytest.raises(ValueError):
            _capture(*args)
    path.write_bytes(b"")
    with pytest.raises(ValueError):
        _capture(*files)


def test_no_hardlinks_or_shared_roles(files):
    movie, mix, plate, still = files
    with pytest.raises(ValueError):
        _capture(movie, mix, plate, plate)
    still.with_name("extra").hardlink_to(still)
    with pytest.raises(ValueError):
        _capture(*files)


def test_file_and_aggregate_limits(files, monkeypatch):
    movie, _, plate, _ = files
    total = sum(path.stat().st_size for path in files)
    for name, limit in (
        ("_MOVIE_LIMIT", movie.stat().st_size),
        ("_STILL_LIMIT", plate.stat().st_size),
        ("_TOTAL_LIMIT", total),
    ):
        monkeypatch.setattr(observe, name, limit)
        _capture(*files)
        monkeypatch.setattr(observe, name, limit - 1)
        with pytest.raises(ValueError):
            _capture(*files)
        monkeypatch.setattr(observe, name, limit)


def test_budget_covers_all_unique_inputs_before_hashing(files, monkeypatch):
    def unexpected_digest(stream, size):
        pytest.fail("hashed content before checking the full cut size")

    monkeypatch.setattr(observe, "_TOTAL_LIMIT", sum(p.stat().st_size for p in files) - 1)
    monkeypatch.setattr(observe, "_digest", unexpected_digest)
    with pytest.raises(ValueError):
        _capture(*files)


def test_reject_replacement_of_a_pending_file(files, monkeypatch):
    movie, mix, _, _ = files
    digest = observe._digest

    def changing(stream, size):
        if os.path.samestat(os.fstat(stream.fileno()), mix.stat()):
            replacement = movie.with_name("new")
            replacement.write_bytes(b"switched")
            replacement.replace(movie)
        elif os.path.samestat(os.fstat(stream.fileno()), movie.stat()):
            pytest.fail("hashed a replacement without checking its original stamp")
        return digest(stream, size)

    monkeypatch.setattr(observe, "_digest", changing)
    with pytest.raises(ValueError):
        _capture(*files)


@pytest.mark.parametrize("change", ["grow", "rewrite", "replace_earlier"])
def test_reject_changes_during_capture(files, monkeypatch, change):
    movie, mix, _, _ = files
    digest = observe._digest

    def changing(stream, size):
        value = digest(stream, size)
        if os.path.samestat(os.fstat(stream.fileno()), movie.stat()):
            if change == "grow":
                movie.write_bytes(b"delivery+")
            elif change == "rewrite":
                mtime = movie.stat().st_mtime_ns + 1_000_000_000
                movie.write_bytes(b"modified")
                os.utime(movie, ns=(mtime, mtime))
            else:
                replacement = mix.with_name("new")
                replacement.write_bytes(mix.read_bytes())
                replacement.replace(mix)
        return value

    monkeypatch.setattr(observe, "_digest", changing)
    with pytest.raises(ValueError):
        _capture(*files)
