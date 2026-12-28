"""Synthetic native frames, in-memory pixel I/O and staging checks for CONTACT."""

import hashlib
import importlib
import io
import json
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
weave = importlib.import_module("experiments.contact_film.weave")

ROI = np.s_[352:768, 1120:1760]


def _plate(covered):
    # Ramp outside the tile exercises both byte extremes and channel order.
    rgb = np.empty((1080, 1920, 3), np.uint8)
    rgb[..., 0] = np.arange(1920).astype(np.uint8)
    rgb[..., 1] = np.arange(1080).astype(np.uint8)[:, None]
    rgb[..., 2] = 255 - rgb[..., 0]
    crop = rgb[ROI]
    crop[:] = (64, 80, 96)
    if covered:
        crop[:, 200:440] = (218, 148, 130)
        crop[:, 440:] = (244, 212, 203)
    rgb.flags.writeable = False
    return rgb


def _still(rig, frame, width):
    assert width == 320
    rgba = np.zeros((180, 320, 4), np.uint16)
    rgba[78:102, 112:208, frame - 1] = 65535  # red, green, blue on successive exposures
    rgba[78:102, 112:208, 3] = 65535
    rgba.flags.writeable = False
    return rgba


def test_native_rows_crossing_and_reveal_against_the_frozen_control(monkeypatch):
    clear, covered = _plate(False), _plate(True)
    frames = [clear, clear, covered, clear, clear, clear]
    selected = [0, 2, 5]
    digests = {i: hashlib.sha256(frames[i]).hexdigest() for i in selected}
    monkeypatch.setattr(weave.plate, "frames", lambda source: enumerate(frames))
    monkeypatch.setattr(weave, "still", _still)
    monkeypatch.setattr(weave.track, "REFERENCE_FRAME", 1)
    tracks = [
        {"i": i, "valid": True, "x": 1390 + 16 * i, "y": 603.75, "width": 150, "roll_deg": 0}
        for i in range(6)
    ]
    poses = [dict(tracks[i], source=i, frame=f, active=f >= 2) for f, i in enumerate(selected, 1)]
    plan = {"poses": poses, "cues": [[2, "press"]]}
    rows = weave.rows(None, plan, tracks, None, 320)
    for pose, (f, live, layers, fixed, report) in zip(poses, rows, strict=True):
        i = pose["source"]
        assert f == report["frame"] == pose["frame"]
        assert report["source"] == i and report["input_rgb"] == digests[i]
        json.dumps(report, allow_nan=False)
        tracked, simple = report["tracked"], report["fixed"]
        assert tracked["trail"] == [8, 0] and simple["trail"] == [0, 0]
        assert live.shape == (1080, 1920, 3) and live.dtype == np.uint16
        assert fixed.shape == (416, 640, 3) and fixed.dtype == np.uint16

        original = frames[i].astype(np.uint16) * 257
        # Count differences over the entire gate, independently of the module's BOX.
        changed = np.any(live != original, axis=2)
        assert changed.sum() == changed[ROI].sum() == tracked["changed"]
        assert np.any(fixed != original[ROI], axis=2).sum() == simple["changed"]
        assert tracked["leaked"] == 0
        # The fixed attachment stays at frame 1 of the native stream and holds
        # the first active element even when the third element changes colour.
        assert np.argmax(fixed[250, 286]) == (0 if f == 1 else 1)
        assert fixed[250, 286].max() == 65535
        columns = np.flatnonzero(fixed[250].max(axis=1) == 65535)
        assert columns.mean() == pytest.approx(286, abs=0.1)

        x = 270 + i * 16
        projected = layers["Coverage"].sum(axis=0)
        assert np.average(np.arange(640), weights=projected) == pytest.approx(x, abs=0.1)
        if i == 2:
            assert tracked["covered"] > 0 and simple["leaked"] > 0
            assert tracked["visible"] == 0 and not changed.any()
            assert layers["Shadow"].max() > 0 and not layers["Visible"].any()
        else:
            assert tracked["covered"] == simple["leaked"] == 0
            assert tracked["visible"] == pytest.approx(1) and changed[ROI][250, x]
            assert np.argmax(live[ROI][250, x]) == f - 1
            assert not layers["Foreground"].any()
    assert digests == {i: hashlib.sha256(frames[i]).hexdigest() for i in selected}


@pytest.mark.parametrize("channels", [1, 3])
def test_full_range_planes_and_rgb_survive_in_memory_storage(monkeypatch, channels):
    codes = np.array([[0, 1, 256], [257, 32768, 65535]], np.uint16)
    pixels = codes if channels == 1 else np.stack((codes, codes[::-1], 65535 - codes), axis=2)
    stream = io.BytesIO()
    monkeypatch.setattr(
        weave, "fresh", lambda path: SimpleNamespace(open=lambda mode: nullcontext(stream))
    )
    weave.save(None, pixels)
    raw = cv2.imdecode(np.frombuffer(stream.getvalue(), np.uint8), cv2.IMREAD_UNCHANGED)
    # An independent channel check catches matching errors in both directions.
    np.testing.assert_array_equal(raw, pixels if channels == 1 else pixels[..., ::-1])
    monkeypatch.setattr(weave.plate, "physical", lambda path: path)
    monkeypatch.setattr(cv2, "imread", lambda path, mode: raw)
    np.testing.assert_array_equal(weave.load(None, codes.shape, channels), pixels)


def test_element_lookup_preserves_alpha_and_rejects_bad_decodes(monkeypatch):
    raw = np.full((9, 16, 4), (5, 500, 50000, 32768), np.uint16)
    monkeypatch.setattr(weave.plate, "physical", lambda path: path)

    def decode(path, mode):
        assert Path(path) == Path("rig/Elements/0007.png")
        assert mode == cv2.IMREAD_UNCHANGED
        return raw

    monkeypatch.setattr(cv2, "imread", decode)
    rgba = weave.still(Path("rig"), 7, 16)
    assert np.all(rgba == (50000, 500, 5, 32768))
    for invalid in (None, raw[1:], raw[..., :3], raw.astype(np.uint8)):
        monkeypatch.setattr(cv2, "imread", lambda path, mode, value=invalid: value)
        with pytest.raises(ValueError, match="image format"):
            weave.still(Path("rig"), 7, 16)
    for bad in (raw.astype(np.uint8), raw[..., 0].ravel()):
        with pytest.raises(ValueError, match="16-bit"):
            weave.save(None, bad)


@pytest.fixture
def assembly(monkeypatch, tmp_path):
    # Only synthetic records go to the disposable staging tree. Capture every
    # plane in memory so integrity and failure checks require no image files.
    root = tmp_path.resolve()
    study, rig, dest = (root / name for name in ("study", "rig", "assembly"))
    study.mkdir()
    rig.mkdir()
    weave.write(study / "tracks.json", {"rows": []})
    plan = {"timestamps_ms": [0], "cues": [[1, "press"]]}
    monkeypatch.setattr(cv2, "setNumThreads", lambda n: None)
    monkeypatch.setattr(weave, "version", lambda: {"version": "test"})
    monkeypatch.setattr(weave.plate, "rights", lambda source: {"synthetic": True})
    monkeypatch.setattr(weave.plate, "probe", lambda source: [0])
    monkeypatch.setattr(weave.fitting, "verify", lambda study, pin: plan)
    monkeypatch.setattr(weave.fitting, "LENGTH", 1)
    monkeypatch.setattr(weave.stock, "camera", lambda *args, **kwargs: {"width": 320})
    saved = {}
    monkeypatch.setattr(
        weave, "save", lambda path, data: saved.update({(path.parent.name, path.name): data})
    )
    planes = {
        "Light": np.full((1, 4), 0.625, np.float32),
        "Foreground": np.array([[1, 0.75, 0.5, 0]], np.float32),
        "Coverage": np.array([[0, 1, 1, 1]], np.float32),
        "Visible": np.array([[0, 0.25, 0.5, 1]], np.float32),
        "Shadow": np.array([[0, 1 / 65535, 0.125, 0]], np.float32),
    }
    rgb = np.zeros((1, 4, 3), np.uint16)
    stats = {"tracked": {"leaked": 0}, "fixed": {"leaked": 1}}
    rows = [(1, rgb, planes, rgb + 1, stats)]
    monkeypatch.setattr(weave, "rows", lambda *args: iter(rows))
    return SimpleNamespace(
        build=lambda: weave.build(None, study, "study-pin", rig, "seal", "ledger", dest),
        dest=dest,
        rows=rows,
        planes=planes,
        saved=saved,
    )


def test_assembly_quantization_and_record_tampering(assembly):
    pin = assembly.build()
    dest = assembly.dest
    assert weave.audit(dest, pin)["study"] == "study-pin"
    assert weave.read(dest / "license.json") == {"synthetic": True}
    assert set(assembly.saved) == {
        (name, "0001.png") for name in ("Live", "Fixed", *assembly.planes)
    }
    expected = {
        "Light": [40959] * 4,
        "Foreground": [65535, 49151, 32768, 0],
        "Coverage": [0, 65535, 65535, 65535],
        "Visible": [0, 16384, 32768, 65535],
        "Shadow": [0, 1, 8192, 0],
    }
    for name, codes in expected.items():
        value = assembly.saved[name, "0001.png"]
        assert value.dtype == np.uint16
        np.testing.assert_array_equal(value, [codes])
    assert not assembly.saved["Live", "0001.png"].any()
    assert (assembly.saved["Fixed", "0001.png"] == 1).all()
    with pytest.raises(ValueError, match="unexpected package"):
        weave.audit(dest, "wrong-pin")
    measurements = dest / "measurements.json"
    assert weave.read(measurements)["frames"] == [assembly.rows[0][-1]]
    measurements.write_bytes(b"{}")
    with pytest.raises(ValueError, match="different contents"):
        weave.audit(dest, pin)


@pytest.mark.parametrize("value", [np.nan, np.inf, -0.001, 1.01])
def test_invalid_plane_cannot_be_published(assembly, value):
    assembly.planes["Visible"][0, 2] = value
    with pytest.raises(ValueError, match="bad plane"):
        assembly.build()
    assert not assembly.dest.exists()


@pytest.mark.parametrize(
    "fault, reason",
    [("gap", "dropped source"), ("empty", "incomplete"), ("clock", "new timestamps")],
)
def test_incomplete_or_retimed_assembly_cannot_be_published(assembly, monkeypatch, fault, reason):
    if fault == "gap":
        assembly.rows[0] = (2, *assembly.rows[0][1:])
    elif fault == "empty":
        assembly.rows.clear()
    else:
        monkeypatch.setattr(weave.plate, "probe", lambda source: [1])
    with pytest.raises(ValueError, match=reason):
        assembly.build()
    assert not assembly.dest.exists()


def test_capture_receipt_is_bound_and_rechecked_before_publication(assembly, monkeypatch):
    calls = []

    def camera(rig, seal, *, study, expected):
        calls.append((seal, study, expected))
        return {"width": 320, "take": len(calls)}

    monkeypatch.setattr(weave.stock, "camera", camera)
    with pytest.raises(ValueError, match="capture changed"):
        assembly.build()
    assert calls == [("seal", "study-pin", "ledger")] * 2
    assert not assembly.dest.exists()


def test_rgba_survives_storage(tmp_path):
    path = tmp_path.resolve() / "element.png"
    rgba = np.array([[[1, 23, 400, 12345], [0, 3, 2, 65535]]], np.uint16)
    weave.save(path, rgba)
    np.testing.assert_array_equal(weave.load(path, (1, 2), 4), rgba)
