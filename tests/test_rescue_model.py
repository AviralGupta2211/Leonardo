"""Synthetic candidate-only checks for the block rescue predictor."""

import json
from math import isfinite

import pytest
from PIL import Image

from experiments.rescue_model import FEATURE_NAMES, features, predict, train


def _gray(level):
    return (level,) * 3


def _signals(image):
    return [dict(zip(FEATURE_NAMES, row, strict=True)) for row in features(image)]


def test_raster_order_and_partial_block_moments():
    image = Image.new("RGB", (37, 19))
    for i, level in enumerate(range(10, 70, 10)):
        x, y = 16 * (i % 3), 16 * (i // 3)
        image.paste(_gray(level), (x, y, min(37, x + 16), min(19, y + 16)))
    # A single bright pixel in the 5x3 final block.
    image.putpixel((36, 18), _gray(75))
    before = image.tobytes()
    rows = _signals(image)
    assert image.tobytes() == before
    assert [row["luma"] for row in rows] == [10, 20, 30, 40, 50, 61]
    assert rows[-1]["luma_sd"] == pytest.approx(14**0.5)
    assert rows[0]["edge"] == 0  # no wraparound from opposite borders


def test_constant_content_has_no_position_signal():
    rows = features(Image.new("RGB", (80, 45), (20, 60, 80)))
    assert len(rows) == 15
    assert len(set(rows)) == 1
    assert isinstance(rows[0], tuple)
    assert all(isinstance(v, float) and isfinite(v) for v in rows[0])
    row = dict(zip(FEATURE_NAMES, rows[0], strict=True))
    assert row["chroma"] == 60
    assert row["saturation"] == 0.75
    assert row["edge"] == row["luma_sd"] == row["surround_sd"] == 0


def test_texture_and_structure_at_equal_luma_and_variance():
    stripe = Image.new("RGB", (16, 16))
    stripe.paste("white", (8, 0, 16, 16))
    checker = Image.new("RGB", stripe.size)
    checker.putdata([_gray(255 * ((x + y) % 2)) for y in range(16) for x in range(16)])
    a, b = _signals(stripe)[0], _signals(checker)[0]
    assert a["luma"] == b["luma"] == a["luma_sd"] == b["luma_sd"] == 127.5
    assert a["coarse_sd"] > b["coarse_sd"]
    assert a["edge"] < b["edge"]
    assert a["strong_edge_fraction"] < b["strong_edge_fraction"]
    assert a["directionality"] > b["directionality"]


def test_neighborhood_is_local():
    image = Image.new("RGB", (64, 36))
    image.paste("white", (32, 0, 48, 16))
    rows = _signals(image)
    assert rows[0]["surround_luma"] == rows[0]["peak_nearby_edge"] == 0
    assert rows[1]["luma"] == 0
    assert rows[1]["surround_luma"] > 0
    assert rows[1]["peak_nearby_edge"] > 0


def test_ensemble_round_trip_and_generalization():
    def sample(level):
        return features(Image.new("RGB", (16, 9), _gray(level)))[0]

    X = [sample(i) for i in range(0, 256, 4)]
    y = [64 <= i < 160 for i in range(0, 256, 4)]
    model = train(X, y)
    assert model == train(X, y)
    restored = json.loads(json.dumps(model, allow_nan=False))
    probes = [sample(i) for i in (101, 21, 201, 125)]
    p = predict(restored, probes)
    assert p == predict(model, probes)
    assert all(0 <= v <= 1 for v in p)
    assert min(p[0], p[3]) > 0.8
    assert max(p[1], p[2]) < 0.2
    assert predict(restored, []) == []


def test_rare_repeated_extreme_gets_a_separate_bin():
    X = [(float(i),) for i in range(254)] + [(1000.0,)] * 2
    model = train(X, [False] * 254 + [True, True])
    low, high = predict(model, [(254.0,), (999.0,)])
    assert low < 0.1
    assert high > 0.5


@pytest.mark.parametrize("bad", [True, False])
def test_one_class_and_unsplittable_training(bad):
    X = [(0.0,)] * 10
    p = predict(train(X, [bad] * 10), X)
    assert all(0 <= v <= 1 and (v > 0.5) == bad for v in p)
    assert predict(train(X, [True, False] * 5), X) == [0.5] * 10


def test_invalid_inputs():
    with pytest.raises(ValueError):
        features(Image.new("L", (16, 9)))
    with pytest.raises(ValueError):
        train([], [])
    with pytest.raises(ValueError):
        train([(0.0,)], [False, True])
    with pytest.raises(ValueError):
        train([(0.0,), (1.0, 2.0)], [False, True])
    with pytest.raises(ValueError):
        predict(train([(0.0,)], [True]), [(0.0, 1.0)])
