"""Synthetic luma only. No renderer, private frames, or reference files."""

import json
from fractions import Fraction
from itertools import product
from math import hypot

import pytest

np = pytest.importorskip("numpy")

from experiments import allocation_residual as residual


def _run(c0, c1, r0, r1, eligible=frozenset({0}), persistent=frozenset()):
    planes = [np.array(a, dtype=np.uint8) for a in (c0, c1, r0, r1)]
    return residual.analyze(planes[:2], planes[2:], eligible, persistent)


def _constant(*values, shape=(1, 1)):
    return tuple(np.full(shape, v, dtype=np.uint8) for v in values)


def _exact(images, mask, component):
    """Independent pixel enumeration with rational centering and four explicit pairings."""
    w = images[0].shape[1]
    pixels = []
    for block in sorted(mask):
        j, i = divmod(block, (w + 15) // 16)
        tiles = [a[16 * j : 16 * j + 16, 16 * i : 16 * i + 16].ravel().tolist() for a in images]
        means = [Fraction(sum(tile), len(tile)) for tile in tiles]
        for values in zip(*tiles, strict=True):
            if component == "dc":
                values = means
            if component == "ac":
                values = [v - m for v, m in zip(values, means, strict=True)]
            pixels.append(values)
    sse = cross = target = reference = all_pairs = Fraction()
    for a, b, x, y in pixels:
        sse += (a - x) ** 2 + (b - y) ** 2
        cross += (a - x) * (b - y)
        target += (a - b) ** 2
        reference += (x - y) ** 2
        all_pairs += sum((c - r) ** 2 for c in (a, b) for r in (x, y))
    return {
        "sse": float(sse / 2),
        "cross": float(cross),
        "target_noise": float(target / 2),
        "reference_noise": float(reference / 2),
        "all_pairs_sse": float(all_pairs / 4),
        "mean_shift": float(all_pairs / 4 - (target + reference) / 2),
    }


def test_exact_centering_and_population_weights_on_clipped_blocks():
    images = np.random.default_rng(189).integers(0, 256, (4, 19, 33), dtype=np.uint8)
    images.flags.writeable = False
    eligible, persistent = {0, 1, 3, 4, 5}, {0, 5}
    report = residual.analyze(tuple(images[:2]), tuple(images[2:]), eligible, persistent)
    assert json.loads(json.dumps(report, allow_nan=False)) == report
    assert set(report) == {"all", "persistent", "other"}
    for key, mask, n in (
        ("all", eligible, 19 * 33 - 16),
        ("persistent", persistent, 256 + 3),
        ("other", eligible - persistent, 256 + 2 * 48),
    ):
        group = report[key]
        assert (group["n"], group["blocks"]) == (n, len(mask))
        for component in ("total", "dc", "ac"):
            assert group[component] == pytest.approx(_exact(images, mask, component), rel=2e-14)
        for field, value in group["total"].items():
            assert group["dc"][field] + group["ac"][field] == pytest.approx(value)
        assert group["mean_mse"]["baseline"] == group["total"]["sse"] / n
        for row in group["fits"]:
            for model in ("shift", "contrast", "offset"):
                fit = row[model]
                assert sum(fit[k] for k in ("wins", "ties", "losses")) == len(mask)
                assert fit["coef"] == report["all"]["fits"][row["train"]][model]["coef"]
    for key, v in report["all"]["mean_mse"].items():
        weighted = sum(g["n"] * g["mean_mse"][key] for g in (report["persistent"], report["other"]))
        assert weighted == pytest.approx(v * report["all"]["n"])


def test_negative_estimates_survive_and_only_paired_terms_depend_on_pairing():
    a, b, x, y = _constant(1, 5, 3, 4)
    group = _run(a, b, x, y)["all"]
    assert group["error_sum"] == [-2, 1]
    assert (
        group["total"]
        == group["dc"]
        == {
            "sse": 2.5,
            "cross": -2,
            "target_noise": 8,
            "reference_noise": 0.5,
            "all_pairs_sse": 4.5,
            "mean_shift": -4,
        }
    )
    assert not any(group["ac"].values())
    swapped = _run(a, b, y, x)["all"]["total"]
    assert swapped["cross"] == -6 and swapped["mean_shift"] == -4


def test_ac_can_reverse_the_sign_of_the_dc_product():
    t = np.array([[-1, 1]])
    out = _run(100 + 12 * t, 101 + 4 * t, 90 + 6 * t, 98 + 8 * t)["all"]
    assert out["dc"]["cross"] == 60
    assert out["ac"]["cross"] == -48
    assert out["total"]["cross"] == 12


def test_unconditional_two_seed_expectations_by_enumeration():
    # Distinct amplitudes allow each seed to have a different variance.
    rows = [
        _run(*_constant(80 + i, 80 + 3 * j, 70 + 2 * k, 70 + 4 * l))["all"]["total"]
        for i, j, k, l in product((-1, 1), repeat=4)
    ]
    means = {key: sum(row[key] for row in rows) / 16 for key in rows[0]}
    assert means["cross"] == means["mean_shift"] == 100
    assert means["target_noise"] == 5 and means["reference_noise"] == 10
    assert means["all_pairs_sse"] == means["sse"] == 115


def test_offset_is_trained_once_per_direction_and_counts_partial_pixels():
    a, b, x, y = _constant(40, 100, 42, 103, shape=(17, 16))
    x[-1], y[-1] = 59, 90
    report = _run(a, b, x, y, {0, 1}, {1})
    first, reverse = report["all"]["fits"]
    assert (first["train"], first["test"]) == (0, 1)
    assert (reverse["train"], reverse["test"]) == (1, 0)
    assert first["baseline_mse"] == (16 * 9 + 100) / 17
    assert first["offset"] == {"coef": [3.0], "mse": 169 / 17, "wins": 1, "losses": 1, "ties": 0}
    assert reverse["offset"]["coef"] == [38 / 17]
    assert report["persistent"]["fits"][0]["offset"]["mse"] == 169
    assert report["other"]["fits"][0]["offset"]["mse"] == 0
    assert _run(b, a, y, x, {0, 1}, {1})["all"]["fits"][0]["offset"] == reverse["offset"]


def test_offset_does_not_clip_a_held_out_loss():
    row = _run(*_constant(10, 255, 15, 254))["all"]["fits"][0]
    assert row["baseline_mse"] == 1
    assert row["offset"]["mse"] == 36 and row["offset"]["losses"] == 1


def test_excluded_references_and_held_out_changes_cannot_tune_the_fit():
    rng = np.random.default_rng(37)
    a, b, x, y = rng.integers(0, 256, (4, 17, 18), dtype=np.uint8)
    before = _run(a, b, x, y, {0, 2}, {0})
    x[:, 16:] ^= 255
    y[:, 16:] ^= 255
    assert before == _run(a, b, x, y, {0, 2}, {0})
    y[:, :16] ^= 255
    after = _run(a, b, x, y, {0, 2}, {2})
    first = before["all"]["fits"][0]
    changed = after["all"]["fits"][0]
    assert first["baseline_mse"] != changed["baseline_mse"]
    for name in ("offset", "contrast", "shift"):
        assert first[name]["coef"] == changed[name]["coef"]


def test_common_contrast_gain_uses_candidate_block_means():
    wave = np.tile([-1, 1], (2, 16))
    means = np.where(np.arange(32) < 16, 50, 180)
    a = means + 5 * wave
    b = means + 20 + 4 * wave
    x = means + 7 + 10 * wave
    y = means + 20 + np.where(np.arange(32) < 16, 8, 2) * wave
    result = _run(a, b, x, y, {0, 1}, {1})
    first, reverse = result["all"]["fits"]
    assert first["contrast"] == {"coef": [2], "mse": 18, "wins": 1, "losses": 1, "ties": 0}
    assert reverse["contrast"]["coef"] == [1.25]
    assert first["baseline_mse"] == 10
    assert result["persistent"]["fits"][0]["contrast"]["mse"] == 36


def test_large_dc_offset_cannot_leak_into_gain_in_a_partial_block():
    a, b, x, y = _constant(240, 11, 10, 90, shape=(13, 15))
    a[0, 0] += 1
    x[0, 0] += 1
    out = _run(a, b, x, y)["all"]
    assert out["fits"][0]["contrast"]["coef"] == [1.0]
    assert out["fits"][0]["offset"]["coef"] == [-230]
    # The matched residuals are flat even though each seed pair differs at one pixel.
    ac = out["ac"]
    assert ac["sse"] == ac["cross"] == 0
    assert ac["target_noise"] == ac["reference_noise"] == 97 / 195
    assert ac["mean_shift"] == -97 / 195


def test_strip_height_does_not_change_gradients_or_reductions(monkeypatch):
    # One final row needs its predecessor for a one-sided frame-edge gradient.
    inputs = np.random.default_rng(271).integers(0, 256, (4, 129, 35), dtype=np.uint8)
    mask = set(range(27)) - {1, 12}
    subset = {7, 11, 16, 24, 26}
    expected = _run(*inputs, mask, subset)
    for height in (16, 256):
        monkeypatch.setattr(residual, "_ROWS", height)
        assert _run(*inputs, mask, subset) == expected


@pytest.mark.parametrize("sign", [1, -1])
def test_shift_recovers_signed_two_axis_displacement_and_exposes_reversal(sign):
    # Gradient of 4*x*y is [4*y,4*x] even with one-sided edges.
    y, x = np.indices((5, 5))
    a, b = 40 + 4 * x * y, 110 + 8 * x * y
    rows = _run(a, b, a - y + x, b - sign * (2 * y - 2 * x))["all"]["fits"]
    assert rows[0]["shift"]["coef"] == [0.25, -0.25]
    assert rows[1]["shift"]["coef"] == [sign * 0.25, -sign * 0.25]
    for row in rows:
        assert row["shift"]["mse"] == (0 if sign == 1 else 4 * row["baseline_mse"])
        assert row["shift"]["wins" if sign == 1 else "losses"] == 1


def test_half_pixel_bound_is_a_constrained_least_squares_solution():
    y, x = np.indices((4, 6))
    a = 50 + 4 * x * y
    e = 8 * y + x
    shift = _run(a, a + 70, a - e, a + 70 - e)["all"]["fits"][0]["shift"]
    dx, dy = shift["coef"]
    assert hypot(dx, dy) == pytest.approx(0.5) and hypot(dx, dy) <= 0.5
    # At the optimum, the residual gradient is normal to the disk boundary.
    r = e - dx * 4 * y - dy * 4 * x
    u, v = (r * y).sum(), (r * x).sum()
    assert u * dx + v * dy > 0
    assert u * dy - v * dx == pytest.approx(0, abs=1e-10)
    assert shift["mse"] == pytest.approx(np.mean(r**2))
    radial = e * (1 - 0.5 / hypot(2, 0.25))
    assert shift["mse"] < np.mean(radial**2)


def test_rank_one_and_flat_fields_have_deterministic_minimum_norm_fits():
    y, x = np.indices((5, 5))
    a = 40 + 4 * x + 8 * y
    shift = _run(a, a + 80, a - 2, a + 78)["all"]["fits"][0]["shift"]
    assert shift["coef"] == [0.1, 0.2]
    assert shift["mse"] == pytest.approx(0)
    for shape in ((1, 1), (1, 7), (7, 1)):
        row = _run(*_constant(1, 2, 3, 4, shape=shape))["all"]["fits"][0]
        for name, coef in (("shift", [0, 0]), ("contrast", [1])):
            assert row[name]["coef"] == coef and row[name]["ties"] == 1


@pytest.mark.parametrize(
    ("eligible", "persistent", "empty"),
    [
        (set(), set(), "all"),
        ({0}, set(), "persistent"),
        ({0}, {0}, "other"),
    ],
)
def test_empty_populations_have_no_mse(eligible, persistent, empty):
    d = _run(*_constant(1, 2, 3, 4), eligible, persistent)[empty]
    assert d["n"] == d["blocks"] == 0
    assert d["error_sum"] == [0, 0]
    assert all(value is None for value in d["mean_mse"].values())
    for row in d["fits"]:
        assert row["baseline_mse"] is None
        for key in ("offset", "contrast", "shift"):
            assert row[key]["mse"] is None
            assert row[key]["wins"] == row[key]["ties"] == row[key]["losses"] == 0


@pytest.mark.parametrize(
    ("eligible", "persistent"),
    [
        ({-1}, set()),
        ({1}, set()),
        ({0}, {1}),
        ({False}, set()),
        ({0}, {0.0}),
        ([0, 0], set()),
        ({0}, [0]),
    ],
)
def test_reject_invalid_grids(eligible, persistent):
    with pytest.raises(ValueError):
        _run(*_constant(1, 2, 3, 4), eligible, persistent)


def test_reject_invalid_frames_or_pairs():
    a, b, x, y = _constant(10, 11, 12, 13, shape=(2, 2))
    invalid = (a.astype(float), a[:, :, None], a[:0], a[1:], a.tolist())
    for z in invalid:
        with pytest.raises(ValueError):
            residual.analyze((a, b), (x, z), {0}, set())
    with pytest.raises(ValueError):
        residual.analyze((a, b, x), (x, y), {0}, set())


def test_reject_shared_memory_and_copies_with_identical_luma_across_roles():
    raw = np.arange(6, dtype=np.uint8).reshape(2, 3)
    a = raw[:, :2]
    b, x = _constant(11, 12, shape=(2, 2))
    with pytest.raises(ValueError, match="Aliased"):
        residual.analyze((a, b), (x, raw[:, 1:]), {0}, set())
    with pytest.raises(ValueError, match="Duplicate"):
        residual.analyze((a, b), (x, a.copy()), {0}, set())


@pytest.mark.parametrize("changed", ["luma", "grid"])
def test_mid_analysis_mutation_is_rejected(monkeypatch, changed):
    a, b, x, y = _constant(1, 2, 3, 4)
    persistent = set()
    project = residual._project

    def change(*args):
        if changed == "luma":
            a[0, 0] = 42
        else:
            persistent.add(0)
        return project(*args)

    monkeypatch.setattr(residual, "_project", change)
    with pytest.raises(ValueError, match=f"Changed {changed}"):
        residual.analyze((a, b), (x, y), {0}, persistent)
