"""Synthetic surface tests. No Blender, authoring code or production inputs."""

import importlib
import sys
from unittest.mock import Mock

import pytest

np = pytest.importorskip("numpy")
c = importlib.import_module("experiments.liftoff.clearance")


def _surface(name, triangles, orders=None):
    points = np.asarray(triangles, dtype=float).reshape(-1, 3)
    faces = np.arange(len(points)).reshape(-1, 3)
    return c.Surface(name, points, faces, {} if orders is None else orders)


FLAT = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
PIERCE = np.array([[0.2, 0.2, -1.0], [0.2, 0.2, 1.0], [0.4, 0.2, 1.0]])


@pytest.mark.parametrize(
    "first,second,expected",
    [
        (FLAT, PIERCE, 0),  # all vertices miss, an edge pierces a face
        (FLAT, FLAT * 0.1 + [0.2, 0.3, 0], 0),  # contained, coplanar
        (FLAT, [[-1, 0.2, 0], [2, 0.2, 0], [2, 0.3, 0]], 0),  # edges only
        (FLAT, FLAT + [1, 0, 0], 0),  # shared point
        (FLAT, FLAT * 0.1 + [0.2, 0.3, 0.04], 0.04),
        (FLAT, FLAT + [0.53, 0.53, 0], 0.03 * 2**0.5),
        (
            [[-1, 0, 0], [1, 0, 0], [0, 0, -1]],
            [[0, -1, 0.02], [0, 1, 0.02], [0, 0, 1]],
            0.02,
        ),  # skew edge interiors
    ],
)
def test_triangle_gap_in_either_order_and_winding(first, second, expected):
    a, b = np.array([first, second], float), np.array([second, first], float)
    for order in (b, b[:, ::-1]):
        assert c._gaps(a, order, c.NEAR) == pytest.approx([expected] * 2, abs=1e-12)


def test_degenerate_candidate_is_not_a_clear_sample():
    with pytest.raises(ValueError, match="Degenerate"):
        c._gaps(FLAT[None], np.zeros((1, 3, 3)), c.NEAR)


def test_intersections_agree_with_separating_axes_for_oblique_triangles():
    # The two normals and nine edge cross products suffice in general position.
    # Coplanar triangles and exact ties are handled in the analytic cases above.
    n = 1000
    a, b = np.random.default_rng(1228258).normal(size=(2, n, 3, 3))
    u, v = np.roll(a, -1, axis=1) - a, np.roll(b, -1, axis=1) - b
    axes = np.concatenate(
        [
            np.cross(u[:, :1], u[:, 1:2]),
            np.cross(v[:, :1], v[:, 1:2]),
            np.cross(u[:, :, None], v[:, None]).reshape(n, 9, 3),
        ],
        axis=1,
    ).transpose(0, 2, 1)
    x, y = a @ axes, b @ axes
    apart = (x.min(axis=1) > y.max(axis=1)) | (y.min(axis=1) > x.max(axis=1))
    assert np.array_equal(c._gaps(a, b, c.NEAR) == 0, ~apart.any(axis=1))


def test_refit_matches_all_boxes_even_after_unrelated_deformation():
    rng = np.random.default_rng(258)
    for n, m in ((1, 1), (1, 51), (97, 33), (32, 256)):
        orders = {}
        for _ in range(3):
            a, b = [rng.normal(size=(k, 1, 3)) + rng.normal(size=(k, 3, 3)) * 0.16 for k in (n, m)]
            x, y = _surface("x", a, orders), _surface("y", b, orders)
            low = a.min(axis=1)[:, None] - b.max(axis=1)
            high = b.min(axis=1) - a.max(axis=1)[:, None]
            expected = np.nonzero((np.maximum(low, high) <= c.NEAR).all(axis=2))
            found = c._candidates(x, y)
            pairs = [] if found is None else list(zip(*found, strict=True))
            assert sorted(pairs) == list(zip(*expected, strict=True))
            margins = rng.choice([c.TOUCH, c.NEAR], size=n)
            expected = np.nonzero((np.maximum(low, high) <= margins[:, None, None]).all(axis=2))
            found = c._candidates(x, y, margins)
            pairs = [] if found is None else list(zip(*found, strict=True))
            assert sorted(pairs) == list(zip(*expected, strict=True))


def test_only_entire_persistent_root_faces_against_thorax_may_touch():
    wing = _surface("wing", FLAT)
    root = _surface(c.THORAX, PIERCE)
    for target, radius, initial, outcome in (
        (root, [0, 1, 1], [True] * 3, "roots"),
        (root, [0, 1, c.SOCKET], [True] * 3, "hits"),
        (root, [0, 1, 1], [True, False, True], "hits"),
        (_surface("leg", PIERCE), [0, 1, 1], [True] * 3, "hits"),
        (_surface("another wing", PIERCE), [0, 1, 1], [True] * 3, "hits"),
    ):
        _, events = c._compare(wing, target, (np.array(radius), np.array(initial)))
        assert list(events) == [outcome]
        assert events[outcome]["triangles"] == [0, 0]


def _scene():
    surfaces = {name: _surface(name, FLAT + 100) for name in c.NAMES}
    for name in c.TARGETS["legs"]:
        surfaces[name] = _surface(name, FLAT - 100)
    for name, hinge in c.WINGS.items():
        surfaces[name] = _surface(name, FLAT + hinge)
    surfaces[c.THORAX] = _surface(c.THORAX, [PIERCE + hinge for hinge in c.WINGS.values()])
    return surfaces


def test_fractional_failure_preserved_separately_from_close_pass():
    surfaces, anchors = _scene(), {}
    wing = next(iter(c.WINGS))
    target = c.TARGETS["water"][-1]
    # A drop passes through the sheet between two clear frame centres.
    rows = []
    for frame in c.FRAMES:
        drop = FLAT + c.WINGS[wing] + [0, 0, (frame - 181.375) * 0.5]
        surfaces[target] = _surface(target, drop)
        rows.append(c._measure(frame, surfaces, anchors))
    summary = c.judge(rows)
    assert summary["samples"] == 209
    assert summary["object_pairs"] == 209 * (6 + 4 * (2 + 8 + 18 + 1 + 14) + 18 * 8)
    assert summary["failed_frames"] == [181.375]
    assert summary["near_frames"] == [181.25, 181.5]
    assert summary["box_lower_mm"]["water"] == {"frame": 181.375, "value": 0}
    assert summary["box_lower_mm"]["perch"]["value"] > 90
    assert summary["closest_warning"]["gap_mm"] == pytest.approx(0.0625)
    assert summary["triangle_pairs"] == {"hits": 1, "near": 2, "roots": 4 * 209}
    assert rows[c.FRAMES.index(181.375)]["hits"][0]["target"] == target
    with pytest.raises(ValueError, match="Incomplete"):
        c.judge(rows[::8])
    rows[1]["tested"]["legs"] -= 1
    with pytest.raises(ValueError, match="Incomplete"):
        c.judge(rows)


def test_missing_attachment_is_recorded():
    surfaces = _scene()
    surfaces[c.THORAX] = _surface(c.THORAX, FLAT + 100)
    row = c._measure(c.FRAMES[0], surfaces, {})
    assert row["missing_roots"] == sorted(c.WINGS)
    assert not row["hits"]
    rows = [dict(row, frame=frame) for frame in c.FRAMES]
    assert c.judge(rows)["failed_samples"] == len(rows)


def test_one_pair_can_have_hits_and_warnings_across_batches():
    # Force an identity order so the closest narrow gap occurs in the last batch.
    heights = np.array([c.TOUCH, *([0.08] * 8191), 0.03, 0.2])
    triangles = FLAT + heights[:, None, None] * np.array([0, 0, 1])
    other = _surface("other", triangles, {"other": np.arange(len(heights))})
    count, events = c._compare(_surface("wing", FLAT), other, None)
    assert count == 8193
    assert events["hits"]["pairs"] == 1
    assert events["near"]["pairs"] == 8192
    assert events["near"]["triangles"] == [0, 8192]
    assert events["near"]["gap_mm"] == pytest.approx(0.03)


def test_pinned_read_disables_scripts_and_rejects_changed_input(monkeypatch):
    source, output = Mock(suffix=".blend"), Mock(suffix=".json")
    source.resolve.return_value = source
    output.resolve.return_value = output
    output.exists.return_value = output.is_symlink.return_value = False
    paths = {"source": source, "out": output, c.__file__: Mock()}
    monkeypatch.setattr(c, "Path", paths.__getitem__)
    bpy = Mock()
    bpy.context.preferences.filepaths.use_scripts_auto_execute = False
    bpy.data.filepath = "source"
    bpy.data.libraries = bpy.data.texts = []
    scene = bpy.context.scene
    scene.unit_settings.scale_length = 1
    scene.render.fps, scene.render.fps_base = 24, 1
    scene.render.frame_map_old = scene.render.frame_map_new = 100
    opener = bpy.ops.wm.open_mainfile
    opener.return_value = {"FINISHED"}
    monkeypatch.setitem(sys.modules, "bpy", bpy)
    monkeypatch.setattr(c, "_digest", Mock(side_effect=["wrong", "pin", "code", "changed"]))
    monkeypatch.setattr(c, "_rows", lambda _: [])
    monkeypatch.setattr(c, "judge", lambda _: {})
    with pytest.raises(ValueError, match="digest mismatch"):
        c.main(["source", "pin", "out"])
    opener.assert_not_called()
    with pytest.raises(ValueError, match="Inputs changed"):
        c.main(["source", "pin", "out"])
    opener.assert_called_once_with(filepath=str(source), load_ui=False, use_scripts=False)
    output.open.assert_not_called()


def test_wet_pad_crosses_a_static_lens_between_clear_frames():
    # The whole movement stays above the leaf. Only the pad meets water.
    surfaces, anchors, rows = _scene(), {}, []
    leg, dew = "Mid.L • Tarsus", "Perch | Scattered dew"
    blade = c.TARGETS["perch"][0]
    surfaces[blade] = _surface(blade, FLAT * 100)
    surfaces[dew] = _surface(dew, PIERCE * 0.08 + [5, 5, 0.397])
    for frame in c.FRAMES:
        pad = FLAT * 0.08 + [5, 5 + 2 * (frame - 182.375), 0.397]
        surfaces[leg] = _surface(leg, pad)
        rows.append(c._measure(frame, surfaces, anchors))
    result = c.judge(rows)
    assert result["failed_frames"] == [182.375]
    assert result["box_lower_mm"]["leg_water"] == {"frame": 182.375, "value": 0}
    assert result["pairs_per_sample"]["leg_water"] == 144
    (hit,) = rows[c.FRAMES.index(182.375)]["hits"]
    assert (hit["leg"], hit["target"], hit["pairs"]) == (leg, dew, 1)
    rows[0]["tested"]["leg_water"] -= 1
    with pytest.raises(ValueError, match="Incomplete"):
        c.judge(rows)
