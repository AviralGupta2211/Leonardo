"""Requirements, ordered renderer handoff and timing boundaries."""

from io import BytesIO

import pytest

from experiments import dispatch_control, dispatch_record, dispatch_run, forge_audit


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
    delivery = {"build_s": 3, "render_archive_s": 11}
    build = {"timing": {"wall_s": 2.9}}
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
