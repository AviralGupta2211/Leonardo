"""Offline controls. None of these bytes ever reach a USD loader."""

import csv
import io
from types import SimpleNamespace

import pytest

from experiments.studio_exchange import bundle, media, stage

HEADER = b"""#usda 1.0
(
    metersPerUnit = 1
    startTimeCode = 1
    endTimeCode = 24
    timeCodesPerSecond = 24
    upAxis = "Z"
)
"""


@pytest.mark.parametrize("film,changed", [("Forge", [37, 38, 39]), ("Iris", [61, 62, 63, 64])])
def test_editor_clock_and_title(film, changed):
    plan = media.plan(film)
    docs = bundle.documents(plan)
    assert b"/*__LAYOUT__*/" not in docs["Edit.jsx"]
    rows = list(csv.DictReader(io.StringIO(docs["ShotMap.csv"].decode())))
    assert len(rows) == 2 * plan["frames"]
    n = plan["frames"]
    assert [
        i for i, (a, b) in enumerate(zip(rows[:n], rows[n:]), 1) if a["image"] != b["image"]
    ] == changed
    for i, row in enumerate(rows):
        frame = i % n + 1
        assert int(row["frame"]) == frame
        assert int(row["start_24ths"]) == frame - 1
        assert int(row["start_48000ths"]) == (frame - 1) * 2000
        assert row["title"] == (f"Titles/{frame:04}.png" if frame >= 277 else "")
        assert row["image"] == f"Shots/{row['lens'][-2:]}/{frame:04}.png"


def test_fresh_export_requires_exclusive_directory_and_unchanged_bytes(tmp_path):
    file = tmp_path / "Stage.usda"
    file.write_bytes(HEADER)
    trusted = stage.digest(file)
    stage.guard(file, trusted, 24)
    with pytest.raises(ValueError, match="export changed"):
        stage.guard(file, "0" * 64, 24)
    (tmp_path / "extra").mkdir()
    with pytest.raises(ValueError, match="assets"):
        stage.guard(file, trusted, 24)


@pytest.mark.parametrize(
    "change",
    [
        b"@extra@",
        b"payload",
        b"subLayers",
        b"<item>",
        b"references",
        b"Material",
        b"clips",
        b"Shader",
        b"script",
        b"asset",
        b"python",
        b"\\",
        b"\xff",
    ],
)
def test_subset_rejects_unexpected_content(change):
    with pytest.raises(ValueError):
        stage.subset(HEADER + change, 24)


@pytest.mark.parametrize(
    "field", [b"metersPerUnit", b"upAxis", b"timeCodesPerSecond", b"endTimeCode", b"startTimeCode"]
)
def test_wrong_convention(field):
    with pytest.raises(ValueError, match="USD"):
        stage.subset(HEADER.replace(field, b"missing"), 24)


def test_duplicate_or_missing_prim_is_not_interchange():
    one = SimpleNamespace(name="Part001", type="MESH")
    scene = SimpleNamespace(objects=[one])
    assert stage.objects(scene, ["Part001"], "MESH") == [one]
    with pytest.raises(ValueError, match="dropped"):
        stage.objects(scene, ["Part001", "Part002"], "MESH")
    scene.objects.append(SimpleNamespace(name="Part001.001", type="MESH"))
    with pytest.raises(ValueError, match="unexpected"):
        stage.objects(scene, ["Part001"], "MESH")


@pytest.mark.parametrize("alter", ["timing", "pose", "lens", "shift", "topology", "vertex", "none"])
def test_two_camera_comparison_detects_drift(alter):
    np = pytest.importorskip("numpy")
    mesh = np.array([(x, y, 0.0) for x in [-0.25, 0, 0.25] for y in [-0.25, 0, 0.25]])
    tracks = (
        np.tile(np.eye(4), (4, 3, 1, 1)),
        np.tile(np.eye(4), (4, 2, 1, 1)),
        np.zeros((4, 2, 5)),
    )
    tracks[1][:, 1, 0, 3] = 0.1
    original = stage.in_view(tracks, [1, 3])
    fresh = stage.in_view(tuple(x.copy() for x in tracks), [1, 4 if alter == "timing" else 3])
    if alter == "pose":
        fresh[0][3, 0, 1, 3] = 0.00004
    if alter == "lens":
        fresh[2][0, 1, 0] += 0.05
    if alter == "shift":
        fresh[2][2, 1, 4] = 0.001
    copy = mesh.copy()
    if alter == "vertex":
        copy[0, 2] += 0.0001
    samples = ([], [])

    def check():
        return stage.compare(
            original,
            fresh,
            [(mesh, "A")],
            [(copy, "B" if alter == "topology" else "A")],
            "Original",
            [1, 3],
            samples,
        )

    if alter in ("topology", "vertex"):
        with pytest.raises(ValueError, match="mesh"):
            check()
        return
    result, _ = check()
    assert result["passed"] == (alter == "none")
    if alter == "timing":
        assert result["worst"][0] == 3 and result["screen_px"] == pytest.approx(96)
    assert len(samples[0]) == len(samples[1]) == 32
    assert [r[2] for r in samples[0][::8]] == ["Lens01", "Lens01", "Lens02", "Lens02"]
