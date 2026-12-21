"""Synthetic float passes have exact oracle bytes, including signed zero."""

import hashlib

import pytest

from experiments import interval_film as film


def _pack(w, h, sample):
    return b"".join(sample(x, y) for y in range(h) for x in range(w))


@pytest.mark.parametrize("rect", [(1, 2, 6, 6), (0, 0, 5, 4), (4, 3, 9, 7), (0, 0, 9, 7)])
def test_full_linear_matches_external_oracle(rect):
    x0, y0, x1, y1 = rect
    data, oracle = {}, []
    for i, name in enumerate(film.PASSES):
        dark = film.PIXEL.pack(0.03125, -0.0, 0.125)
        mark = film.PIXEL.pack(150.0, -0.000037, i)

        def sample(x, y, dark=dark, mark=mark):
            return mark if (x, y) == (x0 + 1, y0 + 2) else dark

        data[name] = _pack(x1 - x0, y1 - y0, lambda x, y, s=sample: s(x0 + x, y0 + y))
        oracle.append(_pack(9, 7, sample))
    packed, hashes, sky = film.assemble(data, rect, (9, 7), {})
    assert packed == oracle
    assert list(hashes.values()) == [hashlib.sha256(b).hexdigest() for b in oracle]
    # A new clear pose must restore every pixel, including the old mark.
    clear = {name: sky[name] * 9 for name in sky}
    restored, _, _ = film.assemble(clear, (1, 4, 4, 7), (9, 7), sky)
    assert restored == [p * 63 for p in sky.values()]


@pytest.mark.parametrize("index", [0, 2, 4, 7, 13])
def test_one_bit_of_contamination_blocks_reuse(index):
    zero = film.PIXEL.pack(0, 0, 0)
    data = bytearray(zero * 16)
    data[index * len(zero)] = 1
    with pytest.raises(ValueError, match="guard"):
        film.rebuild(data, (1, 2, 5, 6), (9, 7), zero)


def test_guide_drift_malformed_inputs_and_swizzle():
    zero = film.PIXEL.pack(0, 0, 0)
    black = {name: zero * 16 for name in film.PASSES}
    sky = {name: zero for name in film.PASSES}
    rect = (0, 0, 4, 4)
    with pytest.raises(ValueError, match="Missing"):
        film.assemble({"Combined": black["Combined"]}, rect, (4, 4), sky)
    with pytest.raises(ValueError, match="guard"):
        sky["Denoising Normal"] = film.PIXEL.pack(0, 0, -0.0)
        film.assemble(black, rect, (4, 4), sky)
    with pytest.raises(ValueError, match="size"):
        film.rebuild(zero * 15, rect, (4, 4))
    with pytest.raises(ValueError, match="Invalid sky"):
        film.rebuild(film.PIXEL.pack(0, float("nan"), 0) * 16, rect, (4, 4))
    names = ["Other.Combined.R", *[f"Layer.Denoising Normal.{c}" for c in "ZYX"]]
    assert film.channels(names, "Layer", "Denoising Normal") == [3, 2, 1]
    with pytest.raises(ValueError):
        film.channels(names, "Layer", "Combined")
