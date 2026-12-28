"""Checks for the comparison, a declared failure and the narrow file contract."""

import importlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
study = importlib.import_module("experiments.edge_transfer.study")
crop, plate, measure = study.crop, study.plate, study.measure


@pytest.fixture(scope="module")
def engine():
    if not shutil.which("c++"):
        pytest.skip("needs C++17")
    with crop.compiler() as solver:
        yield solver


def test_error_normalization_and_temporal_endpoint():
    source = np.array([[[2, 2, 2, 1], [0, 0, 0, 0]]], "f")
    second = source[:, ::-1]
    a = measure.Series()
    a.add(7, source, source, whole=True)
    a.add(8, second, source, whole=True)
    assert a.report() == pytest.approx(
        {
            "alpha": 1,
            "black": 2,
            "white": 1,
            "clipped": 1,
            "removed": 0,
            "temporal": 2,
            "peak": 1,
            "frame": 8,
            "xy": [0, 0],
            "signed": -1,
            "frames": 2,
            "alpha_excursion": 0,
            "max_composite_error": 2,
            "mass_drift": 0,
        }
    )
    with pytest.raises(ValueError):
        a.add(9, source, np.zeros_like(source), whole=True)
    with pytest.raises(ValueError):
        measure.Series().report()


def test_do_not_report_unmeasured_conservation():
    ref = np.ones((1, 1, 4), np.float32)
    repeat = ref * 0.75
    yes, no = measure.Series(), measure.Series()
    yes.add(3, repeat, ref, whole=True)
    no.add(3, repeat, ref, whole=False)
    assert yes.report()["mass_drift"] == 0.25
    assert no.report()["alpha"] == 0.25
    assert "mass_drift" not in no.report()
    with pytest.raises(ValueError, match="conservation"):
        no.add(4, repeat, ref, whole=True)


@pytest.mark.parametrize("hidden", [np.nan, 2.0])
def test_masked_values_cannot_bypass_validation(engine, hidden):
    plain = np.zeros((8, 8, 4), np.float32)
    plain[4, 4, 3] = hidden
    masked = np.ma.array(plain, mask=False)
    masked.mask[4, 4, :] = True
    for mode in ("continuous", "sharp"):
        with pytest.raises(ValueError):
            engine.crop(masked, 3.42, 3.11, 1, 1, mode)
        with pytest.raises(ValueError):
            engine.crop(plain, 3.42, 3.11, 1, 1, mode)


def test_filter_gate_has_no_mean_only_escape():
    def row(coverage, motion=0, drift=0, excursion=0):
        return {
            "alpha": coverage,
            "temporal": motion,
            "mass_drift": drift,
            "alpha_excursion": excursion,
        }

    q = {"continuous": row(1, 2), "sharp": row(0.1, 0.2), "cubic": row(0.2), "lanczos": row(0.3)}
    assert measure.progress({"a": q})["pass"]
    for failure in [row(0.51), row(0, 1.1), row(0.1, 0, 2e-6), row(0.1, 0, 0, 1.1e-6)]:
        assert not measure.progress({"a": q, "b": dict(q, sharp=failure)})["pass"]
    assert not measure.progress({"a": dict(q, cubic=row(0.09))})["pass"]
    with pytest.raises(ValueError):
        measure.progress({})


def test_held_out_and_failure_cases(engine):
    controls = measure.fixtures(engine, study.challenge, ["challenge_clover"])
    assert controls["resolved"]["pass"]
    glass = controls["cases"]["challenge_glass"]
    assert glass["sharp"]["alpha"] > glass["lanczos"]["alpha"] > 0
    assert glass["sharp"]["peak"] > 0.30
    assert glass["lanczos"]["removed"] > 0
    for scores in controls["cases"].values():
        assert all(s["frames"] == 24 for s in scores.values())
        for row in scores.values():
            assert row["clipped"] <= row["alpha"]


def test_development(engine):
    controls = measure.fixtures(engine, study.targets, study.CLEAR)
    assert controls["resolved"]["pass"]
    cases = controls["cases"]
    assert set(controls["resolved"]["each"]) == {"quad", "rectangles", "circle", "notch"}
    assert cases["filaments"]["sharp"]["alpha"] > 0.4
    assert cases["quad"]["sharp"]["peak"] > 0.3
    assert cases["overlap"]["sharp"]["black"] > cases["overlap"]["sharp"]["alpha"]


def test_rounding_limit(engine):
    img = np.ones((11, 11, 4), "f")
    img[:, :, :3] = 16
    a = engine.crop(img, 3.1091062468635675, 3.652733016102367, 4, 4, "sharp")
    assert plate.rounding(a) in (0, 16)
    crop.validate(a)
    assert a.max() <= 16
    img[1, 0, :] = np.array([16, 2, 1, 1]) * (1 + np.finfo("f").eps)
    assert plate.rounding(img) == 1
    assert tuple(img[1, 0, :]) == (16, 2, 1, 1)
    img[1, 0, 3] = 1.00001
    with pytest.raises(ValueError, match="excursion"):
        plate.rounding(img)


def test_wrong_file_does_not_reach_decoder(tmp_path, monkeypatch):
    def refuse(*args):
        pytest.fail("codec should never run")

    monkeypatch.setattr(plate, "_ffmpeg", refuse)
    p = tmp_path / "a.exr"
    p.write_bytes(b"v/1\1\2\0\0\0")
    expected = plate.digest(p.read_bytes())
    link = tmp_path / "link.exr"
    link.symlink_to(p)
    for name, digest in ((p, "0" * 64), (p, expected), (link, expected)):
        with pytest.raises(ValueError):
            plate.read(name, digest)
    link.unlink()
    link.hardlink_to(p)
    with pytest.raises(ValueError, match="regular file"):
        plate.read(p, expected)


def test_wrong_metadata(tmp_path):
    cards = study.rendered.cards
    doc = {
        "script_sha256": plate.digest(Path(cards.__file__).read_bytes()),
        "device": "CPU",
        "threads": 2,
        "samples": cards.SAMPLES,
        "seeds": cards.SEEDS,
        "lens_mm": 45,
        "sensor_width_mm": 36,
        "wide_sensor_width_mm": 45,
        "seconds": 3,
        "frames": [dict(next(cards.shots()), projection_max_px=0.00002, native="../other.exr")],
    }
    with pytest.raises(ValueError, match="filename"):
        next(study.rendered._samples(tmp_path, json.dumps(doc)))
    for key, bad in (("samples", 64), ("seeds", {}), ("seconds", -3), ("device", "GPU")):
        with pytest.raises(ValueError, match="renderer"):
            next(study.rendered._samples(tmp_path, json.dumps(dict(doc, **{key: bad}))))


def test_associated_full_float_file(engine, tmp_path, capsys):
    if not shutil.which("ffmpeg") or not re.match(
        rb"ffmpeg version 9\.1\b", subprocess.check_output(["ffmpeg", "-version"])
    ):
        pytest.skip("rehearsed with FFmpeg 9.1 alpha mode")
    img = study.targets.frame("quad", 2, 192, 120)
    raw = plate.encode(img)
    src, dst = tmp_path.resolve() / "source.exr", tmp_path.resolve() / "new.exr"
    src.write_bytes(raw)
    expected = plate.digest(raw)
    plate.main([str(src), expected, str(dst), "8.12", "9.71", "172", "100", "--box-opaque"])
    result = json.loads(capsys.readouterr().out)
    assert result["mode"] == "sharp"
    assert np.array_equal(
        plate.read(dst, result["output_sha256"]), engine.crop(img, 8.12, 9.71, 172, 100, "sharp")
    )
    with pytest.raises(FileExistsError):
        plate.transfer(engine, src, expected, dst, 9, 9, 170, 100, "continuous")
    with pytest.raises(ValueError, match="signed"):
        plate.transfer(engine, src, expected, tmp_path / "signed.exr", 9, 9, 170, 100, "lanczos")
    for bad in [raw[:-1], raw + b"x", raw[:17], raw.replace(b"channels\0", b"zhannels\0", 1)]:
        with pytest.raises(ValueError):
            plate.decode(bad)
    assert src.read_bytes() == raw
