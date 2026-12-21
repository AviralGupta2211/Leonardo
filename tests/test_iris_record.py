"""Exercise Aster evidence checks using synthetic receipts only."""

import json

import pytest

from experiments import iris_record, iris_run, window_record
from experiments.halo_run import digest, write
from experiments.lathe_record import read


@pytest.mark.parametrize(
    "full,failed",
    [
        (False, None),
        (True, None),
        (True, ("original", "interval")),
        (True, ("original", "fixed")),
        (True, ("edit", "interval")),
        (True, ("edit", "fixed")),
    ],
)
def test_cli_writes_complete_evidence_before_exit(tmp_path, monkeypatch, full, failed):
    expected = {}
    for name in ("original", "edit"):
        arms = [{"job": {"mode": "native"}}]
        for mode in ("interval", "fixed") if full else ("interval",):
            arm = {"job": {"mode": mode}}
            if full:
                passed = (name, mode) != failed
                arm["quality"] = {"passed": passed, "defects": [] if passed else ["min_ssim"]}
            else:
                arm["probes"] = []
            arms.append(arm)
        expected[name] = {"arms": arms}

    def shot(root, name, movie):
        assert root == tmp_path / name and movie == full
        return expected[name]

    monkeypatch.setattr(iris_record, "shot", shot)
    output = tmp_path / "report.json"
    args = [str(tmp_path), str(output)]
    if full:
        args.append("--full")
    status = iris_record.main(args)
    assert read(output) == expected
    assert status == int(failed is not None)


def build_stage(root, *, generator=None, changed_reopen=False, worker_s=2, audit_s=1):
    stage = root / "stage"
    stage.mkdir()
    (stage / "interval.blend").write_bytes(b"synthetic project")
    (stage / "recipe.json").write_bytes(iris_run.recipe("original"))
    job = iris_run.source("original")
    if generator:
        job["generators"][generator] = "0" * 64
    worker = {"job": job, "derived": digest(stage / "interval.blend")}
    write(stage / "job.json", {**job, "dest": str(stage)})
    write(stage / "worker.json", worker)
    reopen = {**worker, "derived": "1" * 64} if changed_reopen else worker
    write(stage / "reopen.json", reopen)
    write(
        stage / "result.json",
        {
            **worker,
            "worker_sha256": digest(stage / "worker.json"),
            "job_sha256": digest(stage / "job.json"),
            "audit_sha256": digest(stage / "reopen.json"),
            "worker": {"wall_s": worker_s},
            "audit": {"wall_s": audit_s},
            "wall_s": 3,
        },
    )
    return stage


@pytest.mark.parametrize("generator", ["iris_model.py", "iris_stage.py"])
def test_reject_stale_generator_even_with_consistent_receipts(tmp_path, generator):
    stage = build_stage(tmp_path, generator=generator)
    with pytest.raises(ValueError, match="Mismatched job"):
        iris_run.check(stage, "original")


def test_reject_different_reopened_project_even_with_matching_digest(tmp_path):
    stage = build_stage(tmp_path, changed_reopen=True)
    with pytest.raises(ValueError, match="Mismatched derived"):
        iris_run.check(stage, "original")


def test_reject_rewritten_reopen_receipt(tmp_path):
    stage = build_stage(tmp_path)
    iris_run.check(stage, "original")
    path = stage / "reopen.json"
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="Changed iris audit"):
        iris_run.check(stage, "original")


@pytest.mark.parametrize(
    "worker_s,audit_s,error",
    [
        (0, 1, "Inconsistent worker job or time"),
        (2, -1, "Invalid iris timing"),
        (2, 0, "Invalid iris timing"),
        (2, 1.1, "Invalid iris timing"),
    ],
)
def test_reject_impossible_build_timing(tmp_path, worker_s, audit_s, error):
    stage = build_stage(tmp_path, worker_s=worker_s, audit_s=audit_s)
    with pytest.raises(ValueError, match=error):
        iris_run.check(stage, "original")


@pytest.fixture
def film(tmp_path, monkeypatch):
    build_stage(tmp_path)
    for mode in ("native", "interval", "fixed"):
        folder = tmp_path / f"film-{mode}"
        folder.mkdir()
        write(folder / "result.json", {"job": {"mode": mode}, "settings": {"samples": 64}})
        if mode != "native":
            write(folder / "plan.json", {"bounds": [[0, 0, 16, 16]]})

    def audit(stage, folder, name, mode, movie):
        receipt = folder / "result.json"
        data = read(receipt)
        return {**data, "writes": []}, {
            "job": data["job"],
            "wall_s": 1,
            "receipt_sha256": digest(receipt),
        }

    monkeypatch.setattr(window_record, "audit", audit)
    monkeypatch.setattr(window_record, "compare", lambda *_: {"quality": {"passed": True}})
    return tmp_path


@pytest.mark.parametrize(
    "file,key,value,error",
    [
        ("result.json", "settings", {"samples": 32}, "Mismatched settings"),
        ("plan.json", "bounds", [[0, 0, 15, 16]], "Mismatched support"),
    ],
)
def test_reject_mismatched_arm(film, file, key, value, error):
    iris_record.shot(film, "original", True)
    path = film / "film-fixed" / file
    path.write_text(json.dumps({**read(path), key: value}))
    with pytest.raises(ValueError, match=error):
        iris_record.shot(film, "original", True)


@pytest.mark.parametrize("mode", ["native", "interval", "fixed", "stage"])
def test_reject_receipt_swap_during_last_comparison(film, monkeypatch, mode):
    def compare(native, candidate, movie):
        # Even the first comparison's receipts must remain intact through the last.
        if candidate.name == "film-fixed":
            if mode == "stage":
                path = film / "stage" / "result.json"
                path.write_text(json.dumps({**read(path), "wall_s": 4}))
            else:
                path = film / f"film-{mode}" / "result.json"
                other = candidate if mode == "native" else native
                path.write_bytes((other / "result.json").read_bytes())
        return {"quality": {"passed": True}}

    monkeypatch.setattr(window_record, "verified", lambda folder, data: folder)
    monkeypatch.setattr(window_record, "compare", compare)
    error = "Changed project" if mode == "stage" else "Changed arm receipt"
    with pytest.raises(ValueError, match=error):
        iris_record.shot(film, "original", True)
