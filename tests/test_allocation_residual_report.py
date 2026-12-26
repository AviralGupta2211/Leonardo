"""Synthetic #185 panels, tiny RGB pins and independently computed held-out totals."""

import json
from hashlib import sha256
from itertools import product

import pytest
from PIL import Image

np = pytest.importorskip("numpy")

from experiments import allocation_residual_report as report

VIEWS = tuple(product(("original", "edit"), (1, 48, 96)))
SEEDS = (37, 271)
SIZE = (64, 24)


def _pin(label):
    return sha256(label.encode()).hexdigest()


def _pair(shot="edit", frame=48):
    pair = []
    for k, seed in enumerate(SEEDS):
        # Each of 1..6 survives five of the six comparisons. Only 7 survives all.
        failures = [sorted(set(range(1, 8)) - {3 * k + i}) for i in (1, 2, 3)]
        pair.append(
            {
                "shot": shot,
                "frame": frame,
                "seed": seed,
                "pilot_seed": SEEDS[1 - k],
                "candidate_sha256": [_pin(f"{shot}/{frame}/{seed}/{n}") for n in (4, 8, 16)],
                "order": list(range(8)),
                "panels": {
                    "64": {
                        "controls": [_pin(f"{shot}/{frame}/low/{i}") for i in SEEDS],
                        "disputed": [7],
                        "failures": [[0], [0], [0]],
                    },
                    "2048": {
                        "controls": [_pin(f"{shot}/{frame}/high/{i}") for i in SEEDS],
                        "disputed": [0],
                        "failures": failures,
                    },
                },
            }
        )
    for i in (0, 1):
        pair[i]["pilot_sha256"] = pair[1 - i]["candidate_sha256"][0]
    return pair


@pytest.fixture
def tiny(monkeypatch):
    monkeypatch.setattr(report.ladder, "SIZE", SIZE)
    monkeypatch.setattr(report.ladder, "PIXELS", (256,) * 4 + (128,) * 4)
    monkeypatch.setattr(report.ladder, "SHUFFLE", tuple(reversed(range(8))))


def _store(root, name, value, monkeypatch):
    payload = report.ladder._encoded(value).encode()
    (root / f"{name}.json").write_bytes(payload)
    monkeypatch.setattr(report, name.upper(), sha256(payload).hexdigest())


@pytest.fixture
def panel(tiny, tmp_path, monkeypatch):
    runs = []
    for shot, seed, n in product(("original", "edit"), SEEDS, (4, 8, 16)):
        tag = f"{seed}-{shot}-full" if n == 4 else f"ladder-{seed}-{shot}-full{n}"
        runs.append({"run_id": tag, "arm": f"full{n}", "sha256": _pin(tag)})
    doc = {"runs": runs, "poses": [row for view in VIEWS for row in _pair(*view)]}
    _store(tmp_path, "blocks", doc, monkeypatch)
    _store(tmp_path, "bound", report.ladder.report(doc), monkeypatch)
    return tmp_path


@pytest.mark.parametrize("name", ["blocks", "bound"])
def test_load_pins_the_bytes_of_both_inputs(panel, name):
    assert report.load(panel) == json.loads((panel / "blocks.json").read_bytes())
    path = panel / f"{name}.json"
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="Changed #185 panel"):
        report.load(panel)


def test_load_requires_matching_measurements_even_with_matching_digests(panel, monkeypatch):
    result = json.loads((panel / "bound.json").read_bytes())
    # Preserve both population and summary, move the measured persistent location.
    first, second = result["poses"]["2048"][:2]
    assert first["persistent"] == [4, 5, 6, 7]
    assert second["persistent"] == [1, 2, 3, 7]
    second["persistent"] = [1, 2, 3, 6]
    _store(panel, "bound", result, monkeypatch)
    with pytest.raises(ValueError, match="Different #185 replay"):
        report.load(panel)


@pytest.mark.parametrize("change", ["reused", "pilot"])
def test_replay_checks_image_identity_across_rows(panel, monkeypatch, change):
    doc = report.load(panel)
    a, b = doc["poses"][:2]
    if change == "reused":
        b["candidate_sha256"][2] = a["candidate_sha256"][1]
    else:
        b["pilot_sha256"] = a["candidate_sha256"][1]  # Wrong sample count, right seed.
    _store(panel, "blocks", doc, monkeypatch)
    with pytest.raises(ValueError, match="Candidate pin reused|Pilot mismatch"):
        report.load(panel)


def test_group_is_the_six_way_high_sample_intersection(tiny):
    pair = _pair()
    eligible, persistent = report._mask(pair)
    assert eligible == set(range(1, 8)) and persistent == {7}
    pair[1]["panels"]["2048"]["failures"][2].remove(7)
    assert report._mask(pair) == (eligible, set())


@pytest.mark.parametrize("change", ["order", "shot", "frame", "controls", "disputed", "overlap"])
def test_unaligned_groups_are_rejected(tiny, change):
    pair = _pair()
    if change == "order":
        pair.reverse()
    elif change == "shot":
        pair[1]["shot"] = "original"
    elif change == "frame":
        pair[1]["frame"] = 96
    elif change == "controls":
        pair[1]["panels"]["2048"]["controls"].reverse()
    elif change == "disputed":
        pair[1]["panels"]["2048"]["disputed"] = []
    else:
        for row in pair:
            row["panels"]["2048"]["disputed"] = [0, 7]
    with pytest.raises(ValueError, match="Unaligned view|Mixed controls|Disputed blocks"):
        report._mask(pair)


@pytest.fixture
def captures(tiny, tmp_path):
    study, refs = tmp_path / "study", tmp_path / "refs"
    pair = _pair()

    def png(base, tag, color, marker=None):
        path = base / tag / "frame_0048.png"
        path.parent.mkdir(parents=True)
        img = Image.new("RGB", SIZE, color)
        if marker is not None:
            img.paste((marker,) * 3, (48, 16, 64, 24))
            img.paste((255,) * 3, (0, 0, 16, 16))  # Excluded by the reference disagreement.
        img.save(path)
        return sha256(path.read_bytes()).hexdigest()

    controls = [png(refs, "2048-12011-edit", "red"), png(refs, "2048-14009-edit", "lime")]
    for row in pair:
        row["panels"]["2048"]["controls"] = controls.copy()
    pair[0]["candidate_sha256"] = [
        png(study, "37-edit-full", "blue", 34),
        png(study, "ladder-37-edit-full8", "magenta", 110),
        png(study, "ladder-37-edit-full16", "black", 5),
    ]
    pair[1]["candidate_sha256"] = [
        png(study, "271-edit-full", "yellow"),
        png(study, "ladder-271-edit-full8", "cyan"),
        png(study, "ladder-271-edit-full16", "white"),
    ]
    for i in (0, 1):
        pair[i]["pilot_sha256"] = pair[1 - i]["candidate_sha256"][0]
    return study, refs, pair


def test_pose_binds_luma_seed_order_and_each_level_to_the_correct_pixels(captures):
    pose = report._pose(*captures)
    assert (pose["shot"], pose["frame"]) == ("edit", 48)
    assert set(pose["results"]) == {"4", "8", "16"}
    for level, first, second in (("4", 29, 226), ("8", 105, 179), ("16", 0, 255)):
        # Pillow RGB8 luma for red and green is 76 and 150. Only seed 37
        # carries a five-code marker in the persistent clipped bottom block.
        a, b = first - 76, second - 150
        for name, blocks, n, marked in (
            ("all", 7, 1280, 128),
            ("persistent", 1, 128, 128),
            ("other", 6, 1152, 0),
        ):
            g = pose["results"][level][name]
            assert (g["blocks"], g["n"]) == (blocks, n)
            assert g["error_sum"] == [a * n + 5 * marked, b * n]
            assert g["total"]["cross"] == (a * n + 5 * marked) * b
            assert g["total"]["sse"] == (n * (a * a + b * b) + marked * (10 * a + 25)) / 2
            assert g["ac"]["sse"] == 0


@pytest.mark.parametrize("which", ["candidate", "reference"])
def test_wrong_image_bytes_are_rejected(captures, which):
    study, refs, pair = captures
    if which == "candidate":
        pair[1]["candidate_sha256"][2] = pair[1]["candidate_sha256"][0]
    else:
        for row in pair:
            row["panels"]["2048"]["controls"].reverse()
    with pytest.raises(ValueError, match="Changed probe"):
        report._pose(study, refs, pair)


@pytest.mark.parametrize(("mode", "size"), [("RGB", SIZE[::-1]), ("L", SIZE)])
def test_matching_pin_still_requires_the_registered_rgb_grid(captures, mode, size):
    study, refs, pair = captures
    path = study / "37-edit-full/frame_0048.png"
    Image.new(mode, size, "blue").save(path)
    pair[0]["candidate_sha256"][0] = sha256(path.read_bytes()).hexdigest()
    pair[1]["pilot_sha256"] = pair[0]["candidate_sha256"][0]
    with pytest.raises(ValueError, match="Unexpected probe format"):
        report._pose(study, refs, pair)


def test_distinct_png_pins_cannot_disguise_equal_luma_within_a_pair(captures):
    study, refs, pair = captures
    path = study / "ladder-271-edit-full8/frame_0048.png"
    Image.new("RGB", SIZE, (76, 76, 76)).save(path)
    pair[1]["candidate_sha256"][1] = sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="Duplicate decoded luma"):
        report._pose(study, refs, pair)


def _flat(values, height, eligible, persistent):
    planes = [np.full((height, 16), value, dtype=np.uint8) for value in values]
    return report.residual.analyze(planes[:2], planes[2:], eligible, persistent)


def test_aggregate_weights_pixels_and_keeps_direction_and_block_denominators_separate():
    large = _flat((20, 30, 18, 28), 32, {0, 1}, {0, 1})
    small = _flat((50, 60, 49, 63), 24, {0, 1}, {1})
    empty = large["other"]
    # 512 pixels at paired SSE/pixel 4, then 128 at 5. Both offset projections
    # on the first pose are exact. Both miss by four codes on the second pose.
    out = report.aggregate([empty, large["persistent"], small["persistent"]])
    assert (out["n"], out["blocks"]) == (640, 3)
    assert (
        out["total"]
        == out["dc"]
        == {
            "sse": 4.2,
            "cross": 2.6,
            "target_noise": 50,
            "reference_noise": 59.6,
            "all_pairs_sse": 58.2,
            "mean_shift": -51.4,
        }
    )
    assert not any(out["ac"].values())
    assert out["projected"]["offset"] == {
        "mse": 3.2,
        "delta": -1,
        "better_directions": 2,
        "directions": 4,
        "wins": 4,
        "losses": 2,
        "ties": 0,
    }
    for model in ("contrast", "shift"):
        assert out["projected"][model] == {
            "mse": 4.2,
            "delta": 0,
            "better_directions": 0,
            "directions": 4,
            "wins": 0,
            "losses": 0,
            "ties": 6,
        }
    with pytest.raises(ValueError, match="Empty panel"):
        report.aggregate([empty])


def test_summary_distinguishes_directional_gains_losses_and_model_identity():
    # One block in each of two views. Each subset has one empty view.
    y, x = np.indices((5, 5))
    a, b = 40 + 4 * x * y, 110 + 8 * x * y
    wave = np.array([[-1, 1]])

    def measure(i, *values):
        planes = [np.asarray(v + i, dtype=np.uint8) for v in values]
        return report.residual.analyze(planes[:2], planes[2:], {0}, {0} if i else set())

    views = []
    for i in range(2):
        views.append(
            {
                "results": {
                    "4": measure(i, a, b, a - y + x, b - 2 * y + 2 * x),
                    "8": measure(i, a, b, a - y + x, b + 2 * y - 2 * x),
                    "16": measure(i, 50 + 4 * wave, 100 + 6 * wave, 50 + 8 * wave, 100 + 7 * wave),
                }
            }
        )
    summary = report.summarize(views)
    assert set(summary) == {"4", "8", "16"}
    for name, count in (("all", 2), ("persistent", 1), ("other", 1)):
        # Equal shifts cancel both errors. Opposite shifts double both.
        for level, mse, wins in (("4", 0, 2 * count), ("8", 40, 0)):
            group = summary[level][name]
            assert group["total"]["sse"] == group["ac"]["sse"] == 10
            assert group["projected"]["shift"] == {
                "mse": mse,
                "delta": mse - 10,
                "better_directions": wins,
                "directions": 2 * count,
                "wins": wins,
                "losses": 2 * count - wins,
                "ties": 0,
            }
        # Gains 2 and 7/6 produce held-out MSEs 25 and 100/9. Only 100/9
        # improves its own baseline (16), even though both exceed the pooled 8.5.
        out = summary["16"][name]
        assert out["total"]["sse"] == 8.5
        contrast = out["projected"]["contrast"]
        assert contrast["mse"] == pytest.approx(325 / 18)
        assert contrast["delta"] == pytest.approx(325 / 18 - 8.5)
        assert contrast["better_directions"] == contrast["wins"] == contrast["losses"] == count
        assert out["projected"]["shift"]["ties"] == 2 * count


def test_evaluate_rejects_a_replayed_panel_with_the_wrong_population(panel, monkeypatch):
    # Exercise all six tiny poses through the actual grouping and summarization.
    # Only the large frame reads are replaced with distinct synthetic constants.
    calls = {}

    def luma(path, digest):
        assert path not in calls
        calls[path] = digest
        return np.full(SIZE[::-1], len(calls), dtype=np.uint8)

    monkeypatch.setattr(report, "_luma", luma)
    with pytest.raises(ValueError, match="Unexpected allocation population"):
        report.evaluate(panel / "study", panel / "refs", panel)
    assert len(calls) == len(set(calls.values())) == 48
    assert sum(p.is_relative_to(panel / "refs") for p in calls) == 12


def test_same_pixels_across_levels_rejected(captures):
    study, refs, pair = captures
    path = study / "ladder-271-edit-full8/frame_0048.png"
    Image.new("RGB", SIZE, "yellow").save(path, compress_level=0)
    pair[1]["candidate_sha256"][1] = sha256(path.read_bytes()).hexdigest()
    assert pair[1]["candidate_sha256"][1] != pair[1]["candidate_sha256"][0]
    with pytest.raises(ValueError, match="Duplicate decoded luma"):
        report._pose(study, refs, pair)


def test_fits_must_be_reciprocal_and_distinguish_roundoff():
    group = _flat((20, 30, 18, 28), 32, {0, 1}, {0, 1})["all"]
    a, b = group["fits"]
    a["offset"]["mse"] = float(np.nextafter(a["baseline_mse"], 0))
    assert report.aggregate([group])["projected"]["offset"]["better_directions"] == 1
    for fits in ([a], [b, b]):
        with pytest.raises(ValueError, match="repeated direction"):
            report.aggregate([{**group, "fits": fits}])
