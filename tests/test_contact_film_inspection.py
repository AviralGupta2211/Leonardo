"""Source-only witnesses and synthetic in-memory layers for the inspection pass."""

import hashlib
import importlib
import json
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
inspection = importlib.import_module("experiments.contact_film.inspection")
plate = inspection.plate


def _disk(i, label, radius=0):
    return {"frame": i, "label": label, "x": 5, "y": 3, "radius": radius}


@pytest.fixture
def take(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    # Keep the real source clock and cut indices. Substitute a tiny gate and
    # the array reader so that no decoder, encoder or image files are needed.
    box = np.s_[1:6, 2:10]
    monkeypatch.setattr(plate, "SHAPE", (7, 12, 3))
    monkeypatch.setattr(plate, "SOURCE", "a" * 64)
    monkeypatch.setattr(inspection.attach, "BOX", box)
    monkeypatch.setattr(inspection.cv2, "setNumThreads", lambda n: None)
    times = [7 + (i * 1001 + 30) // 60 for i in range(plate.COUNT)]
    originals = [
        np.full(plate.SHAPE, (i % 256, i // 256, 90), np.uint8) for i in range(plate.COUNT)
    ]
    monkeypatch.setattr(plate, "probe", lambda _: times)
    monkeypatch.setattr(plate, "frames", lambda _: enumerate(originals))
    audit = Mock(return_value={"source": plate.SOURCE})
    monkeypatch.setattr(inspection.weave, "audit", audit)

    def foreground(rgb):
        # The skipped exposure's five hand pixels outweigh the one on frame zero.
        i = int(rgb[0, 0, 0]) + 256 * int(rgb[0, 0, 1])
        return np.full((5, 8), {0: 1, 1: 0.25}.get(i, 0), np.float32)

    monkeypatch.setattr(inspection.matte, "foreground", foreground)
    rows = []
    tiles = {}
    for point in plate.conform(times):
        i, f = point["source"], point["frame"]
        rgb = originals[i]
        live = rgb.astype(np.uint16) * 257
        tiles[f, "Live"] = live
        tiles[f, "Fixed"] = live[box].copy()
        for name in ("Coverage", "Visible", "Foreground", "Shadow"):
            tiles[f, name] = np.zeros((5, 8), np.uint16)
        rows.append(
            {
                "input_rgb": hashlib.sha256(rgb).hexdigest(),
                "source": i,
                "frame": f,
                "tracked": {"changed": int(f in (1, 4)), "leaked": 0},
                "fixed": {"changed": int(f == 1)},
            }
        )

    def load(path, shape, channels):
        name = path.parent.name
        assert channels == (3 if name in ("Live", "Fixed") else 1)
        return tiles[int(path.stem), name]

    monkeypatch.setattr(inspection.weave, "load", load)
    # A one-code tracked leak despite the solve's clean ledger. Keep the
    # comparison independently visible, with a different channel and delta.
    tiles[1, "Live"][3, 5, 2] += 1
    tiles[1, "Fixed"][2, 3, 0] += 9
    tiles[1, "Foreground"][2, 3] = 21845
    tiles[1, "Coverage"][2, 3] = 39321
    tiles[1, "Visible"][2, 3] = 26214
    tiles[1, "Shadow"][2, 3] = 43690
    # Three successive reveals are suppressed, off the footprint, then recovered.
    tiles[2, "Coverage"][2, 3] = tiles[2, "Foreground"][2, 3] = 65535
    tiles[4, "Coverage"][2, 3] = tiles[4, "Visible"][2, 3] = 65535
    tiles[4, "Live"][3, 5, 1] += 1

    samples = [_disk(0, "foreground"), _disk(1, "foreground", 1)]
    # 41 2/3 ms is closer to 50 ms (source 3) than to 33 ms (source 2).
    samples.extend(_disk(i, "exposed") for i in (3, 5, 7))
    marks = root / "marks.json"
    plate.write(marks, {"rights": {"sha256": plate.SOURCE}, "samples": samples})
    plate.write(root / "measurements.json", {"frames": rows})
    pin = plate.digest(marks)
    return SimpleNamespace(
        root=root,
        marks=marks,
        pin=pin,
        audit=audit,
        originals=originals,
        tiles=tiles,
        rows=rows,
        run=lambda key=pin: inspection.run(None, root, "seal", marks, key),
    )


def test_native_witnesses_and_on_screen_evidence_are_distinct(take):
    report = take.run()
    json.dumps(report, allow_nan=False)
    assert take.audit.call_args_list == [call(take.root, "seal")] * 2
    assert report["observations"] == take.pin
    assert report["native_frames"] == [0, 1, 3, 5, 7]
    assert report["included"] == [0, 3, 5, 7]
    assert report["not_displayed"] == [1]
    assert report["native_visibility"] == {
        "foreground": {"pixels": 6, "wrong_side": 5, "mean_error": 0.625},
        "exposed": {"pixels": 3, "wrong_side": 0, "mean_error": 0},
    }

    fixed = report["evidence"]["fixed"][0]["labels"]["foreground"]
    tracked = report["evidence"]["tracked"][0]["labels"]["foreground"]
    assert fixed["max_delta16"] == 9 and tracked["max_delta16"] == 1
    assert tracked["support_mean"] == pytest.approx(0.6)
    assert tracked["visibility_mae"] == pytest.approx(2 / 3)
    assert tracked["alpha_mae"] == pytest.approx(0.4)
    assert tracked["shadow_mae"] == pytest.approx((2 / 3) * (2 / 3) * 0.4)
    assert report["edits"]["fixed"]["missing_support_frames"] == [0, 3, 5, 7]
    counts = report["edits"]["tracked"]
    assert counts["frames"] == [0, 3, 5, 7] and not counts["missing_frames"]
    assert counts["leak_frames"] == [0]
    assert counts["leak_overlap_pixels"] == counts["foreground_pixels"] == 1
    assert counts["fully_suppressed_frames"] == counts["no_exposed_change_frames"] == [3]
    assert counts["no_exposed_overlap_frames"] == [5]
    assert counts["exposed_overlap_pixels"] == 2
    assert counts["changed_exposed_overlap_pixels"] == 1


def test_missing_scheduled_witness_is_a_gap_in_both_edits(take, monkeypatch):
    monkeypatch.setattr(
        plate, "frames", lambda _: ((i, rgb) for i, rgb in enumerate(take.originals) if i != 5)
    )
    report = take.run()
    for counts in report["edits"].values():
        assert counts["missing_frames"] == [5]
        assert counts["frames"] == [0, 3, 7]
    assert report["not_displayed"] == [1]


@pytest.mark.parametrize(
    "fault, reason",
    [
        ("hash", "source mapping"),
        ("source", "source mapping"),
        ("frame", "source mapping"),
        ("count", "change ledger"),
        ("outside", "outside the bracket"),
        ("protected", "leak through stored foreground"),
        ("coverage", "inconsistent layer coverage"),
    ],
)
def test_unannotated_exposure_still_requires_consistent_layers_and_identity(take, fault, reason):
    row = take.rows[4]
    assert row["source"] == 10 and row["frame"] == 5
    if fault == "hash":
        row["input_rgb"] = "0" * 64
    elif fault in ("source", "frame"):
        row[fault] += 1
    elif fault == "count":
        row["tracked"]["changed"] = 1
    elif fault == "coverage":
        take.tiles[5, "Visible"][2, 3] = 3
    else:
        row["tracked"]["changed"] = 1
        if fault == "outside":
            take.tiles[5, "Live"][3, 1, 0] += 1
        else:
            take.tiles[5, "Live"][3, 5, 0] += 1
            take.tiles[5, "Foreground"][2, 3] = 65535
    (take.root / "measurements.json").write_bytes(plate.canonical({"frames": take.rows}))
    with pytest.raises(ValueError, match=reason):
        take.run()


def test_recheck_witness_identity_after_scoring(take, monkeypatch):
    def frames(_):
        yield from enumerate(take.originals)
        take.marks.write_bytes(b"{}")

    monkeypatch.setattr(plate, "frames", frames)
    with pytest.raises(ValueError, match="input changed"):
        take.run()


@pytest.mark.parametrize(
    "fault, reason",
    [
        ("pin", "unexpected observations"),
        ("source", "different footage"),
        ("frame", "unknown frame"),
        ("skipped", "no overlapping witnesses"),
        ("hand_only", "missing hand or reveal"),
        ("short", "wrong duration"),
        ("assembly", "input changed"),
    ],
)
def test_reject_unbound_or_insufficient_evidence(take, fault, reason):
    marks = plate.read(take.marks)
    if fault == "source":
        marks["rights"]["sha256"] = "b" * 64
    elif fault == "frame":
        marks["samples"][0]["frame"] = plate.COUNT
    elif fault == "skipped":
        marks["samples"] = [_disk(1, "foreground"), _disk(2, "exposed")]
    elif fault == "hand_only":
        marks["samples"] = [_disk(0, "foreground")]
    elif fault == "short":
        (take.root / "measurements.json").write_bytes(plate.canonical({"frames": take.rows[:-1]}))
    elif fault == "assembly":
        take.audit.side_effect = [
            {"source": plate.SOURCE},
            {"source": plate.SOURCE, "changed": True},
        ]
    take.marks.write_bytes(plate.canonical(marks))
    key = "0" * 64 if fault == "pin" else plate.digest(take.marks)
    with pytest.raises(ValueError, match=reason):
        take.run(key)


def test_only_off_clock_protection_does_not_earn_an_edit_result(take):
    marks = plate.read(take.marks)
    marks["samples"] = [p for p in marks["samples"] if p["frame"] != 0]
    take.marks.write_bytes(plate.canonical(marks))
    with pytest.raises(ValueError, match="missing hand or reveal in cut"):
        take.run(plate.digest(take.marks))


@pytest.mark.parametrize("kind", ["Fixed", "Live"])
def test_unobserved_frame_also_rejects_an_unsupported_colour_change(take, kind):
    if kind == "Fixed":
        take.tiles[5, kind][2, 3, 1] += 12345
        reason = "fixed ledger"
    else:
        take.tiles[5, kind][3, 5, 1] += 12345
        take.rows[4]["tracked"]["changed"] = 1
        (take.root / "measurements.json").write_bytes(plate.canonical({"frames": take.rows}))
        reason = "large change"
    with pytest.raises(ValueError, match=reason):
        take.run()


def test_inspection_must_leave_the_assembly_untouched(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "sealed"
    nested = root / "plates"
    nested.mkdir(parents=True)
    work = Mock(return_value={"pass": True})
    monkeypatch.setattr(inspection, "run", work)
    args = (tmp_path / "source", root, "a" * 64, tmp_path / "marks", "b" * 64)
    for folder in (nested, root):
        with pytest.raises(ValueError, match="inside an original"):
            inspection.save(*args, folder / "report.json")
        assert not (folder / "report.json").exists()
    work.assert_not_called()
    out = tmp_path.resolve() / "report.json"
    assert inspection.save(*args, out) == plate.read(out) == {"pass": True}
    work.assert_called_once_with(*args)
