import json
import math
import sys
from dataclasses import replace
from unittest.mock import patch

import pytest

from leonardo import discovery
from leonardo.keyframes import reconstruct, uniform
from leonardo.synthesis import Program, discover


def _run(out, replay=None):
    argv = ["discovery", "--out", str(out)]
    if replay is not None:
        argv.extend(["--replay", str(replay)])
    with patch.object(sys, "argv", argv):
        discovery.main()


def _read(out, name):
    return json.loads((out / f"{name}.json").read_text(), parse_constant=pytest.fail)


@pytest.fixture(scope="module")
def search(tmp_path_factory):
    # Share the real CLI search across tests and load fresh JSON before any edits.
    out = tmp_path_factory.mktemp("synthesis") / "search"
    _run(out)
    return out


def test_default_search_finds_both_programs(search):
    report = _read(search, "report")
    recipe = _read(search, "recipe")
    assert report["manual_edits_in_search"] == 0
    assert recipe["version"] == 1
    assert set(report["search"]) == set(recipe["programs"]) == {"stroke", "flux"}
    for mode, fit in report["search"].items():
        assert fit["seed"] == 419
        assert fit["cases"] > 0
        assert fit["program"] == recipe["programs"][mode]
        assert fit["program"]["mode"] == mode
        for stage in ("motion", "shape"):
            assert 0 < fit[stage]["feasible"] < fit[stage]["evaluated"]
            assert fit[stage]["nearest_miss"] is not None


@pytest.mark.parametrize(
    "mode, control, position, scale",
    [("stroke", -2.5, (2.5, 1, 2), 0.5), ("flux", 0.25, (7, 7, 2), 2.0)],
)
def test_saved_program_on_horizontal_ray(search, mode, control, position, scale):
    # A 3-4-5 triangle with no height difference, outside the training geometry.
    program = Program(**_read(search, "recipe")["programs"][mode])
    moved, factor = program((4, 3, 2), (1, -1, 2), control)
    assert moved == pytest.approx(position)
    assert factor == pytest.approx(scale)


def test_held_out_trials_discriminate_rigid_and_static_controls(search):
    trials = _read(search, "report")["trials"]
    for mode in ("stroke", "flux"):
        results = trials[mode]
        assert results["held_out"]["passed"] is True
        assert results["rigid"]["passed"] is results["static"]["passed"] is False
        for result in results.values():
            assert result["cases"] == results["held_out"]["cases"] > 0
            assert result["invalid_cases"] == 0

    stroke = trials["stroke"]
    tolerance = stroke["held_out"]["tolerance_mm"]
    assert stroke["held_out"]["max_travel_error_mm"] <= tolerance
    assert stroke["held_out"]["max_transverse_mm"] <= tolerance
    assert stroke["held_out"]["max_drift_mm"] <= tolerance
    assert stroke["held_out"]["off_axis_max_mm"] > 1
    assert stroke["rigid"]["max_travel_error_mm"] <= tolerance
    assert stroke["rigid"]["max_drift_mm"] > 1
    assert stroke["static"]["max_drift_mm"] <= tolerance
    assert stroke["static"]["max_travel_error_mm"] > 1

    flux = trials["flux"]
    assert flux["held_out"]["max_flux_error"] <= 1e-9
    assert flux["held_out"]["max_angular_error"] <= 1e-9
    assert flux["rigid"]["max_flux_error"] > 1e-3
    assert flux["rigid"]["max_angular_error"] > 1e-3
    assert flux["static"]["max_angular_error"] <= 1e-9
    assert flux["static"]["max_flux_error"] > 1e-3


def test_replay_reproduces_trials_and_animation_without_search(search, tmp_path):
    out = tmp_path / "replay"
    with patch.object(discovery, "discover", side_effect=AssertionError("unexpected search")):
        _run(out, search / "recipe.json")
    report = _read(out, "report")
    assert report["search"] is None
    assert report["trials"] == _read(search, "report")["trials"]
    assert _read(out, "recipe") == _read(search, "recipe")
    assert _read(out, "animation") == _read(search, "animation")


def _error_mm(samples, indices):
    restored = reconstruct(samples, indices)
    return 1000 * max(abs(a - b) for a, b in zip(samples, restored, strict=True))


def test_compression_metrics_match_exported_tracks(search):
    animation = _read(search, "animation")
    metrics = _read(search, "report")["animation"]
    tracks = animation["tracks"]
    assert [track["mode"] for track in tracks] == ["stroke", "flux"] * 6
    sparse_errors, uniform_errors = [], []
    for track in tracks:
        samples = track["stroke_m"]
        assert len(samples) == discovery.FRAMES
        assert samples[0] == samples[-1] == 0
        indices = [frame - 1 for frame, _, _ in track["keys"]]
        sparse_errors.append(_error_mm(samples, indices))
        uniform_errors.append(_error_mm(samples, uniform(len(samples), len(indices))))

        rest = math.dist(track["keys"][0][1], animation["lamp"])
        for frame, position, scale in track["keys"]:
            travel = samples[frame - 1]
            assert math.dist(position, animation["lamp"]) == pytest.approx(rest + travel)
            assert scale == pytest.approx(1 + travel / rest)

    dense = sum(len(track["stroke_m"]) for track in tracks)
    sparse = sum(len(track["keys"]) for track in tracks)
    assert metrics["dense_poses"] == dense
    assert metrics["sparse_poses"] == sparse < dense
    assert metrics["dense_transform_keys"] == 6 * dense
    assert metrics["sparse_transform_keys"] == 6 * sparse
    tolerance = metrics["tolerance_mm"]
    assert tolerance == 1000 * discovery.TOLERANCE
    assert max(sparse_errors) <= tolerance < max(uniform_errors)
    assert metrics["max_sparse_error_mm"] == pytest.approx(max(sparse_errors))
    assert metrics["max_uniform_error_mm"] == pytest.approx(max(uniform_errors))
    assert metrics["uniform_failed_tracks"] == sum(e > tolerance for e in uniform_errors)


def test_unknown_objective():
    with pytest.raises(ValueError):
        discover("unknown")


@pytest.mark.parametrize(
    "field, value",
    [
        ("mode", "unknown"),
        ("vector", "unknown"),
        ("translation", "t"),
        ("translation", "one +"),
        ("translation", "one one"),
        ("translation", "one" + " one *" * 20),
        ("scale", "unknown"),
        ("scale", "one one -"),
        ("scale", "one distance -"),
    ],
)
def test_invalid_programs(field, value):
    program = Program("stroke", "difference", "input", "one")
    with pytest.raises(ValueError):
        invalid = replace(program, **{field: value})
        invalid((0, 0, 2), (0, 0, 0), 1)


@pytest.mark.parametrize(
    "mode, control",
    [
        ("stroke", -2),
        ("stroke", -3),
        ("flux", 0),
        ("flux", -1),
        ("stroke", math.nan),
        ("flux", math.inf),
    ],
)
def test_invalid_control_even_when_unused(mode, control):
    program = Program(mode, "difference", "one", "one")
    with pytest.raises(ValueError):
        program((0, 0, 2), (0, 0, 0), control)


@pytest.mark.parametrize("center", [(0, 0, 0), (0, 0), (math.inf, 0, 1), (0, math.nan, 1)])
def test_invalid_geometry(center):
    program = Program("stroke", "vertical", "one", "one")
    with pytest.raises(ValueError):
        program(center, (0, 0, 0), 1)


@pytest.mark.parametrize("translation, scale", [("input", "one"), ("one", "input input *")])
def test_finite_inputs_cannot_overflow_position_or_scale(translation, scale):
    program = Program("stroke", "difference", translation, scale)
    with pytest.raises(ValueError):
        program((0, 0, 2), (0, 0, 0), 1e308)


@pytest.mark.parametrize(
    "version, change",
    [(2, {}), (1, {"mode": "stroke"}), (1, {"translation": "unknown"}), (1, {"scale": "one"})],
)
def test_invalid_recipe_produces_no_output(search, tmp_path, version, change):
    recipe = _read(search, "recipe")
    recipe["version"] = version
    recipe["programs"]["flux"].update(change)
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(recipe))
    out = tmp_path / "out"
    with pytest.raises(ValueError):
        _run(out, path)
    assert not out.exists()


def test_replay_leaves_existing_output_untouched(search, tmp_path):
    previous = tmp_path / "recipe.json"
    previous.write_bytes(b"previous result")
    with pytest.raises(FileExistsError):
        _run(tmp_path, search / "recipe.json")
    assert list(tmp_path.iterdir()) == [previous]
    assert previous.read_bytes() == b"previous result"


@pytest.mark.parametrize("bad", [{"version": True}, {"extra": math.nan}, {"programs": {}}])
def test_reject_malformed_recipe_before_writing(search, tmp_path, bad):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(_read(search, "recipe") | bad))
    with pytest.raises(ValueError):
        _run(tmp_path / "out", path)
    assert not (tmp_path / "out").exists()
