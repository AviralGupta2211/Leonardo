"""Synthetic end-to-end timings. No renders, external files or network."""

import json
from math import inf, nan

import pytest

from experiments.take_search import benchmark, choose, fit
from leonardo.studio import images

CONTEXT = {"family": "table", "assets": "hybrid", "moving_light": False, "reference": 13}
LIMITS = {
    "max_luma_mae": 0.025,
    "max_rgb_mae": 0.035,
    "min_ssim": 0.92,
    "max_temporal_mae": 0.020,
    "max_tile_mae": 0.15,
}


def observation(scene, samples=13, wall_s=10.0, **overrides):
    metrics = {
        "passed": True,
        "defects": [],
        "max_luma_mae": 0.01,
        "max_rgb_mae": 0.01,
        "min_ssim": 0.98,
        "min_block_ssim": 0.97,
        "protocol_passed": True,
        "max_temporal_mae": 0.01,
        "max_tile_mae": 0.06,
        "thresholds": dict(LIMITS),
    }
    return {
        **CONTEXT,
        "scene": scene,
        "samples": samples,
        "wall_s": wall_s,
        "passed": True,
        "metrics": {} if samples == 13 else metrics,
        **overrides,
    }


def panel(scenes="ab", **context):
    return [
        observation(scene, n, cost, **context) for scene in scenes for n, cost in [(13, 10), (7, 6)]
    ]


def options(model):
    [context] = model["diagnostics"]["contexts"]
    return {o["samples"]: o for o in context["options"]}


def test_aggregates_seconds_not_samples_per_scene_wins_or_ratios():
    rows = panel("abc") + [
        observation("a", 3, 4),
        observation("b", 3, 4),
        observation("c", 3, 12),
    ]
    rows[4]["wall_s"] = 100
    model = fit(iter(rows))
    assert model == fit(reversed(rows)) == json.loads(json.dumps(model, allow_nan=False))
    assert model["diagnostics"]["reference_wall_s"] == 120
    assert model["diagnostics"]["selected_wall_s"] == 18
    assert options(model)[3]["wall_s"] == 20
    assert choose(model, dict(CONTEXT, scene="a", samples=3)) == 7
    rows[-1]["wall_s"] = 5
    assert choose(fit(rows), CONTEXT) == 3


def test_synthesizes_conditional_rules_and_guards_unseen_cross_products():
    rows = []
    for family, winner in [("table", 7), ("garden", 5)]:
        for moving_light, assets in [(False, "hybrid"), (True, "procedural")]:
            for scene in "ab":
                for n in [5, 7, 13]:
                    rows.append(
                        observation(
                            scene,
                            n,
                            4 if n == winner else 10,
                            family=family,
                            assets=assets,
                            moving_light=moving_light,
                        )
                    )
    model = fit(rows)
    assert len(model["rules"]) == 2
    assert all(set(r["when"]) == {"family", "reference"} for r in model["rules"])
    trace = model["diagnostics"]["search"]
    assert len(trace) == 8
    assert trace[0] == {"fields": ["family"], "rules": 2, "wall_s": 32}
    assert next(t["wall_s"] for t in trace if not t["fields"]) == 56
    del model["diagnostics"]
    assert choose(model, CONTEXT) == 7
    assert choose(model, dict(CONTEXT, family="garden")) == 5
    assert choose(model, dict(CONTEXT, moving_light=True)) == 13
    assert choose(model, dict(CONTEXT, assets="procedural")) == 13
    assert choose(model, dict(CONTEXT, family="other")) == 13
    assert choose(model, dict(CONTEXT, reference=21)) == 21
    assert choose(model, dict(CONTEXT, moving_light=0)) == 13
    assert choose(model, {"reference": 17}) == 17
    with pytest.raises(ValueError, match="version"):
        choose(dict(model, version="future"), CONTEXT)


def test_repeats_average_cost_but_cannot_manufacture_support_or_erase_failure():
    rows = panel("a") * 3
    model = fit(rows)
    assert choose(model, CONTEXT) == 13
    assert options(model)[7]["rejected"] == ["low_support"]
    rows = panel() + [observation("b", 7, 2)]
    model = fit(rows)
    assert options(model)[7]["support"] == 2
    assert model["diagnostics"]["selected_wall_s"] == 10
    rows[-1]["passed"] = False
    assert choose(fit(rows), CONTEXT) == 13


@pytest.mark.parametrize("metric", LIMITS)
def test_margin_applies_to_every_worst_frame_metric_including_ssim_loss(metric):
    rows = panel() + [observation(s, 9, 8) for s in "ab"]
    limit = LIMITS[metric]
    rows[1]["metrics"][metric] = 1 - 0.9 * (1 - limit) if metric == "min_ssim" else 0.9 * limit
    model = fit(rows)
    assert choose(model, CONTEXT) == 9
    assert options(model)[7]["worst_ratio"] == pytest.approx(0.9)
    assert options(model)[7]["rejected"] == ["margin"]


@pytest.mark.parametrize(
    "change, reason",
    [
        ({"passed": False}, "failed"),
        ({"defects": ["frozen"]}, "failed"),
        ({"thresholds": {}}, "invalid_metrics"),
        ({"max_rgb_mae": nan}, "invalid_metrics"),
        ({"max_tile_mae": -0.1}, "invalid_metrics"),
        ({"min_ssim": 1.1}, "invalid_metrics"),
    ],
)
def test_comparison_can_veto_an_outer_pass(change, reason):
    rows = panel()
    rows[1]["metrics"].update(change)
    model = fit(rows)
    assert choose(model, CONTEXT) == 13
    assert options(model)[7]["rejected"] == [reason]
    json.dumps(model, allow_nan=False)


def test_missing_measurement_cannot_win_on_a_partial_total():
    model = fit(panel() + [observation("c")])
    assert choose(model, CONTEXT) == 13
    assert options(model)[7]["rejected"] == ["missing"]
    assert options(model)[7]["wall_s"] is None
    assert options(model)[7]["issues_by_scene"] == {"c": ["missing"]}


def test_constant_rules_still_require_exact_support_and_matching_reference():
    rows = panel() + panel("c", moving_light=True)
    for scene in "ab":
        rows.append(observation(scene, 17, 15, reference=17))
        rows.append(observation(scene, 5, 11, reference=17))
    model = fit(rows)
    assert model["diagnostics"]["search"][0] == {"fields": [], "rules": 2, "wall_s": 44}
    assert choose(model, CONTEXT) == 7
    assert choose(model, dict(CONTEXT, reference=17)) == 5
    assert choose(model, dict(CONTEXT, moving_light=True)) == 13


def test_reference_wins_ties_and_regressions():
    rows = panel()
    rows[1]["wall_s"] = 14
    assert choose(fit(rows), CONTEXT) == 13
    rows[1]["wall_s"] = 15
    assert choose(fit(rows), CONTEXT) == 13


def test_small_folds_are_explicit_and_do_not_count_repeats_across_contexts():
    assert choose(fit([]), CONTEXT) == 13
    rows = panel() * 2 + panel(assets="procedural")
    assert choose(fit(rows), CONTEXT) == 7
    report = benchmark(rows)
    assert report["scenes"] == 2
    assert report["fallbacks"] == 4
    assert report["non_reference"] == 0
    assert report["reference_wall_s"] == report["selected_wall_s"] == 40
    assert report["speedup"] is None
    assert all(d["train_support"] == 1 for d in report["decisions"])


@pytest.mark.parametrize("problem", ["failed", "margin", "missing"])
def test_holdout_does_not_peek_at_availability_or_silently_repair_predictions(problem):
    rows = panel("abc")
    if problem == "failed":
        rows[-1].update(passed=False, metrics={})
    elif problem == "margin":
        rows[-1]["metrics"]["max_temporal_mae"] = 0.019
    else:
        rows.pop()
    assert choose(fit(rows), CONTEXT) == 13
    report = benchmark(rows)
    assert report["non_reference"] == 1
    assert report["fallbacks"] == 2
    assert report["failed"] == int(problem == "failed")
    assert report["margin_violations"] == int(problem == "margin")
    assert report["missing"] == int(problem == "missing")
    assert report["selected_wall_s"] == (None if problem == "missing" else 26)
    assert report["speedup"] is None
    assert [(d["scene"], d["samples"], d["issues"]) for d in report["decisions"]] == [
        ("a", 13, []),
        ("b", 13, []),
        ("c", 7, [problem]),
    ]


def test_real_compare_contract_and_aggregate_held_out_speedup(monkeypatch):
    def frames(folder, count, size):
        return [bytes([folder]) * (3 * size[0] * size[1])] * count

    monkeypatch.setattr(images, "_frames", frames)
    metrics = images.compare(90, 91, 2, (16, 16))
    rows = panel("abc") + [observation("d", family="unseen", wall_s=30)]
    for row in rows:
        if row["samples"] == 7:
            row["metrics"] = metrics
    report = benchmark(rows)
    assert report["non_reference"] == 3
    assert report["fallbacks"] == 1
    assert report["speedup"] == pytest.approx(60 / 48)
    assert json.loads(json.dumps(report, allow_nan=False)) == report


@pytest.mark.parametrize("bad", [{"samples": True}, {"wall_s": inf}, {"passed": 1}, {"wall_s": 0}])
def test_bad_input_fails_closed(bad):
    with pytest.raises(ValueError):
        fit([observation("a", **bad)])


def test_missing_or_failed_baseline_is_not_a_safe_fallback():
    with pytest.raises(ValueError, match="reference"):
        fit(panel()[1:])
    with pytest.raises(ValueError, match="reference"):
        benchmark([observation("a", passed=False)])


@pytest.mark.parametrize("missing", ["min_block_ssim", "protocol_passed"])
def test_direct_search_must_have_block_evidence(missing):
    rows = panel("abc")
    for row in rows:
        row["metrics"].pop(missing, None)
    assert benchmark(rows)["speedup"] is None
    assert choose(fit(rows), CONTEXT) == CONTEXT["reference"]


@pytest.mark.parametrize("status", ["fail", "inconclusive", None])
def test_motion_needs_affirmative_independent_evidence(status):
    rows = panel("abc", family="kinetic")
    for row in rows:
        row["physics"] = {"status": "pass" if row["samples"] == 13 else status}
    assert benchmark(rows)["speedup"] is None
    rows[0]["physics"] = {"status": status}
    with pytest.raises(ValueError, match="reference"):
        fit(rows)
