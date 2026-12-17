"""Host checks for the generated locked camera study."""

import pytest

from experiments.dune import audit_trace, run
from leonardo.studio.dune_film import schedule
from leonardo.studio.runtime import Settings, read, write


@pytest.mark.parametrize("frames", [[], [1, 2], [45, 47], [55, 54], [96, 97], [1], [54, 54]])
def test_invalid_support(frames):
    with pytest.raises(ValueError):
        schedule(frames, True)


def test_clear_set(tmp_path):
    visible = list(range(46, 92))
    assert schedule(visible, False) == list(range(1, 97))
    sparse = schedule(visible, True)
    assert sparse == [1, *visible]
    write(tmp_path / "render.json", {"traced": sparse})
    write(tmp_path / "check.json", {"status": "pass", "visible": visible})
    frames = tmp_path / "frames"
    frames.mkdir()
    for frame in range(1, 97):
        (frames / f"frame_{frame:04}.png").write_bytes(bytes([frame if frame in visible else 1]))
    audit_trace(tmp_path, True)
    with pytest.raises(ValueError, match="schedule"):
        audit_trace(tmp_path, False)
    (frames / "frame_0094.png").write_bytes(b"unexpected")
    with pytest.raises(ValueError, match="Untraced"):
        audit_trace(tmp_path, True)


def test_no_overwrite_or_hidden_failure(tmp_path, monkeypatch):
    monkeypatch.setattr("experiments.dune.locate_blender", lambda _: "no-blender")

    def fail(*args):
        raise RuntimeError("render failed")

    monkeypatch.setattr("experiments.dune.launch", fail)
    out = tmp_path / "attempt"
    with pytest.raises(RuntimeError):
        run(out, Settings())
    record = read(out / "summary.json")
    assert record["status"] == "error"
    assert record["failed_stage"] == "render"
    assert record["total_s"] >= 0
    with pytest.raises(FileExistsError):
        run(out, Settings())
    assert read(out / "summary.json") == record
