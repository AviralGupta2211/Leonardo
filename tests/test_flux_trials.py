import json
import math

from leonardo.flux_trials import _observe, evaluate


def _exact(center, lamp, gain):
    scale = 1 / math.sqrt(gain)
    return tuple(light + (c - light) * scale for c, light in zip(center, lamp)), scale


def test_oblique_incidence_at_five_metres():
    direction, flux = _observe((0, 0, 0), (3, 0, 4), (0, 0, 1))
    assert direction == (0.6, 0.0, 0.8)
    assert math.isclose(flux, 0.8 / 25)


def test_exact_preserves_all_vertex_directions_and_delivers_gain():
    result = evaluate(_exact)
    assert result["passed"] is True
    assert result["cases"] == 64 and result["vertex_pairs"] == 192
    assert result["invalid_cases"] == 0
    assert result["max_flux_error"] < 1e-12
    assert result["max_angular_error"] < 1e-12


def test_rigid_translation_only_correct_at_center():
    def rigid(center, lamp, gain):
        moved, _ = _exact(center, lamp, gain)
        return moved, 1.0

    result = evaluate(rigid)
    assert result["passed"] is False
    assert result["max_flux_error"] > 1e-3
    assert result["max_angular_error"] > 1e-3


def test_static_preserves_projection_but_misses_gain():
    gains = []

    def static(center, lamp, gain):
        assert 2 <= math.dist(center, lamp) <= 9
        assert 0.78 <= gain <= 1.28
        gains.append(gain)
        return center, 1.0

    result = evaluate(static, seed=17, cases=12)
    assert len(gains) == 12 and min(gains) < 1 < max(gains)
    assert result["passed"] is False
    assert result["max_angular_error"] == 0
    assert result["max_flux_error"] == max(abs(1 - g) for g in gains)
    assert result == evaluate(static, seed=17, cases=12)


def test_moving_past_lamp_leaves_face_unlit():
    gains = []

    def reflect(center, lamp, gain):
        gains.append(gain)
        return tuple(2 * light - c for c, light in zip(center, lamp)), 1.0

    result = evaluate(reflect)
    assert result["max_flux_error"] == max(gains)
    assert result["max_angular_error"] > 1.9


def test_one_invalid_prediction_fails_the_run():
    calls = iter((True, False, True))

    def predict(center, lamp, gain):
        return _exact(center, lamp, gain) if next(calls) else (center, 0.0)

    result = evaluate(predict, cases=3)
    assert result["passed"] is False
    assert result["invalid_cases"] == 1 and result["vertex_pairs"] == 6
    assert result["max_flux_error"] < 1e-12


def test_malformed_predictions_fail_with_json_report():
    center = (0.0, 0.0, 0.0)
    for prediction in (
        None,
        ((0.0, 0.0), 1.0),
        ((0.0, math.nan, 0.0), 1.0),
        ((math.inf, 0.0, 0.0), 1.0),
        (center, math.inf),
        (center, math.nan),
        (center, 0.0),
        (center, -1.0),
        (center, True),
        (center, "1"),
        ((1e308, 0.0, 0.0), 1.0),
    ):
        result = evaluate(lambda *_, value=prediction: value, cases=1)
        assert result["passed"] is False
        assert result["invalid_cases"] == 1 and result["vertex_pairs"] == 0
        assert result["max_flux_error"] is result["max_angular_error"] is None
        json.dumps(result, allow_nan=False)
