"""Analytic CPU controls. Supply explicit low estimates instead of simulating OIDN."""

import math
import re

import pytest

from experiments import recon_iv_filter as rv

ZERO = (0.0, 0.0, 0.0)
WHITE = (1.0, 1.0, 1.0)
FRONT = (0.0, 0.0, 1.0)


def film(colors, *, normals=None, albedo=None, detail=None):
    n = len(colors)
    return colors + (detail or [ZERO] * n) + (normals or [FRONT] * n) + (albedo or [WHITE] * n)


def run(data, w, h, variant, filtered=None, spp=2):
    small = rv.reduce_film(data, w, h)
    if filtered is None:
        filtered = small[: w * h // 4]  # Identity filter isolates resampling.
    return rv.resolve(data, small, filtered, w, h, variant=variant, spp=spp)


def test_append_only_metal_abi():
    code = rv.source().decode("ascii")
    assert code.startswith("\n") and code.endswith("\n")
    assert re.findall(r"kernel void (\w+)", code) == ["rv_reduce", "rv_resolve"]
    assert "atomic_fetch_or_explicit" in code and "isfinite" in code
    assert "relay_display" not in code and "AgX" not in code
    read, write = "device const packed_float3* ", "device packed_float3* "
    spec, errors = "constant uint4& spec", "device atomic_uint* errors"
    signatures = {
        "rv_reduce": [read + "film", write + "smallFilm", spec, errors],
        "rv_resolve": [
            read + "film",
            read + "smallFilm",
            read + "lowFiltered",
            write + "fullFiltered",
            spec,
            "constant uint& variant",
            errors,
        ],
    }
    for name, args in signatures.items():
        header = code.split("kernel void " + name + "(", 1)[1].split(") {", 1)[0]
        expected = [f"{arg} [[buffer({i})]]" for i, arg in enumerate(args)]
        assert [" ".join(arg.split()) for arg in header.split(",")] == [
            *expected,
            "uint2 pixel [[thread_position_in_grid]]",
        ]


def test_reduction_planes_and_partial_normal_coverage():
    data = film(
        [(0, 4, 2), (1, 2, 0), (3, 2, 2), (8, 0, 0)],
        normals=[FRONT, ZERO, (1, 0, 0), (-1, 0, 0)],
        albedo=[WHITE, ZERO, (1, 0, 0), (0, 1, 0)],
        detail=[(-10, 5, 2)] * 4,
    )
    assert rv.reduce_film(data, 2, 2) == [(3, 2, 1), ZERO, (0, 0, 0.25), (0.5, 0.5, 0.25)]
    assert data[4:8] == [(-10, 5, 2)] * 4


@pytest.mark.parametrize("variant", [1, 2, 3])
def test_constants_sky_single_cell_and_reset(variant):
    hdr = (32, 0.125, 1e-9)
    a = film([hdr] * 4, detail=[(-500, 10, 5)] * 4)
    b = film([ZERO] * 4, normals=[ZERO] * 4, albedo=[ZERO] * 4)
    assert run(a, 2, 2, variant) == [hdr] * 4
    assert run(b, 2, 2, variant) == [ZERO] * 4
    assert run(a, 2, 2, variant) == [hdr] * 4
    # Do not restore a difference between uniform raw and filtered light.
    assert run(a, 2, 2, variant, [WHITE]) == [WHITE] * 4


@pytest.mark.parametrize("variant", [1, 2, 3])
def test_center_aligned_ramp_and_clamped_corners(variant):
    low = [(v,) * 3 for v in (0, 4, 8, 12)]
    actual = run(film([WHITE] * 16), 4, 4, variant, low)
    assert actual == [(x + y,) * 3 for y in (0, 2, 6, 8) for x in (0, 1, 3, 4)]


@pytest.mark.parametrize("guide", ["normals", "albedo"])
def test_odd_position_edge_with_a_mixed_low_cell(guide):
    left, right = (0, 0, 2), (12, 0, 0)
    colors = ([left] * 3 + [right] * 5) * 4
    surface = FRONT if guide == "normals" else WHITE
    data = film(colors, **{guide: ([ZERO] * 3 + [surface] * 5) * 4})
    assert run(data, 8, 4, 1)[2] == (4.5, 0.0, 1.25)
    for variant in (2, 3):
        assert run(data, 8, 4, variant) == colors


def test_no_coarse_support_uses_same_surface_neighbors():
    # A single-pixel stripe in a different material has no pure reduced cell.
    colors = [ZERO] * 24
    for y, value in enumerate((10, 12, 10, 10)):
        colors[6 * y + 3] = (value,) * 3
    data = film(colors, albedo=[ZERO, ZERO, ZERO, WHITE, ZERO, ZERO] * 4)
    assert run(data, 6, 4, 2)[9] == (12,) * 3
    recovered = run(data, 6, 4, 3)
    weight = (1 - 4 * (2 / 12) ** 2) ** 2
    assert recovered[9] == pytest.approx(((12 + 20 * weight) / (1 + 2 * weight),) * 3)
    assert all(value == ZERO for i, value in enumerate(recovered) if i % 6 != 3)


def test_supported_highlight_survives_without_a_material_edge():
    peak = (32, 8, 2)
    colors = ([ZERO] * 3 + [peak] + [ZERO] * 4) * 6
    data = film(colors)
    assert run(data, 8, 6, 2)[19] == (12, 3, 0.75)
    recovered = run(data, 8, 6, 3)
    assert recovered[18:21] == [ZERO, peak, ZERO]
    assert run(data, 8, 6, 3, [ZERO] * 12)[19] == peak


def test_checker_needs_guide_evidence_to_survive_reduction():
    colors = [WHITE if (x + y) % 2 else ZERO for y in range(4) for x in range(6)]
    flat = film(colors)
    assert rv.reduce_film(flat, 6, 4)[:6] == [(0.5,) * 3] * 6
    assert run(flat, 6, 4, 3) == [(0.5,) * 3] * 24
    assert run(film(colors, albedo=colors), 6, 4, 3) == colors


@pytest.mark.parametrize("index", [0, 7, 23])
def test_isolated_spike_does_not_override_denoising_or_get_border_votes(index):
    colors = [WHITE] * 24
    colors[index] = (1e30, 1e14, 1)
    assert run(film(colors), 6, 4, 3, [WHITE] * 6) == [WHITE] * 24


def test_unsupported_thin_surface_rejects_a_lone_extreme_sample():
    stripe = [ZERO, ZERO, ZERO, WHITE, ZERO, ZERO] * 4
    colors = stripe.copy()
    colors[9] = (1e30,) * 3
    data = film(colors, albedo=stripe)
    assert run(data, 6, 4, 2, [ZERO] * 6)[9] == colors[9]
    assert run(data, 6, 4, 3, [ZERO] * 6) == stripe


def test_near_black_is_finite_and_does_not_create_contrast():
    dim = (1e-10, 2e-11, 0.0)
    data = film([dim, ZERO, dim, ZERO] * 4)
    result = run(data, 4, 4, 3)
    assert all(all(math.isfinite(c) for c in v) for v in result)
    assert result == run(data, 4, 4, 1)


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf, 1e40])
def test_nonfinite_or_unrepresentable_samples_fail_even_in_unused_planes(value):
    data = film([WHITE] * 16)
    low = rv.reduce_film(data, 4, 4)
    bad = (0, value, 0)
    for plane in range(4):
        altered = data.copy()
        altered[plane * 16 + 15] = bad
        with pytest.raises(ValueError):
            rv.reduce_film(altered, 4, 4)
        corrupt = low.copy()
        corrupt[plane * 4 + 3] = bad
        with pytest.raises(ValueError):
            rv.resolve(data, corrupt, [WHITE] * 4, 4, 4, variant=3)
    with pytest.raises(ValueError):
        rv.resolve(data, low, [WHITE] * 3 + [bad], 4, 4, variant=1)


@pytest.mark.parametrize("plane,bad", [(2, (1, 1, 0)), (3, (-0.01, 0, 0)), (3, (0, 0, 1.01))])
def test_invalid_guides_cannot_cancel_in_an_average(plane, bad):
    data = film([WHITE] * 4)
    low = rv.reduce_film(data, 2, 2)
    low[plane] = bad
    with pytest.raises(ValueError, match="guide"):
        rv.resolve(data, low, [WHITE], 2, 2, variant=2)
    data[plane * 4] = bad
    with pytest.raises(ValueError, match="guide"):
        rv.reduce_film(data, 2, 2)


def test_bad_dimensions_buffers_and_dispatch_settings():
    data = film([WHITE] * 4)
    small = rv.reduce_film(data, 2, 2)
    for w, h in ((1, 4), (4, 1), (0, 2), (2, 4)):
        with pytest.raises(ValueError):
            rv.reduce_film(data, w, h)
    for variant, spp in ((0, 1), (4, 1), (True, 2), (3, 0)):
        with pytest.raises(ValueError):
            rv.resolve(data, small, [WHITE], 2, 2, variant=variant, spp=spp)
    with pytest.raises(ValueError):
        rv.resolve(data, small, [], 2, 2, variant=1)
