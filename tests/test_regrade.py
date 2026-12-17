"""Host-only checks for a second exposure edit on a retained capture."""

import math
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from experiments import radiance as lab
from experiments import regrade
from leonardo.studio.runtime import read, sha, write
from tests import test_radiance_integrity as synthetic
from tests.test_studio_evidence import save

scene = synthetic.scene


@pytest.mark.parametrize(
    "levels,desired",
    [
        ([0, 1], [0.75, 0.125]),
        ([0, 0.37, 0.405, 1, 0.384], [0.75, 0.5, 0.25, 0.125, 0.4]),
        ([0.37, 1, 0, 0.405] * 24, [0.5, 0.125, 0.75, 0.25] * 24),
    ],
)
def test_curve_is_stationary_for_clipped_targets(levels, desired):
    curve = regrade.solve(levels)
    assert len(curve) == len(levels)
    for i, (ev, target) in enumerate(zip(curve, desired, strict=True)):
        assert 0.125 <= ev <= 0.75
        # Half the objective gradient. Endpoints have just one incident difference.
        neighbors = [j for j in (i - 1, i + 1) if 0 <= j < len(curve)]
        residual = ev - target + 8 * sum(ev - curve[j] for j in neighbors)
        assert residual == pytest.approx(0, abs=1e-12)


@pytest.mark.parametrize("level,ev", [(0, 0.75), (0.37, 0.5), (1, 0.125)])
def test_constant_brightness_has_no_endpoint_bias(level, ev):
    curve = regrade.solve([level] * 96)
    assert all(0.125 <= value <= 0.75 for value in curve)
    assert curve == pytest.approx([ev] * 96, abs=1e-12)


@pytest.mark.parametrize(
    "levels", [[], [0.3], [-0.001, 0], [0, 1.001], [0, math.nan], [math.inf, 0], [0, -math.inf]]
)
def test_invalid_brightness(levels):
    with pytest.raises(ValueError):
        regrade.solve(levels)


@pytest.mark.parametrize("before,after", [([], []), ([0.2, 0.3], [0.4]), ([0.2], [0.3, 0.4])])
def test_score_requires_registered_frames(before, after):
    with pytest.raises(ValueError):
        regrade.score(before, after)


def test_equal_fractional_code_error_cannot_qualify_on_roundoff():
    result = regrade.score([109.1 / 255, 109.3 / 255], [115.1 / 255, 115.3 / 255])
    assert result["minimum_lift"] > 1 / 255
    assert not result["passed"]
    assert regrade.score([109.1 / 255, 109.3 / 255], [115.1 / 255, 115.299 / 255])["passed"]


def test_score_requires_a_full_code_on_every_frame_even_when_mae_improves():
    before = [0.2, 0, 0.3]
    result = regrade.score(before, [0.4, 1 / 255, 0.45])
    assert result["passed"]
    assert result["minimum_lift"] == 1 / 255
    assert result["original_mae"] == pytest.approx((0.24 + 0.44 + 0.14) / 3)
    assert result["edited_mae"] == pytest.approx((0.04 + 0.44 - 1 / 255 + 0.01) / 3)
    for lift in (0, 0.999 / 255):
        rejected = regrade.score(before, [0.4, lift, 0.45])
        assert rejected["edited_mae"] < rejected["original_mae"]
        assert not rejected["passed"]


def test_one_code_survives_normalization_without_rounding_the_reported_lift():
    before = [code / 255 for code in range(255)] + [0.0]
    after = [(code + 1) / 255 for code in range(255)] + [0.44]
    result = regrade.score(before, after)
    assert result["passed"]
    assert result["minimum_lift"] == min(b - a for a, b in zip(before, after, strict=True))


def test_lift_tolerance_is_at_most_one_ulp_of_each_frames_brightness():
    before = [100 / 255, 0.1, 0.9]
    after = [101 / 255, 0.4, 0.91]
    assert regrade.score(before, after)["passed"]
    after[0] = math.nextafter(after[0], 0.0)
    assert after[0] - before[0] < 1 / 255 - math.ulp(after[0])
    result = regrade.score(before, after)
    assert result["edited_mae"] < result["original_mae"]
    assert not result["passed"]


@pytest.mark.parametrize("after", [0.48, 0.55])
def test_lift_without_strict_mae_improvement_fails(after):
    result = regrade.score([0.4, 0.4], [after, after])
    assert result["minimum_lift"] > 1 / 255
    assert result["edited_mae"] >= result["original_mae"]
    assert not result["passed"]


@pytest.fixture
def retained(scene, tmp_path, monkeypatch):
    root, previous, scale = scene
    launch = lab.launch

    def render(command, log):
        target = Path(command[-1])
        if target.name == "source.json":
            return write(target, synthetic.observation([0.0, 0.0], False))
        launch(command, log)
        if target.name.endswith("-job.json"):
            # Shift the synthetic scene below the target before stage hashes are taken.
            frames = Path(read(target)["root"]) / "frames"
            for frame in frames.glob("*.png"):
                with Image.open(frame) as image:
                    darker = image.point(lambda v: v - 24)
                darker.save(frame)

    monkeypatch.setattr(lab, "launch", render)
    assert lab.experiment(root, previous)["status"] == "technical_pass"
    scale.update(full=12, replay=12)
    return root, previous, tmp_path / "edit", scale


@pytest.mark.parametrize("legacy", [False, True])
def test_reuses_verified_capture_without_changing_inputs(retained, legacy):
    root, previous, out, _ = retained
    if legacy:
        synthetic.legacy_summary(previous)

    def inputs():
        return {p: sha(p) for d in (root, previous) for p in d.rglob("*") if p.is_file()}

    original = inputs()
    result = regrade.run(root, previous, out)
    assert result == read(out / "summary.json")
    assert result["status"] == "technical_pass" and result["source_preserved"]
    assert result["matched_quality"] == "unverified" and result["manual_edits"] == 0
    assert result["capture"] == original[previous / "summary.json"]
    assert result["original_observer"] == sha(out / "source.json")
    assert result["curve"] == pytest.approx(regrade.solve([99 / 255, 102 / 255]))
    assert list(result["stages"]) == result["order"] == ["full", "replay"]
    for mode, traced in (("full", 2), ("replay", 0)):
        job = read(out / f"{mode}-job.json")
        assert Path(job["cache"]) == previous.resolve() / "capture"
        assert job["exposures"] == result["curve"]
        assert result["stages"][mode]["worker"]["traced_frames"] == traced
        assert result["stage_sha256"][mode] == sha(out / mode / "stage.json")
        assert result["grades"][mode]["minimum_lift"] == pytest.approx(4 / 255)
    assert inputs() == original


@pytest.mark.parametrize(
    "full,replay,full_pass,replay_pass,agreement",
    [
        (0, 0, False, False, True),
        (-12, -12, False, False, True),
        (12, 0, True, False, True),
        (0, 12, False, True, True),
        (96, 96, False, False, True),  # Both edits overshoot the target.
        (6, 36, True, True, False),
    ],
)
def test_each_grade_and_pairwise_agreement_are_required(
    retained, full, replay, full_pass, replay_pass, agreement
):
    root, previous, out, scale = retained
    scale.update(full=full, replay=replay)
    result = regrade.run(root, previous, out)
    assert all(row["pixels"]["passed"] for row in result["stages"].values())
    assert result["grades"]["full"]["passed"] is full_pass
    assert result["grades"]["replay"]["passed"] is replay_pass
    assert result["comparison"]["protocol_passed"] is agreement
    assert result["status"] == "unresolved"


def test_one_bad_block_fails_even_when_frame_averages_pass(retained, monkeypatch):
    root, previous, out, _ = retained
    launch = lab.launch

    def damage_block(command, log):
        launch(command, log)
        if log.stem == "replay":
            frame = out / "replay/frames/frame_0001.png"
            with Image.open(frame) as image:
                pixels = image.copy()
            # Keep the block mean unchanged but destroy its local structure.
            level = pixels.getpixel((0, 0))[0]
            pixels.paste((level - 20,) * 3, (0, 0, 8, 16))
            pixels.paste((level + 20,) * 3, (8, 0, 16, 16))
            pixels.save(frame)

    monkeypatch.setattr(lab, "launch", damage_block)
    result = regrade.run(root, previous, out)
    comparison = result["comparison"]
    assert comparison["passed"] and not comparison["protocol_passed"]
    assert all(row["pixels"]["passed"] for row in result["stages"].values())
    assert all(grade["passed"] for grade in result["grades"].values())
    assert result["status"] == "unresolved"


@pytest.mark.parametrize("mode", ["full", "replay"])
def test_agreement_and_improvement_cannot_override_failed_pixels(retained, monkeypatch, mode):
    root, previous, out, _ = retained
    observe = lab.observe

    def check(frames, *args):
        pixels = observe(frames, *args)
        if frames == out / mode / "frames":
            pixels.update(passed=False, defects=["frozen"])
        return pixels

    monkeypatch.setattr(lab, "observe", check)
    result = regrade.run(root, previous, out)
    assert result["comparison"]["protocol_passed"]
    assert all(grade["passed"] for grade in result["grades"].values())
    assert result["status"] == "unresolved"


@pytest.mark.parametrize("field", ["status", "source", "source_evidence", "cache"])
def test_rejects_bad_capture_before_starting_work(retained, monkeypatch, field):
    root, previous, out, _ = retained
    if field == "cache":
        (previous / "capture/linear/frame_0001.exr").write_bytes(b"x")
    else:
        path = previous / "summary.json"
        prior = read(path)
        prior[field] = "unresolved" if field == "status" else "0" * 64
        save(path, prior)
    monkeypatch.setattr(lab, "launch", lambda *_: pytest.fail("Used an unverified capture"))
    with pytest.raises(ValueError):
        regrade.run(root, previous, out)
    summary = read(out / "summary.json")
    assert summary["status"] == "error" and summary["failed_stage"] == "setup"
    assert summary["stages"] == {}


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("field", ["comparison", "pixels", "timing"])
def test_prior_pass_must_match_independent_audit(retained, monkeypatch, legacy, field):
    root, previous, out, _ = retained
    path = previous / "summary.json"
    prior = synthetic.legacy_summary(previous) if legacy else read(path)
    if field == "comparison":
        prior["comparison"]["protocol_passed"] = False
    elif field == "timing":
        prior["total_s"] = prior["setup_s"]
    else:
        row = prior["stages"]["capture"]
        row["pixels"]["mean_luma"] = 0.9
        stage = previous / "capture/stage.json"
        save(stage, row)
        if not legacy:
            prior["stage_sha256"]["capture"] = sha(stage)
    save(path, prior)
    monkeypatch.setattr(lab, "launch", lambda *_: pytest.fail("Started before prior audit"))
    with pytest.raises(ValueError, match="Inconsistent"):
        regrade.run(root, previous, out)
    assert read(out / "summary.json")["failed_stage"] == "setup"


@pytest.mark.parametrize("passed", [False, True])
def test_prior_audit_must_pass_for_the_same_source_report(retained, monkeypatch, passed):
    root, previous, out, _ = retained
    report = "0" * 64 if passed else sha(root / "report.json")
    audit = {"passed": passed, "source_report_sha256": report}
    monkeypatch.setattr(lab, "recheck", lambda *_: audit)
    monkeypatch.setattr(lab, "launch", lambda *_: pytest.fail("Used an invalid audit"))
    with pytest.raises(ValueError, match="Prior audit"):
        regrade.run(root, previous, out)


@pytest.mark.parametrize("exposures,keys", [([0.0, 0.1], []), ([0.0, 0.0], [[1, 0.0]])])
def test_reopened_source_must_be_ungraded(retained, monkeypatch, exposures, keys):
    root, previous, out, _ = retained
    original = synthetic.observation(exposures, False)
    original["exposure_keys"] = keys
    monkeypatch.setattr(lab, "launch", lambda command, log: write(Path(command[-1]), original))
    with pytest.raises(ValueError, match="ungraded source"):
        regrade.run(root, previous, out)
    assert not (out / "full-job.json").exists()


def test_matching_edits_must_also_match_capture_settings(retained, monkeypatch):
    root, previous, out, _ = retained
    launch = lab.launch

    def change_look(command, log):
        launch(command, log)
        if log.stem in ("full", "replay"):
            worker = out / log.stem / "worker.json"
            save(worker, dict(read(worker), look="Different"))

    monkeypatch.setattr(lab, "launch", change_look)
    with pytest.raises(ValueError, match="Changed capture settings"):
        regrade.run(root, previous, out)


@pytest.mark.parametrize(
    "changed",
    [
        "experiment/summary.json",
        "experiment/capture/linear/frame_0002.exr",
        "experiment/capture/frames/frame_0001.png",
        "source/report.json",
        "source/take-00/shot.blend",
        "edit/source.json",
        "edit/full-job.json",
        "edit/full/stage.json",
        "edit/full/observed.json",
        "edit/replay/worker.json",
        "edit/replay/shot.blend",
        "edit/replay/preview.mp4",
        "edit/replay/frames/frame_0002.png",
    ],
)
def test_rechecks_inputs_and_outputs_after_comparison(retained, tmp_path, monkeypatch, changed):
    root, previous, out, _ = retained
    compare = lab.compare

    def tamper(*args):
        metrics = compare(*args)
        if args[0] != out / "full/frames":
            return metrics
        assert metrics["protocol_passed"]
        target = tmp_path / changed
        if target.suffix == ".png":
            # Preserve decoded pixels so only a digest check detects the change.
            with Image.open(target) as image:
                pixels = image.copy()
            pixels.save(target, compress_level=0)
        else:
            with target.open("ab") as stream:
                stream.write(b" ")
        return metrics

    monkeypatch.setattr(lab, "compare", tamper)
    with pytest.raises((ValueError, RuntimeError), match="Changed artifact|Take changed"):
        regrade.run(root, previous, out)
    summary = read(out / "summary.json")
    assert summary["status"] == "error" and summary["failed_stage"] == "comparison"
    assert not summary.get("source_preserved")


@pytest.mark.parametrize(
    "failure,completed,ticks",
    [
        ("setup", [], 1),
        ("full", [], 2),
        ("replay", ["full"], 4),
        ("comparison", ["full", "replay"], 6),
    ],
)
def test_failure_charges_elapsed_work_once_and_preserves_summary(
    retained, monkeypatch, failure, completed, ticks
):
    root, previous, out, _ = retained
    clock = SimpleNamespace(wall=100, cpu=10)
    timer = SimpleNamespace(perf_counter=lambda: clock.wall)
    monkeypatch.setattr(regrade, "time", timer)
    monkeypatch.setattr(lab, "time", timer)
    monkeypatch.setattr(lab, "cpu", lambda: clock.cpu)
    launch = lab.launch
    compare = lab.compare

    def tick(stage):
        clock.wall += 5
        clock.cpu += 2
        if stage == failure:
            raise RuntimeError("interrupted")

    def timed_launch(command, log):
        tick("setup" if log.stem == "source" else log.stem)
        launch(command, log)

    def timed_compare(*args):
        if args[0] == out / "full/frames":
            tick("comparison")
        return compare(*args)

    monkeypatch.setattr(lab, "launch", timed_launch)
    monkeypatch.setattr(lab, "compare", timed_compare)
    with pytest.raises(RuntimeError, match="interrupted"):
        regrade.run(root, previous, out)
    summary = read(out / "summary.json")
    assert summary["status"] == "error" and summary["error"] == "RuntimeError"
    assert summary["failed_stage"] == failure
    assert summary["total_s"] == 5 * ticks and summary["cpu_s"] == 2 * ticks
    if failure != "setup":
        assert summary["setup_s"] == 5
    assert list(summary["stages"]) == completed
    for row in summary["stages"].values():
        assert row["wall_s"] == 10 and row["cpu_s"] == 4
    with pytest.raises(FileExistsError):
        regrade.run(root, previous, out)
    assert read(out / "summary.json") == summary
