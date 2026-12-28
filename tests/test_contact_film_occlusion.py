"""Synthetic native pixel and motion controls for the independent audit."""

import importlib
import json

import pytest

np = pytest.importorskip("numpy")
occlusion = importlib.import_module("experiments.contact_film.occlusion")


def disk(frame, x, y, label, radius=0):
    return {"frame": frame, "x": x, "y": y, "radius": radius, "label": label}


def test_exact_rgb_union_control_and_mixed_edges():
    plate = np.full((7, 12, 3), (0, 77, 255), dtype=np.uint8)
    comp = plate.astype(np.uint16) * 257
    holdout = [
        disk(0, 3, 2, "foreground", 1),
        disk(0, 4, 2, "foreground", 1),
        disk(0, 6, 2, "uncertain"),
        disk(0, 11, 6, "unchanged"),
        disk(1, 3, 2, "exposed"),
    ]
    identity = occlusion.audit_frame(0, plate, comp, holdout)
    assert identity["labels"]["foreground"] == {"pixels": 8, "changed_pixels": 0, "max_delta16": 0}
    assert "overlap" not in identity

    comp[2, 3, 1] -= 1  # One 16-bit code, shared by both disks.
    comp[2, 5] = (65535, 0, 0)  # All channels changed, only one leaking pixel.
    comp[1, 2] = 0  # Outside both disks, inside the bounding box.
    comp[2, 6] = 0
    comp[6, 11, 2] -= 2
    support = np.zeros(plate.shape[:2], dtype=bool)
    support[2, 3] = True
    report = occlusion.audit_frame(0, plate, comp, holdout, support=support)
    assert report["labels"]["foreground"]["max_delta16"] == 65535
    assert report["labels"]["uncertain"]["changed_pixels"] == 1
    assert report["overlap"]["foreground"]["max_delta16"] == 1
    summary = occlusion.summarize([report], expected_frames=[0])
    assert summary["leak_pixels"] == 2
    assert summary["leak_overlap_pixels"] == summary["foreground_overlap_pixels"] == 1
    assert summary["control_changed_pixels"] == 1
    assert summary["control_changed_frames"] == summary["leak_frames"] == [0]
    json.dumps([report, summary], allow_nan=False)


def test_layer_errors_are_independent_of_rgb_and_mixed_edges_have_no_target():
    plate = np.zeros((1, 4, 3), dtype=np.uint16)
    holdout = [
        disk(2, 0, 0, "foreground"),
        disk(2, 1, 0, "uncertain"),
        disk(2, 2, 0, "exposed"),
        disk(2, 3, 0, "exposed"),
    ]
    report = occlusion.audit_frame(
        2,
        plate,
        plate,
        holdout,
        support=np.array([[1, 1, 0.5, 0.25]], dtype=np.float32),
        visibility=np.array([[255, 110, 0, 255]], dtype=np.uint8),
        alpha=np.array([[0.25, 0.7, 0, 0.25]]),
        shadow=np.array([[1, 65535, 0, 0]], dtype=np.uint16),
    )
    protected = report["labels"]["foreground"]
    assert protected["changed_pixels"] == 0
    assert protected["alpha_mae"] == 0.25
    assert protected["visibility_mae"] == protected["visibility_miss_pixels"] == 1
    assert protected["shadow_nonzero_pixels"] == 1
    assert protected["shadow_mae"] == protected["shadow_mean"] == pytest.approx(1 / 65535)
    edge = report["overlap"]["uncertain"]
    assert edge["alpha_mean"] == pytest.approx(0.7)
    assert "alpha_mae" not in edge and "visibility_mae" not in edge
    exposed = report["labels"]["exposed"]
    assert exposed["alpha_mae"] == 0.25
    assert exposed["visibility_mae"] == 0.5
    assert exposed["visibility_miss_pixels"] == exposed["suppressed_pixels"] == 1
    assert not occlusion.summarize([report], expected_frames=[2])["fully_suppressed_frames"]


@pytest.mark.parametrize("fault", ["none", "paint_through", "stuck_hidden", "lost_projection"])
def test_moving_insert_crossing_and_reacquisition(fault):
    plate = np.zeros((8, 13, 3), dtype=np.uint8)
    reports = []
    for i, (x, y) in enumerate(((3, 5), (5, 5), (7, 4), (9, 2))):
        covered = i in (1, 2)
        samples = [disk(i, x, y, "foreground" if covered else "exposed", 1)]
        support = np.zeros(plate.shape[:2], dtype=bool)
        support[y - 1 : y + 2, x - 1 : x + 2] = True
        if i == 3 and fault == "lost_projection":
            support.fill(False)
        visible = np.full_like(support, not covered or fault == "paint_through")
        if i == 3 and fault == "stuck_hidden":
            visible.fill(False)
        alpha = support & visible
        comp = plate.copy()
        comp[alpha] = 42
        reports.append(
            occlusion.audit_frame(
                i, plate, comp, samples, support=support, visibility=visible, alpha=alpha
            )
        )
    result = occlusion.summarize(reversed(reports), expected_frames=range(4))
    assert result["frames"] == list(range(4))
    assert result["foreground_overlap_pixels"] == 10
    assert result["leak_pixels"] == (10 if fault == "paint_through" else 0)
    assert result["leak_frames"] == ([1, 2] if fault == "paint_through" else [])
    assert result["exposed_overlap_pixels"] == (5 if fault == "lost_projection" else 10)
    assert result["no_exposed_overlap_frames"] == ([3] if fault == "lost_projection" else [])
    assert result["suppressed_pixels"] == (5 if fault == "stuck_hidden" else 0)
    assert result["fully_suppressed_frames"] == ([3] if fault == "stuck_hidden" else [])
    assert result["no_exposed_change_frames"] == ([3] if fault == "stuck_hidden" else [])


def test_claimed_reveal_without_rgb_change_and_uncovered_foreground():
    plate = np.full((1, 2, 3), 231, dtype=np.uint8)
    comp = (plate.astype(np.uint16) * 257).astype(">u2")
    samples = [disk(0, 0, 0, "foreground"), disk(0, 1, 0, "exposed")]
    layer = np.array([[0, 65535]], dtype=">u2")
    audit = occlusion.audit_frame(0, comp, plate, samples, support=layer, alpha=layer)
    summary = occlusion.summarize([audit], expected_frames=[0])
    assert summary["no_foreground_overlap_frames"] == [0]
    assert summary["no_exposed_change_frames"] == [0]
    assert summary["changed_exposed_overlap_pixels"] == 0
    assert summary["exposed_overlap_pixels"] == 1
    assert summary["fully_suppressed_frames"] == []
    assert audit["overlap"]["exposed"]["alpha_mean"] == 1.0


def test_gaps_and_absent_layers_are_explicit():
    rgb = np.zeros((2, 3, 3), dtype=np.uint8)
    samples = [disk(i, 0, 1, "exposed") for i in range(3)]
    a = occlusion.audit_frame(0, rgb, rgb, samples)
    b = occlusion.audit_frame(2, rgb, rgb, samples, support=np.ones((2, 3)))
    summary = occlusion.summarize([a, b], expected_frames=range(3))
    assert summary["missing_frames"] == [1]
    assert summary["missing_support_frames"] == [0]
    assert summary["missing_exposed_alpha_frames"] == [2]
    assert "alpha_mae" not in b["overlap"]["exposed"]
    for rows, expected in (([a, a], [0]), ([a], [2]), ([], [])):
        with pytest.raises(ValueError):
            occlusion.summarize(rows, expected_frames=expected)


@pytest.mark.parametrize(
    "other",
    [
        disk(0, 2, 1, "uncertain"),  # Conflicts with the disk boundary.
        disk(0, 0, 1, "foreground", 1),
        disk(0, 3, 1, "foreground"),
        disk(0, 1, 1, "foreground", -1),
        disk(0, 1.2, 1, "foreground"),
        disk(0, 1, True, "foreground"),
        disk(0, 1, 1, "unknown"),
    ],
)
def test_invalid_or_conflicting_disks_raise(other):
    rgb = np.zeros((3, 3, 3), dtype=np.uint8)
    with pytest.raises(ValueError):
        occlusion.audit_frame(0, rgb, rgb, [disk(0, 1, 1, "foreground", 1), other])


def test_invalid_inputs_cannot_become_zero_leaks():
    rgb = np.zeros((3, 4, 3), dtype=np.uint8)
    samples = [disk(0, 0, 0, "foreground")]
    with pytest.raises(ValueError, match="no annotations"):
        occlusion.audit_frame(1, rgb, rgb, samples)
    for bad in (rgb[:, :, :2], rgb[:, :2], rgb.astype(np.int16), rgb.astype(float)):
        with pytest.raises(ValueError):
            occlusion.audit_frame(0, rgb, bad, samples)
    for bad in (np.ones((4, 3)), *(np.full((3, 4), v) for v in (np.nan, np.inf, -0.1, 1.1))):
        with pytest.raises(ValueError):
            occlusion.audit_frame(0, rgb, rgb, samples, visibility=bad)
