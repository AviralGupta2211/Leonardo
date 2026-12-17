"""Exercise the study on synthetic take records and two-frame pixel fixtures."""

import json
from dataclasses import asdict

import pytest
from PIL import Image

from experiments import study
from leonardo.studio.language import interpret
from leonardo.studio.runtime import Settings, read, sha, write

OPTIONS = {"width": 256, "frames": 2, "device": "CPU"}
REFERENCE = study.REFERENCE
BRIEF = {"mug": "A mug in moving daylight"}


def stub_run(out, brief, *, samples, repairs, status="technical_pass", **settings):
    record = {"status": status, "wall_s": {4: 3, 8: 5, REFERENCE: 10}[samples]}
    if status == "error":
        return record

    cfg = Settings(samples=samples, **settings)
    record["settings"] = asdict(cfg)
    take = out / ("take-01" if repairs and samples == 4 else "take-00")
    frames = take / "frames"
    frames.mkdir(parents=True)
    write(out / "report.json", {"plan": interpret(brief), "selected": take.name})
    write(take / "settings.json", asdict(cfg))
    write(
        take / "render.json",
        {
            "engine": "CYCLES",
            "version": "4.5",
            "device": cfg.device,
            "assets": {},
            "samples": samples,
        },
    )
    write(
        take / "geometry.json",
        {
            "passed": True,
            "resolution": [cfg.width, cfg.width * 9 // 16],
            "frame_end": cfg.frames,
            "engine": "CYCLES",
            "version": "4.5",
            "render_samples": samples,
        },
    )
    # Only the cheapest hybrid take exceeds the comparison limits.
    offset = 30 if samples == 4 and cfg.assets == "hybrid" else int(samples != REFERENCE)
    for i in range(1, cfg.frames + 1):
        level = 100 + i + offset
        image = Image.new("RGB", (cfg.width, cfg.width * 9 // 16), (level,) * 3)
        image.save(frames / f"frame_{i:04d}.png")
    return record


@pytest.mark.parametrize(
    "overrides,reason",
    [
        ({"briefs": dict(BRIEF, copy=BRIEF["mug"])}, "distinct briefs"),
        ({"briefs": {"../mug": "A mug"}}, "simple identifiers"),
        ({"candidates": (4, 4)}, "unique candidates"),
        ({"candidates": (REFERENCE,)}, "below the reference"),
        ({"candidates": (True,)}, "unique candidates"),
        ({"assets": ("hybrid", "hybrid")}, "Invalid asset modes"),
    ],
)
def test_invalid_panel_rejected_before_creating_output(tmp_path, overrides, reason):
    out = tmp_path / "invalid"
    inputs = {"briefs": BRIEF, **OPTIONS, **overrides}
    with pytest.raises(ValueError, match=reason):
        study.experiment(out, run=stub_run, **inputs)
    assert not out.exists()


def test_failed_candidates_keep_costs_and_only_available_frames_are_compared(tmp_path):
    def run(out, brief, *, samples, **kwargs):
        status = {4: "error", 8: "unresolved", REFERENCE: "technical_pass"}[samples]
        return stub_run(out, brief, samples=samples, status=status, **kwargs)

    out = tmp_path / "pilot"
    report = study.experiment(out, BRIEF, assets=("procedural",), run=run, **OPTIONS)
    assert report == read(out / "summary.json")
    assert report["input_sha256"] == sha(out / "inputs.json")
    assert report["completed"] == 1 and report["unsupported"] == 0
    [job] = report["jobs"]
    assert job == read(out / "mug-procedural.json")
    assert job["status"] == "measured" and job["matched_quality"] == "inconclusive"
    attempts = {a["samples"]: a for a in job["attempts"]}
    assert sorted(attempts) == [4, 8, REFERENCE]
    assert attempts[4]["run"] == {"status": "error", "wall_s": 3}
    assert attempts[8]["run"] == {
        "status": "unresolved",
        "wall_s": 5,
        "settings": asdict(Settings(**OPTIONS, assets="procedural", samples=8)),
    }
    assert attempts[8]["metrics"]["passed"]
    assert "comparison_s" not in attempts[4] and "metrics" not in attempts[4]
    assert "metrics" not in attempts[REFERENCE]
    for attempt in job["attempts"]:
        assert read(out / f"{attempt['folder']}.json")["run"] == attempt["run"]
    [context] = study.train(report)["model"]["diagnostics"]["contexts"]
    assert {o["samples"] for o in context["options"] if "failed" in o["rejected"]} == {4, 8}


@pytest.mark.parametrize("failure", ["error", "unresolved"])
def test_failed_reference_retains_candidate_and_blocks_training(tmp_path, failure):
    def run(out, brief, *, samples, **kwargs):
        status = failure if samples == REFERENCE else "technical_pass"
        return stub_run(out, brief, samples=samples, status=status, **kwargs)

    report = study.experiment(
        tmp_path / "pilot", BRIEF, assets=("hybrid",), candidates=(8,), run=run, **OPTIONS
    )
    [job] = report["jobs"]
    assert report["completed"] == 1 and job["status"] == "reference_failed"
    attempts = {a["samples"]: a for a in job["attempts"]}
    expected = {"status": failure, "wall_s": 10}
    if failure == "unresolved":
        expected["settings"] = asdict(Settings(**OPTIONS, assets="hybrid", samples=REFERENCE))
    assert attempts[REFERENCE]["run"] == expected
    assert attempts[8]["run"]["status"] == "technical_pass"
    assert ("metrics" in attempts[8]) == (failure == "unresolved")
    assert "comparison_error" not in attempts[8]
    with pytest.raises(ValueError, match="Incomplete reference panel"):
        study.train(report)


def test_unsupported_brief_recorded_per_mode_without_running_it(tmp_path):
    out = tmp_path / "mixed"

    def run(folder, brief, **kwargs):
        assert brief == BRIEF["mug"]
        return stub_run(folder, brief, **kwargs)

    report = study.experiment(out, dict(BRIEF, ship="A spaceship"), run=run, **OPTIONS)
    assert report["unsupported"] == 2 and report["completed"] == 6
    unsupported = [j for j in report["jobs"] if j["scene"] == "ship"]
    assert {j["assets"] for j in unsupported} == set(study.MODES)
    for job in unsupported:
        assert job == read(out / f"ship-{job['assets']}.json")
        assert job["status"] == "unsupported" and job["reason"]
        assert job["attempts"] == []
    with pytest.raises(ValueError, match="Incomplete reference panel"):
        study.train(report)


@pytest.fixture
def selection(tmp_path):
    out = tmp_path / "training"
    report = study.experiment(out, study.TRAINING, run=stub_run, **OPTIONS)
    assert read(out / "inputs.json")["type"] == "pilot"
    assert report["completed"] == 18
    return study.train(read(out / "summary.json"))


def test_training_uses_metrics_and_held_out_wall_times(selection):
    cv = selection["cross_validation"]
    assert cv["scenes"] == 3 and cv["non_reference"] == 6
    assert cv["reference_wall_s"] == 60 and cv["selected_wall_s"] == 24
    assert cv["speedup"] == pytest.approx(2.5)
    assert {(d["scene"], d["assets"], d["samples"]) for d in cv["decisions"]} == {
        (scene, mode, samples)
        for scene in study.TRAINING
        for mode, samples in [("procedural", 4), ("hybrid", 8)]
    }


def test_evaluation_runs_only_preselected_pair_per_mode_even_on_failure(tmp_path, selection):
    calls = []

    def run(folder, brief, *, samples, **kwargs):
        calls.append((brief, kwargs["assets"], samples))
        status = "error" if samples == 8 else "technical_pass"
        return stub_run(folder, brief, samples=samples, status=status, **kwargs)

    out = tmp_path / "evaluation"
    briefs = dict(BRIEF, still="A mug")
    model = selection["model"]
    report = study.experiment(out, briefs, model=model, run=run, **OPTIONS)
    manifest = read(out / "inputs.json")
    assert manifest["type"] == "evaluation" and manifest["model"] == model
    expected = [(brief, mode, REFERENCE) for brief in briefs.values() for mode in study.MODES]
    expected.extend([(briefs["mug"], "procedural", 4), (briefs["mug"], "hybrid", 8)])
    assert sorted(calls) == sorted(expected)
    assert [
        a["attempts"][0]["samples"] == REFERENCE for a in report["jobs"] if a["scene"] == "mug"
    ] == [True, False]
    jobs = {(j["scene"], j["assets"]): j for j in report["jobs"]}
    assert report["completed"] == 5
    for mode in study.MODES:
        assert jobs["mug", mode]["status"] == "measured"
        assert jobs["still", mode]["status"] == "reference_only"
    [candidate] = [a for a in jobs["mug", "procedural"]["attempts"] if a["samples"] == 4]
    assert candidate["metrics"]["passed"]
    assert candidate["metrics"]["reference_p95"] < candidate["metrics"]["p95"]
    assert all(job["matched_quality"] == "inconclusive" for job in jobs.values())
    with pytest.raises(ValueError, match="Incomplete reference panel"):
        study.train(report)


def test_unregistered_prediction_rejected_before_any_take(tmp_path, selection):
    def unexpected_run(*args, **kwargs):
        pytest.fail("An unregistered schedule must not start a take")

    with pytest.raises(ValueError, match="Unregistered schedule"):
        study.experiment(
            tmp_path / "evaluation",
            BRIEF,
            assets=("hybrid",),
            candidates=(4,),
            model=selection["model"],
            run=unexpected_run,
            **OPTIONS,
        )


@pytest.mark.parametrize(
    "source,field,value",
    [
        ("plan", "seed", 42),
        ("settings", "ev", 1),
        ("settings", "reuse", True),
        ("settings", "framing", 1.1),
        ("render", "engine", "OTHER"),
        ("render", "samples", 12),
        ("geometry", "render_samples", 12),
        ("render", "version", "4.6"),
        ("render", "device", "METAL"),
        ("render", "assets", {"wood.jpg": "different"}),
    ],
)
def test_mismatched_pair_keeps_both_runs_but_cannot_supply_metrics(tmp_path, source, field, value):
    def run(folder, brief, *, samples, **kwargs):
        record = stub_run(folder, brief, samples=samples, **kwargs)
        if samples == 4 and brief == BRIEF["mug"]:
            path = folder / "report.json"
            report = read(path)
            if source == "plan":
                report["plan"][field] = value
                path.write_text(json.dumps(report))
            else:
                path = folder / report["selected"] / f"{source}.json"
                path.write_text(json.dumps({**read(path), field: value}))
        return record

    out = tmp_path / "pilot"
    # Give the cheaper candidate enough support to win if the mismatch is ignored.
    briefs = dict(BRIEF, bowl="A bowl in moving daylight")
    report = study.experiment(out, briefs, assets=("procedural",), repairs=1, run=run, **OPTIONS)
    [job] = [j for j in report["jobs"] if j["scene"] == "mug"]
    attempts = {a["samples"]: a for a in job["attempts"]}
    assert report["completed"] == 6 and job["matched_quality"] == "inconclusive"
    assert attempts[4]["comparison_error"] == "ValueError" and "metrics" not in attempts[4]
    assert attempts[8]["metrics"]["passed"]
    [context] = study.train(read(out / "summary.json"))["model"]["diagnostics"]["contexts"]
    assert context["selected"] == 8
    [cheapest] = [o for o in context["options"] if o["samples"] == 4]
    assert cheapest["issues_by_scene"] == {"mug": ["invalid_metrics"]}
    with pytest.raises(ValueError, match="Mismatched"):
        study.compare_runs(
            out / attempts[REFERENCE]["folder"],
            out / attempts[4]["folder"],
            OPTIONS["frames"],
            OPTIONS["width"],
        )


def test_evaluation_must_never_be_training_data(tmp_path):
    report = study.experiment(tmp_path / "eval", BRIEF, evaluation=True, run=stub_run, **OPTIONS)
    with pytest.raises(ValueError, match="development pilots"):
        study.train(report)


def test_scan_comparison_controls_samples_and_orders_arms(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for root in (a, b):
        stub_run(root, "A mug", samples=8, repairs=0, **OPTIONS)
    path = b / "take-00/settings.json"
    cfg = read(path)
    cfg["reuse"] = True
    path.write_text(json.dumps(cfg))
    record = b / "take-00/render.json"
    record.write_text(json.dumps({**read(record), "sensor": {"width": 296}}))
    assert study.compare_runs(a, b, 2, 256, variable="reuse")["protocol_passed"]
    for first, second, variable in [(a, b, "samples"), (b, a, "reuse"), (a, b, "device")]:
        with pytest.raises(ValueError):
            study.compare_runs(first, second, 2, 256, variable=variable)
    cfg["samples"] = 4
    path.write_text(json.dumps(cfg))
    with pytest.raises(ValueError):
        study.compare_runs(a, b, 2, 256, variable="reuse")


def test_block_failure_cannot_train_sample_selector(tmp_path):
    report = study.experiment(tmp_path / "pilot", study.TRAINING, run=stub_run, **OPTIONS)
    for job in report["jobs"]:
        for item in job["attempts"]:
            if "metrics" in item:
                item["metrics"]["protocol_passed"] = False
    assert study.train(report)["cross_validation"]["non_reference"] == 0


def test_train_requires_physics_for_every_kinetic_attempt(tmp_path):
    report = study.experiment(tmp_path / "pilot", study.TRAINING, run=stub_run, **OPTIONS)
    for job in report["jobs"]:
        job["family"] = "kinetic"
        for row in job["attempts"]:
            row["run"]["physics"] = {"status": "pass" if row["samples"] == 12 else "inconclusive"}
    assert study.train(report)["cross_validation"]["speedup"] is None


def test_actual_trials_cannot_be_relabelled(tmp_path):
    def wrong(folder, brief, *, samples, **opts):
        return stub_run(folder, brief, samples=8 if samples == 4 else samples, **opts)

    report = study.experiment(
        tmp_path / "pilot", study.TRAINING, run=wrong, candidates=(4,), **OPTIONS
    )
    assert study.train(report)["cross_validation"]["speedup"] is None
    for job in report["jobs"]:
        missing = next(a for a in job["attempts"] if a["samples"] == 4)
        assert missing["run"]["status"] == "error"
    report["jobs"][0]["attempts"][0]["run"]["status"] = "technical_pass"
    report["jobs"][0]["attempts"][0]["observed_samples"] = 9
    with pytest.raises(ValueError, match="Unverified"):
        study.train(report)
