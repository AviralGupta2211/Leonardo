"""Small CPU fixtures for the #170 exhaustive support-boundary diagnostic."""

import json
import os
import sys
from hashlib import sha256
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

from experiments import recon_iv_filter as oracle
from experiments import recon_iv_precision as study


def _data(film, filtered=None):
    """Round a whole-image scalar result as a synthetic device observation."""
    _, h, w, _ = film.shape
    packed = film.reshape(-1, 3).tolist()
    small = np.array(oracle.reduce_film(packed, w, h), dtype="<f4").reshape(4, h // 2, w // 2, 3)
    low = small[0:1].copy() if filtered is None else filtered
    data = {"film": film, "small": small, "low": low}
    for i, arm in enumerate(("linear", "guided", "detail"), 1):
        result = oracle.resolve(
            packed,
            small.reshape(-1, 3).tolist(),
            low.reshape(-1, 3).tolist(),
            w,
            h,
            variant=i,
            spp=4,
        )
        data[arm] = np.array(result, dtype="<f4").reshape(h, w, 3)
    return data


def _spike(eps=2**-27):
    """At (3,2) only the right two low taps survive, with total spatial weight 1/4.

    Two dim peers bound the spike. One bright neighbor has guide weight below 1/2,
    so it adds contrast support without raising the ceiling. At zero normal offset,
    the unbounded oracle result is 1 + (8 - 1) * (1 - 12 * 0.2**2)**2 / 2.
    """
    film = np.zeros((4, 6, 6, 3), dtype="<f4")
    film[0] = 1
    film[0, 2:4, 3] = 8
    film[2, :, 4:, :2] = eps
    film[3, :, 2:4, 0] = 1
    film[3, 2, 2:4, 0] = 0
    film[3, 3, 3, 0] = 0.2
    return _data(film)


def test_one_float32_boundary_crossing_reproduces_strict_scalar_clamp():
    data = _spike()
    assert (data["detail"][2, 3] == 1).all()
    data["detail"][2, 3] = 1 + 7 * (1 - 12 * 0.2**2) ** 2 / 2
    result = study._scan(data, 4, rows=2)
    (case,) = result["detail_examples"]
    assert case["xy"] == [3, 2]
    assert case["mass_binary64"] == 0.24999999999999978
    assert case["mass_rounded"] == case["mass_float32"] == 0.25
    assert case["above_before"] == [0, 1, 2] and not case["above_after"]
    assert case["before"]["max_scaled"] > 0.47 and case["after"]["max_scaled"] < 1e-7
    counts = result["support"]
    assert counts["rounded_crossings"] == counts["float32_crossings"] == 1
    assert counts["changed_pixels"] == 1 and counts["cleared_channels"] == 3
    assert counts["smoothstep_changes"] == counts["above_outside_crossings"] == 0
    stats = result["comparisons"]
    assert stats["detail"]["above_pixels"] == 1
    assert stats["detail"]["worst_xy_plane_channel"] == [3, 2, 0, 0]
    assert stats["detail_boundary"]["above_channels"] == 0


def test_existing_sparse_probe_misses_a_real_crossing_outside_its_grid():
    film = np.zeros((4, 24, 36, 3), dtype="<f4")
    film[0] = 1
    film[:, 18:, 30:] = _spike()["film"]
    data = _data(film)
    data["detail"][20, 33] = 1.9464
    raw = {**data, "resolved": data["detail"][None]}
    grid = study.control._points(36, 24)
    assert study.control._probe(raw, grid, 3, 4)["resolve"]["max_scaled"] == 0
    with pytest.raises(ValueError, match="resolve exceeds"):
        study.control._probe(raw, {"x": [16], "y": [10]}, 3, 4)
    (case,) = study._scan(data, 4)["detail_examples"]
    assert case["xy"] == [33, 20] and not case["on_sparse_grid"]
    assert case["above_before"] == [0, 1, 2] and not case["above_after"]


def test_exact_quarter_is_unclamped_and_lower_mass_is_clamped():
    exact = _spike(0)
    assert exact["detail"][2, 3] == pytest.approx([1.9464] * 3)
    assert study._scan(exact, 4)["support"]["rounded_crossings"] == 0
    below = _spike(2**-10)
    assert (below["detail"][2, 3] == 1).all()
    assert study._scan(below, 4)["support"]["float32_crossings"] == 0


def test_rounded_mass_is_distinct_from_single_precision_tap_arithmetic():
    data = _spike(2**-14)
    data["detail"][2, 3, 2] = 2
    result = study._scan(data, 4)
    (case,) = result["detail_examples"]
    assert case["mass_rounded"] < 0.25 == case["mass_float32"]
    assert case["above_before"] == case["above_after"] == [2]
    counts = result["support"]
    assert counts["rounded_crossings"] == 0
    assert counts["float32_crossings"] == counts["rounded_vs_float32_disagreements"] == 1
    assert counts["above_outside_crossings"] == counts["residual_channels"] == 1


def test_float32_taps_match_individually_rounded_scalar_steps_at_edges_and_interior():
    rng = np.random.default_rng(179)
    film = rng.random((4, 6, 8, 3), dtype=np.float32) / 4
    small = rng.random((4, 3, 4, 3), dtype=np.float32) / 4
    actual = study._mass32(film, small, 0, 6)

    def single(value):
        return float(np.float32(value))

    def distance(a, b):
        total = 0
        for u, v in zip(a.tolist(), b.tolist(), strict=True):
            total = single(total + single(single(u - v) ** 2))
        return total

    for y, x in np.ndindex(6, 8):
        j, i = y // 2, x // 2
        v = min(2, j + 1) if y % 2 else max(0, j - 1)
        u = min(3, i + 1) if x % 2 else max(0, i - 1)
        mass = 0
        for a, b, weight in ((j, i, 9), (j, u, 3), (v, i, 3), (v, u, 1)):
            normal = distance(film[2, y, x], small[2, a, b])
            albedo = distance(film[3, y, x], small[3, a, b])
            gate = max(0, single(single(1 - 4 * normal) - single(12 * albedo)))
            mass = single(mass + single(single(gate**2) * weight / 16))
        assert actual[y, x] == mass


def test_changes_can_introduce_failures_and_crossings_need_not_change_output():
    data = _spike()
    result = study._scan(data, 4)
    assert result["support"]["introduced_channels"] == 3
    assert result["comparisons"]["detail"]["above_channels"] == 0
    film = data["film"]
    film[0] = 1  # Same guide disagreement, no isolated peak.
    counts = study._scan(_data(film), 4)["support"]
    assert counts["rounded_crossings"] == 1 and counts["changed_pixels"] == 0


def test_rounding_the_entire_mass_can_move_the_blend_without_a_clamp():
    film = _spike(2**-15)["film"]
    film[0] = 1  # Local equals raw, so the contrast gain vanishes.
    low = np.full((1, 3, 3, 3), 0.02, dtype="<f4")
    counts = study._scan(_data(film, low), 4)["support"]
    assert counts["rounded_crossings"] == counts["smoothstep_changes"] == 1
    assert counts["rounded_input_changed_pixels"] == counts["rounded_input_vs_boundary_pixels"] == 1
    assert counts["changed_pixels"] == 0


@pytest.mark.parametrize("h,w", [(2, 2), (10, 14), (18, 8)])
def test_strip_edges_and_short_last_strip_match_whole_frame(h, w):
    rng = np.random.default_rng(182)
    film = rng.random((4, h, w, 3), dtype=np.float32)
    film[0] *= 5
    film[1] -= 0.5
    film[2:] *= 0.15
    low = rng.random((1, h // 2, w // 2, 3), dtype=np.float32)
    data = _data(film, low)
    full = study._scan(data, 4, rows=h)
    assert full == study._scan(data, 4, rows=2) == study._scan(data, 4, rows=4)
    for stage, stats in full["comparisons"].items():
        assert stats["channels"] == 3 * w * h
        assert stats["pixels"] == (w * h // 4 if stage == "reduce" else w * h)
        assert stats["above_channels"] == 0


def test_every_plane_and_channel_counts_even_when_examples_are_capped():
    data = _data(np.zeros((4, 6, 8, 3), dtype="<f4"))
    data["small"][0, -1, -1, 0] = 1
    data["small"][3, -1, -1, 2] = 0.5
    data["linear"][0, 0, 0] = study.control.TOLERANCE["resolve"]  # Equality passes.
    data["guided"][-1, -1, 1] = 1
    data["detail"][:] = 2
    result = study._scan(data, 4, rows=2)
    stats = result["comparisons"]
    assert stats["reduce"]["above_pixels"] == 1 and stats["reduce"]["above_channels"] == 2
    assert stats["reduce"]["worst_xy_plane_channel"] == [3, 2, 0, 0]
    assert stats["linear"]["above_channels"] == 0
    assert stats["guided"]["worst_xy_plane_channel"] == [7, 5, 0, 1]
    assert stats["detail"]["above_pixels"] == 48
    assert result["support"]["residual_channels"] == 144
    assert len(result["detail_examples"]) == study.MAX_EXAMPLES
    assert result["detail_examples"][-1]["xy"] == [7, 1]


def test_nonfinite_device_or_invalid_strip_rejected():
    data = _spike()
    with pytest.raises(ValueError, match="even strips"):
        study._scan(data, 4, rows=3)
    data["linear"][-1, -1, 0] = np.nan
    with pytest.raises(ValueError, match="Nonfinite"):
        study._scan(data, 4, rows=2)


@pytest.fixture
def replay(tmp_path, monkeypatch):
    """Use the real archived receipt pins with synthetic small array payloads."""
    calls = []

    def verify(parent, finish):
        assert parent == tmp_path and finish == tmp_path / "finish"
        calls.append("verify")
        return json.loads(study.ARCHIVE.read_bytes())

    def load(parent, pose, index):
        calls.append((pose["scene"], pose["frame"], index))
        return _spike()

    dest = tmp_path / "precision.json"
    monkeypatch.setattr(study.control, "verify", verify)
    monkeypatch.setattr(study, "_load", load)
    monkeypatch.setattr(sys, "argv", ["precision", str(tmp_path), str(tmp_path), str(dest)])
    return calls, dest


def test_rechecks_both_sides_sanitizes_and_writes_once(replay, capsys):
    calls, dest = replay
    study.main()
    assert calls == [
        "verify",
        ("hero", 1, 1),
        ("hero", 48, 2),
        ("fill", 58, 1),
        ("fill", 69, 2),
        "verify",
    ]
    text = dest.read_text()
    assert str(dest.parent) not in text and text.count("\n") == 1 and ".f32" not in text
    report = json.loads(text)
    assert not report["speed_credit"] and len(report["receipt_sha256"]) == 14
    assert report["source_sha256"]["recon_iv_precision.py"] == study.digest(Path(study.__file__))
    assert report["support"]["pixels"] == 144
    assert report["summary"]["detail_boundary"]["above_channels"] == 12
    assert report["summary"] == json.loads(capsys.readouterr().out)["summary"]
    with pytest.raises(ValueError, match="new report"):
        study.main()
    assert dest.read_text() == text


@pytest.mark.parametrize("when", [1, 2])
def test_even_self_consistent_replacement_receipts_cannot_change_the_panel(
    replay, monkeypatch, when
):
    calls, dest = replay
    verify = study.control.verify

    def changed(*args):
        panel = verify(*args)
        if calls.count("verify") == when:
            panel["receipt_sha256"]["raw-fill-balanced"] = "a" * 64
        return panel

    monkeypatch.setattr(study.control, "verify", changed)
    with pytest.raises(ValueError, match="Unpinned raw panel"):
        study.main()
    assert not dest.exists()


@pytest.mark.parametrize(
    "name", ["recon_iv_filter.py", "recon_iv_filter.metal", "recon_iv_precision.py"]
)
def test_changed_source_during_scan_blocks_publication(replay, monkeypatch, name):
    calls, dest = replay
    digest = study.digest

    def changed(path):
        return "0" * 64 if len(calls) > 1 and path.name == name else digest(path)

    monkeypatch.setattr(study, "digest", changed)
    with pytest.raises(ValueError, match="Changed source"):
        study.main()
    assert not dest.exists()


def test_array_substitution_after_receipt_is_rejected(tmp_path):
    data = _spike()
    hashes = {"resolved": {}}
    for arm in study.ARMS:
        folder = tmp_path / f"raw-hero-{arm}"
        folder.mkdir()
        raw = data[arm].tobytes()
        (folder / "resolved-1.f32").write_bytes(raw)
        hashes["resolved"][arm] = sha256(raw).hexdigest()
    for kind in ("film", "small", "low"):
        raw = data[kind].tobytes()
        (tmp_path / "raw-hero-detail" / f"{kind}-1.f32").write_bytes(raw)
        hashes[kind] = sha256(raw).hexdigest()
    pose = {"scene": "hero", "size": [6, 6], "array_sha256": hashes}
    actual = study._load(tmp_path, pose, 1)
    assert all(
        np.array_equal(actual[k], v) and not actual[k].flags.writeable for k, v in data.items()
    )
    del actual
    (tmp_path / "raw-hero-linear/resolved-1.f32").write_bytes(bytes(data["linear"].nbytes))
    with pytest.raises(ValueError, match="Changed resolved"):
        study._load(tmp_path, pose, 1)


def test_retained_fill_58_worst_pixel():
    """Opt in to a quick check of the reported #179 location without a full scan."""
    output = os.environ.get("LEONARDO_RETAINED_OUTPUT")
    if not output:
        pytest.skip("Set LEONARDO_RETAINED_OUTPUT to the retained development output tree")
    parent = Path(output) / "dec26/reconstruction-study"
    assert study.digest(study.ARCHIVE) == study.CONTROL
    panel = json.loads(study.ARCHIVE.read_bytes())
    pose = panel["poses"][2]
    assert (pose["scene"], pose["name"], pose["frame"]) == ("fill", "edit", 58)
    for arm in study.ARMS:
        tag = f"raw-fill-{arm}"
        assert study.digest(parent / tag / "result.json") == panel["receipt_sha256"][tag]
    data = study._load(parent, pose, 1)
    raw = {**data, "resolved": data["detail"][None]}
    with pytest.raises(ValueError, match="resolve exceeds"):
        study.control._probe(raw, {"x": [181], "y": [91]}, 3, 4)

    # One low-cell halo. Only the central children have complete neighborhoods.
    crop = {}
    for kind, array in data.items():
        s = 2 if kind in ("small", "low") else 1
        crop[kind] = array[..., 180 // s : 186 // s, 360 // s : 366 // s, :]
    cases = study._scan(crop, 4)["detail_examples"]
    point = next(item for item in cases if item["xy"] == [3, 2])
    assert point["mass_binary64"] == 0.24999999999999978
    assert point["mass_float32"] == point["mass_rounded"] == 0.25
    assert point["before"]["max_scaled"] == pytest.approx(0.0010580468763310574)
    assert point["after"]["max_abs"] < 2.1e-8 and not point["above_after"]
