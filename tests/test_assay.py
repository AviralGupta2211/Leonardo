"""Exact comparator parity on noise, repeated edges, ties and temporal sign changes."""

import hashlib
import json
import random
import shutil
import sys
from pathlib import Path

import pytest
from PIL import Image

from experiments import assay, assay_study
from experiments import take_metrics as tm


@pytest.fixture(scope="module")
def fn():
    if sys.platform not in ("darwin", "linux") or not shutil.which("c++"):
        pytest.skip("Native comparator requires a POSIX C++17 compiler")
    with assay.compile_kernel() as (kernel, meta):
        assert meta["cpp"] == assay.digest(assay.CPP) and meta["build_s"] > 0
        yield kernel


@pytest.mark.parametrize("size", list(tm._SIZES.values()))
@pytest.mark.parametrize("threads", [1, 4, 15])
def test_exact(fn, size, threads):
    count = size[0] * size[1]
    rng = random.Random(321)
    black = bytes(count * 3)
    white = bytes([255]) * (count * 3)
    # The last row of 360p and 1080p contains partial 16x8 tiles.
    marked = bytearray(black)
    # Two tiles tie in G and B at the bottom right. G of the leftmost must win.
    for y in range(((size[1] - 1) // 16) * 16, size[1]):
        for x in range(size[0] - 32, size[0]):
            off = 3 * (y * size[0] + x)
            marked[off + 1 : off + 3] = b"\xfe\xfe"
    stream = [
        (black, black),
        (black, white),
        (white, black),
        (black, bytes(marked)),
        (rng.randbytes(len(black)), rng.randbytes(len(black))),
        (black, b"\xff\x00\x02\x00\x01\x01" * (count // 2)),
    ]
    prev = None
    with assay.sequence(fn, size, threads) as measure:
        for i, (a, b) in enumerate(stream, 1):
            images = [Image.frombytes("RGB", size, r) for r in (a, b)]
            expected, prev = tm._measure(i, *images, prev)
            assert measure(i, a, b) == expected
            if i == 3:
                assert expected["temporal_mae"] == 2
            if i == 4:
                assert expected["worst_tile_channel"] == "G"
                assert expected["worst_tile_xyxy"][0] == size[0] - 32


def test_order_lengths_and_ownership(fn):
    size = (640, 360)
    data = bytes(640 * 360 * 3)
    for invalid in ([], (8, 16), (640.0, 360), (640, 359)):
        with pytest.raises(ValueError, match="size"), assay.sequence(fn, invalid):
            pass
    for n in (0, 17, True, 2.0):
        with pytest.raises(ValueError, match="thread"), assay.sequence(fn, size, n):
            pass
    with assay.sequence(fn, size) as score:
        for invalid in [0, 2, 1.0, True]:
            with pytest.raises(ValueError, match="order"):
                score(invalid, data, data)
        for invalid in (bytearray(data), data[:-1], data + b"\x00"):
            with pytest.raises(ValueError, match="size"):
                score(1, invalid, data)
        assert score(1, data, data)["temporal_mae"] is None
        with pytest.raises(ValueError, match="order"):
            score(1, data, data)
        assert score(2, data, data)["temporal_mae"] == 0


def test_receipt_pinning(tmp_path):
    hashes = [hashlib.sha256(bytes([i])).hexdigest() for i in range(96)]
    movie = {
        "shot": "edit",
        "project": "x",
        "sink": {"movie_sha256": "m", "rgb_sha256": hashes, "decoded_rgb_sha256": hashes},
    }
    report = tmp_path / "result.json"
    report.write_text(json.dumps(movie))
    pin = {
        "movie_receipt": assay.digest(report),
        "movie": "m",
        "shot": "edit",
        "project": "x",
        "rgb_sha256": hashes,
    }
    assert assay_study.binding(tmp_path, pin) == movie["sink"]
    for k, v in (
        ("shot", "original"),
        ("movie", "other"),
        ("project", "changed"),
        ("rgb_sha256", hashes[::-1]),
        ("rgb_sha256", hashes[:-1]),
        ("rgb_sha256", hashes[1:] + hashes[1:2]),
    ):
        with pytest.raises(ValueError):
            assay_study.binding(tmp_path, {**pin, k: v})
    report.write_text(json.dumps(movie) + " ")
    with pytest.raises(ValueError, match="receipt"):
        assay_study.binding(tmp_path, pin)


def test_comparison_refuses_mismatch_before_decode():
    a = Path("."), {"shot": "original", "project": "x"}
    for b in (a, (a[0], {"shot": "edit", "project": "y"})):
        with pytest.raises(ValueError, match="independent"):
            assay_study.compare(a, b, None)


def test_failed_band_seals_history_when_another_band_is_busy():
    from threading import Event

    active, release = Event(), Event()
    called = []

    def fail_or_delay(a, b, w, h, start, *args):
        called.append(start)
        if start:
            active.set()
            assert release.wait(timeout=5)
            return 0
        assert active.wait(timeout=5)
        return -1

    buf = bytes(640 * 360 * 3)
    with assay.sequence(fail_or_delay, (640, 360), workers=2) as score:
        try:
            with pytest.raises(ValueError, match="measurement band"):
                score(1, buf, buf)
            for f in (-1, 0, 1, 2):
                with pytest.raises(ValueError, match="order"):
                    score(f, buf, buf)
            assert len(called) == 2
        finally:
            release.set()
