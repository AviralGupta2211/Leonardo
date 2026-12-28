"""Synthetic capture, survey and edit controls. No external decoder or scene runtime."""

import hashlib
import importlib
import importlib.util
import io
import itertools
import json
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock

import pytest

np = pytest.importorskip("numpy")
plate = importlib.import_module("experiments.contact_film.plate")
delay = importlib.import_module("experiments.contact_film.delay")


def _times():
    return [7 + (1001 * i + 30) // 60 for i in range(356)]


def _events():
    return {
        "press": 30,
        "cycles": [{"press": a, "release": b} for a, b in ((30, 40), (99, 123), (250, 333))],
    }


def test_frame_timing_and_missing_samples():
    """Check the two neighbouring exposures in integer units of 1/24 ms."""
    times = _times()
    timeline = plate.conform(times)
    assert len(timeline) == 142
    assert timeline[3] == {"frame": 4, "source": 7, "error_ms": -8.0}  # tie at 125 ms
    previous = -1
    for i, point in enumerate(timeline):
        k = point["source"]
        assert point["frame"] == i + 1 and previous < k < len(times)
        previous = k
        target = 24 * times[0] + 1000 * i
        error = 24 * times[k] - target
        assert point["error_ms"] == round(error / 24, 5)
        assert abs(error) <= 24 * 8.5
        if k:
            assert abs(error) < abs(24 * times[k - 1] - target)
        if k + 1 < len(times):
            assert abs(error) <= abs(24 * times[k + 1] - target)

    # Even missing exposures that the edit would skip must invalidate the clock.
    for index in (0, 1, 175, 355):
        with pytest.raises(ValueError, match="frame count"):
            plate.conform(times[:index] + times[index + 1 :])
    for bad in (None, float(times[20]), times[19], times[20] + 1):
        with pytest.raises(ValueError, match="timestamp"):
            plate.conform(times[:20] + [bad] + times[21:])


@pytest.fixture
def source(tmp_path, monkeypatch):
    path = tmp_path.resolve() / "input.bin"
    data = b"synthetic identity"
    path.write_bytes(data)
    monkeypatch.setattr(plate, "SOURCE", hashlib.sha256(data).hexdigest())
    path.chmod(0o444)
    try:
        yield path
    finally:
        path.chmod(0o600)


def test_probe_requires_read_only_pinned_input_and_exact_gate(source, monkeypatch):
    runner = Mock()
    monkeypatch.setattr(plate, "subprocess", runner)
    source.chmod(0o600)
    with pytest.raises(ValueError, match="read-only original"):
        plate.probe(source)
    source.chmod(0o444)
    pin = plate.SOURCE
    monkeypatch.setattr(plate, "SOURCE", "0" * 64)
    with pytest.raises(ValueError, match="read-only original"):
        plate.probe(source)
    runner.run.assert_not_called()
    monkeypatch.setattr(plate, "SOURCE", pin)
    stream = {
        "width": 1920,
        "height": 1080,
        "codec_name": "vp9",
        "time_base": "1/1000",
        "pix_fmt": "yuv420p",
    }
    metadata = {"streams": [stream], "frames": [{"pts": t} for t in _times()]}
    runner.run.return_value.stdout = json.dumps(metadata)
    assert plate.probe(source) == _times()
    args = runner.run.call_args.args[0]
    assert args[args.index("-select_streams") + 1] == "v:0"
    assert args[args.index("-protocol_whitelist") + 1] == "file"
    assert args[args.index("-i") + 1] == str(source)
    stream["width"] = 960
    runner.run.return_value.stdout = json.dumps(metadata)
    with pytest.raises(ValueError, match="different source"):
        plate.probe(source)


@pytest.fixture
def decoder(monkeypatch):
    monkeypatch.setattr(plate, "COUNT", 2)
    monkeypatch.setattr(plate, "SHAPE", (1, 2, 3))
    runner = Mock()
    process = Mock(stdout=io.BytesIO(bytes(range(12))))
    process.wait.return_value = 0
    process.poll.return_value = 0
    runner.Popen.return_value = nullcontext(process)
    monkeypatch.setattr(plate, "subprocess", runner)
    return process


def test_unsigned_frames_and_recheck_after_last_sample(source, decoder):
    decoder.stdout = io.BytesIO(bytes(range(244, 256)))
    rows = list(plate.frames(source))
    assert [i for i, _ in rows] == [0, 1]
    for i, frame in rows:
        assert frame.shape == (1, 2, 3) and frame.dtype == np.uint8
        assert frame.tobytes() == bytes(range(244 + 6 * i, 250 + 6 * i))
    decoder.kill.assert_not_called()
    args = plate.subprocess.Popen.call_args.args[0]
    assert {"-an", "-sn", "-dn", "-nostdin"} <= set(args)
    assert args[args.index("-fps_mode") + 1] == "passthrough"
    assert args[args.index("-frames:v") + 1] == "2"

    decoder.stdout.seek(0)
    frames = plate.frames(source)
    next(frames)
    next(frames)
    source.chmod(0o600)
    source.write_bytes(b"changed")
    source.chmod(0o444)
    with pytest.raises(ValueError, match="read-only original"):
        next(frames)


def test_stop_early_terminates_decoder_without_reading_ahead(source, decoder):
    decoder.poll.return_value = None
    frames = plate.frames(source)
    next(frames)
    frames.close()
    assert decoder.stdout.tell() == 6
    decoder.kill.assert_called_once_with()


@pytest.mark.parametrize(
    "size, status, reason",
    [(11, None, "incomplete"), (13, None, "bad decoder"), (12, 1, "bad decoder")],
)
def test_truncated_extra_or_failed_decode(source, decoder, size, status, reason):
    decoder.stdout = io.BytesIO(bytes(size))
    decoder.wait.return_value = decoder.poll.return_value = status
    with pytest.raises(ValueError, match=reason):
        list(plate.frames(source))
    assert decoder.kill.call_count == int(status is None)


@pytest.fixture
def cameras(monkeypatch):
    # Isolate just the two renderer imports. Keep the real file paths for code pins
    # and avoid caching either partially loaded module in the application package.
    lab = importlib.import_module("experiments.contact_film")
    iris = importlib.import_module("experiments.iris")

    def load(name):
        spec = importlib.util.spec_from_file_location(
            name, Path(plate.__file__).with_name(name + ".py")
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    with monkeypatch.context() as isolated:
        isolated.setattr(lab, "jewel", None, raising=False)
        isolated.setattr(iris, "scene", None, raising=False)
        bench = load("bench")
        isolated.setattr(lab, "bench", bench, raising=False)
        return bench, load("element")


def test_insert_owner_binds_project_and_code(tmp_path, cameras):
    bench, _ = cameras
    root = tmp_path.resolve()
    project = root / "Insert.blend"
    project.write_bytes(b"synthetic project")
    record = {"project": plate.digest(project), "sources": bench.inputs()}
    owner = root / "owner.json"
    plate.write(owner, record)
    pin = plate.digest(owner)
    assert bench.ready(root, pin) == record
    with pytest.raises(ValueError, match="owner identity"):
        bench.ready(root, None)
    project.write_bytes(b"replaced")
    with pytest.raises(ValueError, match="different source or scene"):
        bench.ready(root, pin)
    record["project"] = plate.digest(project)
    record["sources"][str(Path("contact_film") / "movement.py")] = "0" * 64
    owner.write_bytes(plate.canonical(record))
    with pytest.raises(ValueError, match="different source or scene"):
        bench.ready(root, plate.digest(owner))


@pytest.fixture
def fitting():
    pytest.importorskip("cv2")
    return importlib.import_module("experiments.contact_film.fitting")


@pytest.fixture
def study(tmp_path, fitting, monkeypatch):
    root = tmp_path.resolve() / "Study"
    rows = [
        {
            "i": i,
            "x": 1400 + i / 10,
            "y": 610,
            "width": 150,
            "ratio": 0.2,
            "roll_deg": 1,
            "metal_luma": 0.42,
            "valid": i != 1,
            "confidence": 0.5 if i == 3 else 1,
            "parallax": i != 1,
            "plane_x": 1400 + i / 10,
            "plane_y": 615,
        }
        for i in range(356)
    ]
    seen = [{"i": r["i"], "valid": r["i"] != 4, "x": r["x"], "y": 612, "width": 149} for r in rows]
    monkeypatch.setattr(plate, "SOURCE", "a" * 64)
    monkeypatch.setattr(
        plate,
        "rights",
        lambda _: {
            "original": plate.SOURCE,
            "author": "LGR",
            "license": plate.LICENSE,
            "title": plate.TITLE,
            "source": plate.URL,
            "modifications": "synthetic",
            "notice": "private",
        },
    )
    monkeypatch.setattr(plate, "probe", lambda _: _times())
    monkeypatch.setattr(fitting.track, "solve", lambda _: rows)
    monkeypatch.setattr(fitting.observe, "study", lambda _: {"events": _events(), "rows": seen})
    fitting.make(None, root)
    return root, plate.digest(root / "solve.json")


def test_survey_excludes_gaps_and_reference_from_holdout_and_drift(study, fitting, cameras):
    root, pin = study
    plan = fitting.verify(root, pin)
    _, element = cameras
    poses = element.instructions(root, pin)
    assert poses == plan["poses"]
    assert [p["frame"] for p in poses if p["active"]] == [
        *range(13, 17),
        *range(41, 51),
        *range(101, 135),
    ]
    held = plate.read(root / "held.json")
    assert held["coverage"] == {
        "lost": [1],
        "offscreen_or_missed": [4],
        "low_support": [3],
        "no_lip": [1],
    }
    assert held["px"]["parallax"]["n"] == 353
    assert held["px"]["parallax"]["rms"] == 2
    assert held["px"]["drift"]["n"] == 349  # four uninterrupted runs
    assert held["px"]["drift"]["worst"] == 0


def test_element_stops_before_build_for_nested_or_occupied_output(study, cameras, monkeypatch):
    root, pin = study
    _, element = cameras
    build = Mock(side_effect=AssertionError("must stop before scene construction"))
    monkeypatch.setattr(element, "build", build)
    with pytest.raises(ValueError, match="output inside study"):
        element.main([str(root), pin, str(root / "Object")])
    assert not (root / "Object").exists()
    occupied = root.parent / "Existing"
    occupied.mkdir()
    with pytest.raises(ValueError, match="fresh destination"):
        element.main([str(root), pin, str(occupied)])
    build.assert_not_called()
    assert not list(occupied.iterdir())


def test_stale_study_and_incomplete_camera_path(study, fitting, cameras):
    root, pin = study
    _, element = cameras
    path = root / "solve.json"
    plan = plate.read(path)
    (root / "held.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="analysis changed"):
        fitting.verify(root, pin)
    plan["poses"].pop(50)
    path.write_bytes(plate.canonical(plan))
    with pytest.raises(ValueError, match="study changed"):
        element.instructions(root, pin)
    with pytest.raises(ValueError, match="incomplete camera path"):
        element.instructions(root, plate.digest(path))
    plan["code"]["track"] = "0" * 64
    path.write_bytes(plate.canonical(plan))
    with pytest.raises(ValueError, match="solve version"):
        element.instructions(root, plate.digest(path))


def test_replay_recomputes_pose_and_stops_on_unsupported_sample(study, fitting):
    root, _ = study
    manifest = root / "solve.json"
    plan = plate.read(manifest)
    tracks = root / "tracks.json"
    rows = plate.read(tracks)
    point = rows["rows"][plan["poses"][12]["source"]]
    for change, reason in [({"x": 1417}, "solve drift"), ({"valid": False}, "unsupported pose")]:
        point.update(change)
        tracks.write_bytes(plate.canonical(rows))
        plan["files"]["tracks.json"] = plate.digest(tracks)
        manifest.write_bytes(plate.canonical(plan))
        with pytest.raises(ValueError, match=reason):
            fitting.verify(root, plate.digest(manifest))


def test_insert_retimes_only_first_contact_and_preserves_live_order(fitting):
    timeline = plate.conform(_times())
    events = _events()
    simple = fitting.cues(timeline, events)
    shots, marks, cut = fitting.schedule(simple)
    assert cut == 13
    assert [f for name, f in shots if name == "Live"] == list(range(1, 143))
    assert shots[12:86] == [("Insert", f) for f in range(1, 75)]
    assert marks == [(48, "press")] + [(f + 74, action) for f, action in simple[1:]]
    assert delay.adjusted(marks, cut) == [(50, "press"), *marks[1:]]
    events["press"] = 1
    events["cycles"][0] = {"press": 1, "release": 2}
    with pytest.raises(ValueError, match="dropped stroke"):
        fitting.cues(timeline, events)


def test_delayed_shutter_is_monotone_and_local():
    times = [k / 32 for k in range(32, 74 * 32 + 1)]
    remapped = [delay.source(t) for t in times]
    assert all(a < b for a, b in itertools.pairwise(remapped))
    assert delay.source(38) == 36
    for t, actual in zip(times, remapped, strict=True):
        assert t - 2 <= actual <= t
        if t <= 28 or t >= 46:
            assert actual == t
    with pytest.raises(ValueError, match="time"):
        delay.source(float("nan"))


@pytest.mark.parametrize("name", ["license.json", "held.json"])
def test_survey_requires_all_evidence_even_under_a_new_pin(study, fitting, name):
    root, _ = study
    manifest = root / "solve.json"
    plan = plate.read(manifest)
    del plan["files"][name]
    (root / name).unlink()
    manifest.write_bytes(plate.canonical(plan))
    with pytest.raises(ValueError, match="incomplete analysis"):
        fitting.verify(root, plate.digest(manifest))


def test_numbers_alone_cannot_drive_a_camera(study, cameras):
    root, _ = study
    _, element = cameras
    manifest = root / "solve.json"
    plan = plate.read(manifest)
    plan["poses"] = [{"frame": i} for i in range(1, 143)]
    manifest.write_bytes(plate.canonical(plan))
    with pytest.raises(ValueError, match="camera time"):
        element.instructions(root, plate.digest(manifest))


@pytest.mark.parametrize("live", [False, True])
@pytest.mark.parametrize("fault", ["hardware", "truncated", "orphan", "header", "receipt", "extra"])
def test_resume_checks_later_exposures_before_rendering_a_gap(
    tmp_path, monkeypatch, cameras, live, fault
):
    import struct
    import sys
    from types import SimpleNamespace

    from experiments.contact_film import stock

    bench, element = cameras
    study, seal, device = "a" * 64, "b" * 64, "synthetic device"

    root = tmp_path.resolve()
    folder = root / ("Elements" if live else "Pictures")
    folder.mkdir()
    for name in ["Live.blend", "object.json"] if live else ["Insert.blend", "owner.json"]:
        (root / name).touch()
    width = 384 if live else 1920
    config = {"width": width}
    last = 142 if live else 74
    frame = folder / f"{last:04}.png"
    header = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    frame.write_bytes(header + struct.pack(">IIBB", width, width * 9 // 16, 16, 6 if live else 2))
    stamp = frame.with_suffix(".json")
    note = {
        "hardware": device,
        "input": seal,
        "seconds": 1.25,
        "frame": last,
        "image": plate.digest(frame),
    }
    if fault == "hardware":
        note["hardware"] = "another device"
    elif fault == "truncated":
        frame.write_bytes(b"short")
    elif fault == "orphan":
        frame.unlink()
    elif fault == "header":
        frame.write_bytes(b"not RGB16")
        note["image"] = plate.digest(frame)
    elif fault == "receipt":
        note["seconds"] = True
    else:
        (folder / "unexpected").touch()
    stamp.write_bytes(plate.canonical(note))
    before = stock.tree(root)
    module = element if live else bench
    scene = SimpleNamespace(frame_set=lambda i: pytest.fail("render began before validation"))
    monkeypatch.setitem(sys.modules, "bpy", SimpleNamespace())
    monkeypatch.setattr(module, "reopen", lambda *a: (scene, config))
    monkeypatch.setattr(module, "camera", SimpleNamespace(device=lambda *a: device))
    with pytest.raises(ValueError):
        if live:
            element.film(root, seal, study, [], "cpu", [1])
        else:
            bench.make(root, seal, "cpu", [1])
    assert stock.tree(root) == before
