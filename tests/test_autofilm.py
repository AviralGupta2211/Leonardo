"""CPU-only policy and clock replay. The only measurements here are GEAR base takes."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from experiments import autofilm as film
from experiments import autofilm_report as offline

EVIDENCE = Path(__file__).resolve().parents[1] / "evidence/56-window/film.json"
SMALL = [220, 220, 770, 740]
LARGE = [210, 130, 1450, 945]


@pytest.fixture
def original():
    return film.read(EVIDENCE)["original"]


def test_frozen_fit_and_gear_replay():
    result = offline.calibration()
    assert result["per_change_s"] / result["per_mp_s"] == pytest.approx(0.84125, abs=1e-5)
    for shot, predicted, observed in [
        ("original", 41.792227, 43.698511),
        ("edit", 39.95812, 39.201564),
    ]:
        report = result["in_sample"][shot]
        assert report["selected"] == "interval"
        clocks = report["clocks"]
        assert set(clocks) == set(film.MODES)
        assert clocks["interval"]["predicted_wall_s"] == predicted
        assert clocks["interval"]["observed_wall_s"] == pytest.approx(observed)
        assert clocks["interval"]["predicted_wall_s"] < clocks["tight"]["predicted_wall_s"]
        assert report["quality_assessed"] is False


def test_cost_monotone_and_change_break_even():
    base = film.wall_s(50_000_000, 0)
    assert film.wall_s(50_000_001, 0) > base
    assert film.wall_s(50_000_000, 1) > base
    assert film.wall_s(49_200_000, 1) > base > film.wall_s(49_100_000, 1)
    for pair in [(0, 0), (1, -1), (1, True), (1, 96), (200_000_000, 0)]:
        with pytest.raises(ValueError):
            film.wall_s(*pair)


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {"bounds": [SMALL] * 96},
        [SMALL] * 95,
        [SMALL] * 97,
        *[
            [SMALL] * 95 + [b]
            for b in (
                None,
                [1, 2, 3],
                [True, 1, 3, 4],
                [1, 2.0, 3, 4],
                [-1, 2, 3, 4],
                [2, 2, 2, 3],
                [1, 1, 1921, 200],
                [1, 1, 2, 1081],
            )
        ],
    ],
)
def test_invalid_support_abstains(bad):
    with pytest.raises(ValueError):
        film.predict(bad, validated_window=True)


def test_explicit_attestation_required(original):
    bounds = original["bounds"]
    default = film.predict(bounds)
    enabled = film.predict(bounds, validated_window=True)
    assert default["selected"] == "native"
    assert default["arms"] == enabled["arms"]
    assert enabled["selected"] == "interval"
    with pytest.raises(ValueError):
        film.predict(bounds, validated_window=1)


@pytest.mark.parametrize(
    "bounds,expected",
    [
        ([SMALL] * 95 + [[0, 0, 1920, 1080]], "native"),
        ([SMALL] * 95 + [[1, 0, 1000, 700]], "native"),
        ([[80, 60, 1850, 1030]] * 96, "native"),  # weak savings
        ([SMALL] * 96, "fixed"),  # tie
        ([SMALL] * 48 + [[252, 220, 802, 740]] * 48, "fixed"),  # weak moving upgrade
        ([[x, 220, x + 550, 740] for x in range(210, 1170, 10)], "moving"),
        ([SMALL] * 48 + [LARGE] * 48, "interval"),
        (([SMALL] * 12 + [LARGE] * 12) * 4, "tight"),
        ([SMALL, LARGE] * 48, "fixed"),  # reallocation outweighs fewer pixels
        ([SMALL, [1120, 220, 1670, 740]] * 48, "fixed"),  # 95 border jumps
    ],
)
def test_policy(bounds, expected):
    forecast = film.predict(bounds, validated_window=True)
    assert forecast["selected"] == expected
    assert forecast["predicted_saving_s"] >= 0
    for mode, row in forecast["arms"].items():
        assert row["submitted_pixels"] >= forecast["support_pixels"]
        assert row["extra_over_tight_pixels"] >= 0
        if mode in ("native", "fixed", "moving"):
            assert row["size_changes"] == 0


@pytest.mark.parametrize(
    "field,value",
    [
        ("samples", 16),
        ("adaptive", 0),
        ("seed", 38),
        ("frames", [1, 48, 96]),
        ("movie", 1),
        ("size", [1280, 720]),
        ("save_png", True),
        ("grid", 64),
        ("margin", 64),
        ("runs", 1),
        ("transport", "png"),
        ("unknown_setting", True),
    ],
)
def test_wrong_job_rejected(original, field, value):
    job = original["arms"][0]["job"]
    job[field] = value
    with pytest.raises(ValueError, match="Unsupported"):
        film.validate_profile(job, original["settings"])


@pytest.mark.parametrize(
    "field,value",
    [
        ("denoising_use_gpu", False),
        ("devices", ["CPU"]),
        ("view", "Standard"),
        ("threshold", 0.02),
        ("meshes", 0),
        ("pixel_filter_type", "GAUSSIAN"),
        ("use_motion_blur", True),
        ("use_animated_seed", 0),
    ],
)
def test_wrong_renderer_rejected(original, field, value):
    settings = {**original["settings"], field: value}
    with pytest.raises(ValueError, match="Unsupported"):
        film.validate_profile(original["arms"][0]["job"], settings)


def test_cli_bounds_only_and_separate_observations(original, tmp_path, capsys):
    path = tmp_path / "input.json"
    path.write_text(json.dumps(original))
    args = ["predict", str(path), "--validated-window"]
    with pytest.raises(SystemExit) as exc:
        film.main(args)
    assert exc.value.code == 2
    path.write_text(json.dumps(original["bounds"]))
    film.main(args)
    first = capsys.readouterr().out
    film.main(args)
    assert capsys.readouterr().out == first
    path.write_text(first)
    film.main(["report", str(path), str(EVIDENCE), "--shot", "original"])
    report = json.loads(capsys.readouterr().out)
    assert report == offline.calibration()["in_sample"]["original"]
    forecast = json.loads(first)
    original["arms"][3]["wall_s"] = 120
    original["arms"][3]["quality"] = None
    observed = offline._film(forecast, original)
    assert observed["observed_saving_s"] < 0
    assert observed["forecast_sha256"] == report["forecast_sha256"]
    assert observed["selected"] == "interval"


def test_preflight_requires_current_settings_projection_and_selection(original):
    bounds = original["bounds"]
    settings = original["settings"]
    arm = original["arms"][3]
    job = arm["job"]
    forecast = film.predict(bounds, validated_window=True)
    assert film.checked_schedule(forecast, bounds, job, settings)["rects"] == arm["rects"]
    with pytest.raises(ValueError, match="Unsupported"):
        film.checked_schedule(forecast, bounds, job, {**settings, "denoise": False})
    with pytest.raises(ValueError, match="mode"):
        film.checked_schedule(film.predict(bounds), bounds, job, settings)
    bounds[0][0] += 1
    with pytest.raises(ValueError, match="forecast"):
        film.checked_schedule(forecast, bounds, job, settings)


def test_stale_forecast_rejected_before_reading_observations(original):
    forecast = film.predict(original["bounds"], validated_window=True)
    for field, value in [("profile_sha256", ""), ("selected", "fixed"), ("base_s", 0)]:
        with pytest.raises(ValueError, match="forecast"):
            offline.report({**forecast, field: value}, [])
    forecast["bounds"].reverse()
    with pytest.raises(ValueError, match="forecast"):
        offline.report(forecast, [])


def test_receipt_invalidation(original):
    forecast = film.predict(original["bounds"], validated_window=True)
    for path, value in [
        (("bounds", 0, 0), 159),  # same aligned rectangle, different support
        (("settings", "quality"), "FAST"),
        (("arms", 1, "job", "project"), "other"),
        (("arms", 1, "job", "transport"), "png"),
        (("arms", 1, "rects", 0, 0), 999),
        (("arms", 1, "wall_s"), float("nan")),
        (("arms", 1, "wall_s"), 1.0),
        (("arms", 1, "plan_sha256"), "a" * 64),
        (("arms", 1, "archive", "verify_s"), 22),
        (("arms", 1, "worker", "wall_s"), 2),
        (("arms", 1, "render_write_s"), 100),
        (("arms", 1, "archive", "probe", "nb_frames"), "3"),
        (("arms", 1, "trim"), 0),
    ]:
        changed = deepcopy(original)
        target = changed
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        with pytest.raises(ValueError):
            offline._film(forecast, changed)


def test_changed_bounds_with_identical_rectangles_still_invalidate_receipts(original):
    forecast = film.predict(original["bounds"], validated_window=True)
    original["bounds"][0][0] = 159
    updated = film.predict(original["bounds"], validated_window=True)
    assert forecast["arms"] == updated["arms"]
    with pytest.raises(ValueError, match="Stale plan receipt"):
        offline._film(updated, original)
