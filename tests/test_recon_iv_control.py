"""CPU-only receipt pairing, raw-array and tiled-oracle regression tests."""

import json
import sys
from hashlib import sha256
from itertools import islice

import pytest

from experiments import recon_iv_control as control
from experiments import recon_iv_filter as oracle
from experiments.recon_iv_run import Trial

np = pytest.importorskip("numpy")


def _write(folder, name, data):
    path = folder / name
    path.write_bytes(data)
    return sha256(data).hexdigest()


@pytest.fixture
def study(tmp_path, monkeypatch):
    """Stand in for native receipts only, retaining the real seven-arm control plan."""
    calls = []

    def receipt(trial, parent, finish):
        assert parent == finish == tmp_path
        calls.append(trial.tag)
        return json.loads((parent / trial.tag / "result.json").read_bytes())

    monkeypatch.setattr(Trial, "receipt", receipt)
    for arm, trial in control.plan.controls():
        folder = tmp_path / trial.tag
        folder.mkdir()
        w, h = (6, 4) if trial.scene == "hero" else (8, 6)
        writes = []
        for i, frame in enumerate(map(int, trial.selected.split(",")), 1):
            film = np.zeros((4, h, w, 3), dtype="<f4")
            film[0], film[1], film[2], film[3] = frame, -0.25, [0, 0, 1], 0.5
            data = {"film": film, "resolved": film[0].copy()}
            if arm == "fast" or (arm == "balanced" and frame == 69):
                data["resolved"][0, 0, 0] += 1
            if trial.variant:
                small = film[:, ::2, ::2].copy()
                small[1] = 0
                data.update(small=small, low=small[0])
            raw = {k: _write(folder, f"{k}-{i}.f32", v.tobytes()) for k, v in data.items()}
            writes.append({"frame": frame, "sha256": raw["resolved"], "raw": raw})
        result = {
            "build": "a" * 64,
            "profile": 2,
            "mode": 2,
            "seed": 37,
            "samples": 4,
            "size": [w, h],
            "capture": True,
            "writes": writes,
            "wall_s": 100,
        }
        _write(folder, "result.json", json.dumps(result).encode())
    return tmp_path, calls


def test_all_poses_hashes_differences_and_write_once(study, monkeypatch):
    root, calls = study
    dest = root / "controlled.json"
    monkeypatch.setattr(sys, "argv", ["control", str(root), str(root), str(dest)])
    control.main()
    text = dest.read_text()
    result = json.loads(text)
    assert len(calls) == len(set(calls)) == len(result["receipt_sha256"]) == 14
    assert result["arrays"] == 80 and result["frames"] == 28
    assert result["finite_values"] == 2 * (24 + 48) * (7 * 60 + 3 * 15) // 4
    assert str(root) not in text and "wall_s" not in text and text.count("\n") == 1
    assert [p["frame"] for p in result["poses"]] == [1, 48, 58, 69]
    for p in result["poses"]:
        assert set(p["oracle"]) == {"linear", "guided", "detail"}
        assert set(p["array_sha256"]["resolved"]) == set(control.plan.ARMS)
        assert not any(p["differs"]["high_vs_default"].values())
        assert p["differs"]["balanced_vs_high"]["resolved"] == (p["frame"] == 69)
        assert all(p["differs"]["fast_vs_default"].values())
    for stats in result["oracle"].values():
        assert stats["max_scaled"] == stats["max_abs"] == 0
        assert stats["channels"] == 2 * (24 + 48) * 3 * 3
    with pytest.raises(ValueError, match="new report"):
        control.main()
    assert dest.read_text() == text


@pytest.mark.parametrize("kind", ["film", "small", "low"])
def test_valid_individual_hashes_cannot_disguise_a_different_common_input(study, kind):
    root, _ = study
    folder = root / "raw-hero-guided"
    receipt = json.loads((folder / "result.json").read_bytes())
    filename = f"{kind}-2.f32"
    data = bytearray((folder / filename).read_bytes())
    data[0] ^= 1
    receipt["writes"][1]["raw"][kind] = _write(folder, filename, data)
    _write(folder, "result.json", json.dumps(receipt).encode())
    with pytest.raises(ValueError, match=f"Different {kind}"):
        control.verify(root, root)


def test_missing_method_rejected(study, monkeypatch):
    root, _ = study
    controls = control.plan.controls
    monkeypatch.setattr(control.plan, "controls", lambda: islice(controls(), 13))
    with pytest.raises(ValueError, match="Incomplete"):
        control.verify(root, root)


def test_changed_array_after_receipt(study):
    root, _ = study
    path = root / "raw-hero-default" / "resolved-1.f32"
    path.write_bytes(bytes(path.stat().st_size))
    with pytest.raises(ValueError, match="Changed resolved array"):
        control.verify(root, root)


@pytest.mark.parametrize("kind", ["film", "small", "low", "resolved"])
def test_nonfinite_even_outside_sample_grid(tmp_path, kind):
    low = kind in ("small", "low")
    side = 24 if low else 48
    x = next(i for i in range(24) if i not in control._points(48, 48)["x"])
    data = np.zeros((4 if kind in ("film", "small") else 1, side, side, 3), dtype="<f4")
    data[-1, 0, x if low else 2 * x, 1] = np.nan
    digest = _write(tmp_path, f"{kind}-1.f32", data.tobytes())
    with pytest.raises(ValueError, match="Nonfinite"):
        control._arrays(tmp_path, 1, 48, 48, {kind: digest})


@pytest.mark.parametrize("variant", [1, 2, 3])
def test_sparse_halo_matches_whole_image_oracle_including_boundaries(variant):
    w, h = 12, 8
    rng = np.random.default_rng(170)
    film = rng.random((4, h, w, 3), dtype=np.float32)
    film[2] = [0, 0, 1]
    film[3] = 0.5
    film[3, :, 5] = 0
    packed = film.reshape(-1, 3).tolist()
    small = np.array(oracle.reduce_film(packed, w, h), dtype="<f4").reshape(4, h // 2, w // 2, 3)
    low = rng.random((1, h // 2, w // 2, 3), dtype=np.float32)
    expected = oracle.resolve(
        packed,
        small.reshape(-1, 3).tolist(),
        low.reshape(-1, 3).tolist(),
        w,
        h,
        variant=variant,
        spp=4,
    )
    resolved = np.array(expected, dtype="<f4").reshape(1, h, w, 3)
    data = {"film": film, "resolved": resolved, "small": small, "low": low}
    grid = {"x": [0, 2, 5], "y": [0, 1, 3]}
    stats = control._probe(data, grid, variant, 4)
    assert stats["reduce"]["channels"] == stats["resolve"]["channels"] == 9 * 12
    assert 0 < stats["resolve"]["max_scaled"] < 2**-23
    resolved[0, -1, -1, 1] += 1
    with pytest.raises(ValueError, match="resolve exceeds"):
        control._probe(data, grid, variant, 4)
    small[0, 1, 2, 2] += 1
    with pytest.raises(ValueError, match="reduce exceeds"):
        control._probe(data, grid, variant, 4)
