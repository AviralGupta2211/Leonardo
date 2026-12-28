"""Check the master renderer against the independent original and enforce change boundaries."""

import json
import shutil
import subprocess
from importlib import import_module

import pytest

np = pytest.importorskip("numpy")
artwork = import_module("experiments.iris.titles")
iris = import_module("experiments.vector_titles.iris")
raster = import_module("experiments.vector_titles.raster")
revision = import_module("experiments.vector_titles.revision")


@pytest.mark.parametrize("frame", [277, 279, 287, 293, 298, 301, 310, 311, 360])
def test_full_rgba_including_both_small_stops(frame):
    data = iris.layout()
    sample = raster.art(data, {"x": 1428, "y": 530}, frame)
    assert sample.size == (1920, 1080) and sample.mode == "RGBA"
    assert np.array_equal(np.asarray(artwork.title(frame)), np.asarray(sample))
    if frame == 360:
        straight_edges = raster.art(data, {"x": 1428, "y": 530}, frame, circles=False)
        assert not np.array_equal(np.asarray(straight_edges), np.asarray(sample))


@pytest.mark.parametrize("f", [276, 361, "311", True, 311.0])
def test_render_bounds(f):
    with pytest.raises(ValueError):
        raster.art({}, {}, f)


def test_decode_table_rejects_a_missing_or_duplicated_picture():
    decodes = import_module("experiments.vector_titles.decodes")
    header = "#tb 0: 1/24\n#hash: SHA256\n"
    rows = [f"0,{i},{i},1,32,{i:064x}\n" for i in range(360)]

    def parse(data):
        return decodes.table((header + "".join(data)).encode(), 32)

    assert parse(rows)[-1] == f"{359:064x}"
    for bad in (
        rows[:-1],
        rows[1:],
        rows[:20] + rows[19:],
        rows[::-1],
        [rows[0].replace(",32,", ",64,"), *rows[1:]],
    ):
        with pytest.raises(ValueError):
            parse(bad)


def test_masked_pixels_are_never_counted_as_matches():
    x = np.zeros((2, 4, 4), dtype=np.uint8)
    y = np.ma.masked_array(x, mask=True)
    for pair in [(x, y), (y, x)]:
        with pytest.raises(ValueError):
            raster.score.Series().add(277, *pair)


def test_add_remove_union_without_permission_to_touch_background():
    x = np.zeros((6, 8, 3), dtype=np.uint16)
    y = x.copy()
    a = np.zeros((6, 8, 4), dtype=np.uint8)
    b = a.copy()
    a[1, 1, 3] = 255
    b[2, 5, 3] = 1
    y[1, 1, 0] = 1
    y[2, 5, 1] = 65535
    assert revision.visible(x, y, a, b) == 2
    a[3, 2, 0] = 255
    y[3, 2, 2] = 1
    with pytest.raises(ValueError, match="outside"):
        revision.visible(x, y, a, b)


@pytest.mark.parametrize("offset", [0, 276, 360])
def test_exact_return_set(tmp_path, offset):
    root = tmp_path.resolve()
    for f in raster.FRAMES:
        (root / f"{f:04}.png").write_bytes(
            raster.export.HEADER[:24] + b"\x08\x06" + b"fictional" * 3
        )
    if offset == 360:
        (root / "0360.png").write_bytes(b"tempting")
    else:
        (root / f"{offset:04}.png").touch()
    with pytest.raises(ValueError):
        raster.pin(root)


def test_reject_changes_before_opening_blender(tmp_path):
    root = tmp_path.resolve()
    (root / "revision.json").write_text('{"media":null}')
    with pytest.raises(ValueError, match="wrong revision"):
        revision._released(root, "1" * 64)
    (root / "report.json").write_text("{}")
    with pytest.raises(ValueError, match="wrong control"):
        revision.read_base(root, "0" * 64)


def test_unexpected_recorded_opacity_aborts_before_writing(tmp_path, monkeypatch):
    target = tmp_path.resolve() / "Overlay"
    plan = iris.layout()
    observed = iris.layout()
    observed["layers"][8]["keys"][33]["opacity"] = 0.7
    data = json.dumps({"target": plan, "undo": plan, "observed": observed}).encode()
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, data, b"")
    )
    with pytest.raises(ValueError, match="opacity mismatch"):
        raster.render(target, {})
    assert not target.exists()


@pytest.mark.skipif(not shutil.which("node"), reason="needs a local Node runtime")
def test_retained_caption_and_late_reveal():
    data, _ = raster.export.checked(iris.layout(), {"delay": 16, "duration": 52, "weight": 119})

    def draw(frame):
        return raster.art(data["target"], data["note"], frame).getbbox()

    assert draw(293) is None
    assert draw(298) is not None
    assert draw(345) == draw(360)
