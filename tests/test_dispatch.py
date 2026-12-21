"""Requirements, ordered renderer handoff and timing boundaries."""

import hashlib
from io import BytesIO

import pytest
from PIL import Image

from experiments import dispatch_control, dispatch_record, dispatch_run, forge_audit, quota_record


@pytest.mark.parametrize("shot,direction", [("edit", "opposite"), ("original", "same")])
def test_fresh_plan(shot, direction):
    request, payload = dispatch_run.plan(shot)
    assert request["direction"] == direction
    assert forge_audit.read_plan(payload)["goal"]["direction"] == direction
    assert dispatch_run.plan(shot)[1] == payload


def test_no_sealed_inputs():
    with pytest.raises(ValueError, match="development"):
        dispatch_run.plan("other")


def events(numbers):
    data = b"".join(b"some progress\nLEONARDO-FRAME %d\n" % n for n in numbers)
    log = BytesIO()
    output = list(dispatch_control.events(BytesIO(data), log, [1, 2]))
    assert log.getvalue() == data
    return output


def test_interleaved_progress():
    assert events([1, 2]) == [1, 2]


@pytest.mark.parametrize("bad", [[1], [2, 1], [], [1, 2, 3], [1, 1]])
def test_wrong_order_or_missing_frame(bad):
    with pytest.raises(ValueError):
        events(bad)


@pytest.mark.parametrize("bad", ["delivery", "render", "verify", "build"])
def test_continuous_time(bad):
    clock = {"wall_s": 15, "cpu_s": 20, "peak_rss_bytes": 100}
    delivery = {"build_s": 3, "render_archive_s": 11, "route": "cycles8"}
    build = {"timing": components()}
    movie = {
        "prep_s": 0.1,
        "wall_s": 10.9,
        "sink": {"wall_s": 10.7, "verify_s": 0.5, "encode_s": 10.1},
    }
    dispatch_record.check_time(clock, delivery, build, movie)
    if bad == "delivery":
        clock["wall_s"] = 13
    elif bad == "verify":
        movie["sink"]["verify_s"] = 0.7
    elif bad == "build":
        build["timing"]["wall_s"] = 3.01
    else:
        movie["wall_s"] = 11.2
    with pytest.raises(ValueError):
        dispatch_record.check_time(clock, delivery, build, movie)


def components():
    return {
        "wall_s": 2.9,
        "stage_s": 1,
        "audit_s": 1,
        "inspect_s": 0.1,
        "certify_s": 0.1,
        "extract_s": 0,
    }


@pytest.mark.parametrize(
    "field,value",
    [
        ("stage_s", 0),
        ("audit_s", 500),
        ("extract_s", -1),
        ("extract_s", 0.01),
        ("certify_s", float("nan")),
        ("inspect_s", float("inf")),
        ("extract_s", False),
    ],
)
def test_invalid_cycles_components(field, value):
    with pytest.raises(ValueError):
        dispatch_record.check_components({**components(), field: value}, True)


def test_control_pinned_at_decode(tmp_path, monkeypatch):
    monkeypatch.setattr(dispatch_record, "SIZE", (2, 2))
    frame = tmp_path / "frame_0001.png"
    Image.new("RGB", (2, 2), "red").save(frame)
    reference = tmp_path, {"1": hashlib.sha256(frame.read_bytes()).hexdigest()}
    assert dispatch_record.reference_frame(reference, 1).getpixel((0, 0)) == (255, 0, 0)
    Image.new("RGB", (2, 2), "blue").save(frame)
    with pytest.raises(ValueError, match="Changed probe"):
        dispatch_record.reference_frame(reference, 1)


def test_matching_hash_cannot_hide_extra_png_payload(tmp_path):
    frame = tmp_path / "probe.png"
    Image.new("RGB", (2, 2)).save(frame)
    data = frame.read_bytes() + b"garbage"
    frame.write_bytes(data)
    with pytest.raises(ValueError, match="end chunk"):
        quota_record.pinned(frame, hashlib.sha256(data).hexdigest(), (2, 2))


def test_witness_replacement_after_verification(tmp_path, monkeypatch):
    frame = tmp_path / "seed101original" / "frame_0001.png"
    frame.parent.mkdir()
    Image.new("RGB", (2, 2), "red").save(frame)
    verified = {"frame": 1, "sha256": hashlib.sha256(frame.read_bytes()).hexdigest()}

    def verify(_):
        Image.new("RGB", (2, 2), "blue").save(frame)
        return {"seed101original": {"writes": [verified]}}

    monkeypatch.setattr(quota_record.witness_runs, "verify", verify)
    monkeypatch.setattr(quota_record.witness_runs, "SHOTS", ("original",))
    with pytest.raises(ValueError, match="Changed probe"):
        quota_record.references(tmp_path)
