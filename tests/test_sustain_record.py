"""Two tiny 96-frame pairs using Direct's synthetic reopened Forge projects."""

import json
from pathlib import Path

import pytest
import test_direct3 as fake
from test_cards_movie import report

from experiments import cards_movie, sustain_run
from experiments import sustain_record as record
from experiments.alloy_cycles import digest, write
from experiments.lathe_record import read


def replace(path, data):
    path.write_text(json.dumps(data))


def test_pinned_controls():
    shots = record.controls()
    assert set(shots) == {"original", "edit"}
    for row in shots.values():
        assert row["settings"]["use_persistent_data"]
        assert len(row["poses"]) == len(set(row["rgb_sha256"])) == 96


def failure(path, shot):
    path.mkdir(parents=True)
    log = path / "delivery.log"
    log.write_bytes(b"timeout")
    write(
        path / "clock.json",
        {
            "shot": shot,
            "attempt": 1,
            "status": "failed",
            "returncode": -9,
            "timeout_s": 10,
            "timed_out": True,
            "wall_s": 10.1,
            "log_sha256": digest(log),
            "receipt": None,
        },
    )


def synthesize(root, shot, route, frames, probe):
    fake.delivery(root, shot, route, frames)
    dest = root / "movie"
    log = dest / "cycles.log"
    log.write_text(
        "".join(
            f"Fra:{i} Mem:20 | Time:00:00.03 | Scene | Sample 0/8\n" for i in record.direct.FRAMES
        )
    )
    movie = read(dest / "result.json")
    movie["sink"]["probe"] = probe
    data = read(root / "delivery.json")
    clock = read(root / "clock.json")
    if route == "sustain":
        worker = read(dest / "worker.json")
        for obj in (worker, movie):
            obj.update(invocations=1, animation_s=5)
            for w in obj["writes"]:
                w["pose_source"] = "render_graph"
        replace(dest / "worker.json", worker)
        movie["worker_sha256"] = digest(dest / "worker.json")
        data.update(kernels=sustain_run.recipe(), cycles_log=digest(log))
        (root / "delivery.log").touch()
        clock.update(
            shot=shot,
            attempt=int(root.name),
            status="success",
            returncode=0,
            timed_out=False,
            timeout_s=600,
            log_sha256=digest(root / "delivery.log"),
        )
    else:
        clock["wall_s"] = 20
    replace(dest / "result.json", movie)
    data["movie_receipt"] = digest(dest / "result.json")
    replace(root / "delivery.json", data)
    clock["receipt"] = digest(root / "delivery.json")
    replace(root / "clock.json", clock)
    if route == "direct3":
        row, _, _ = record.direct.inspect(root, shot, {}, fake.settings())
        return {
            **row,
            "job": movie["job"],
            "settings": fake.settings(),
            "poses": [w["pose"] for w in movie["writes"]],
        }


@pytest.fixture
def pairs(tmp_path, monkeypatch):
    monkeypatch.setattr(record.direct.rapidbuild.forge, "inspect", lambda _: {"passed": True})
    monkeypatch.setattr(record.direct.rapidbuild.forge, "certify", lambda _: {"passed": True})
    monkeypatch.setattr(record.direct, "SIZE", fake.SIZE)
    probe = report()
    probe["streams"][0].update(width=fake.SIZE[0], height=fake.SIZE[1])
    metadata = cards_movie._validate_probe(probe, fake.SIZE)
    base, series = tmp_path / "direct3", tmp_path / "series"
    controls, decoded = {}, {}
    for shot in sustain_run.SHOTS:
        if shot == "edit":
            failure(series / shot / "0001", shot)
        for route, root in (
            ("direct3", base / f"direct3-{shot}"),
            ("sustain", series / shot / ("0002" if shot == "edit" else "0001")),
        ):
            frames = [fake.pixels(i) for i in record.direct.FRAMES]
            decoded[root / "movie/movie.mp4"] = frames
            row = synthesize(root, shot, route, frames, metadata)
            if route == "direct3":
                controls[shot] = row

    def bounded(command, stdout):
        if command[0] == "ffprobe":
            stdout.write(json.dumps(probe).encode())
        else:
            path = Path(command[command.index("-i") + 1])
            stdout.write(b"".join(decoded[path]))

    monkeypatch.setattr(record, "bounded", bounded)
    monkeypatch.setattr(record, "controls", lambda: controls)
    return base, series, decoded


def test_charge_retries_preserve_continuous_clock(pairs):
    base, series, _ = pairs
    data = record.study(base, series)
    assert not data["delivery_qualified"] and data["offline_s"] > 0
    original, edit = (data["shots"][s] for s in sustain_run.SHOTS)
    assert original["baseline"] == {"route": "sustain", "wall_s": 16}
    assert original["quality"]["passed"] and original["max_rgb_code_error"] == 0
    assert original["diagnostics"]["to_sample_zero_s"] == [0.03] * 96
    assert original["control"]["forge"]["wall_s"] == 2.5
    assert sum(original["phase_saved_s"].values()) == original["saved_s"]
    assert original["mean_to_sample_zero_saved_s"] == 0
    assert edit["speedup"] == 20 / 16 and edit["charged_wall_s"] == 26.1
    assert edit["baseline"] == {"route": "direct3", "wall_s": 20}
    assert edit["attempts"][0]["timed_out"] and edit["charged_speedup"] < 1


@pytest.mark.parametrize("control", [False, True])
def test_bad_independent_decode(pairs, control):
    base, series, decoded = pairs
    path = base / "direct3-original" if control else series / "original/0001"
    decoded[path / "movie/movie.mp4"][47] = fake.pixels(255)
    with pytest.raises(ValueError, match="Changed decoded RGB"):
        record.study(base, series)


def test_numerical_failure_cannot_win(pairs, tmp_path):
    base, _series, decoded = pairs
    root = tmp_path / "replacement" / "original/0001"
    frames = [fake.pixels(i) for i in record.direct.FRAMES]
    frames[47] = fake.pixels(255)
    decoded[root / "movie/movie.mp4"] = frames
    probe = read(base / "direct3-original/movie/result.json")["sink"]["probe"]
    synthesize(root, "original", "sustain", frames, probe)
    result = record.compare(base, root.parents[1], "original", record.controls()["original"])
    assert result["quality"]["min_block_frame"] == 48 and result["max_rgb_code_error"] == 207
    assert result["status"] == "numerical_failure" and result["baseline"]["route"] == "direct3"


def test_failed_only_and_freshness(pairs, tmp_path):
    base, _, _ = pairs
    series, output = tmp_path / "failed", tmp_path / "report.json"
    for shot in sustain_run.SHOTS:
        failure(series / shot / "0001", shot)
    args = list(map(str, (base, series, output)))
    assert record.main(args) == 1
    assert read(output)["shots"]["edit"]["baseline"]["route"] == "direct3"
    with pytest.raises(FileExistsError):
        record.main(args)


def test_reject_changes_while_scoring(pairs, monkeypatch):
    base, series, _ = pairs
    score = record.direct.score

    def replace_after(*args):
        result = score(*args)
        (series / "original/0001/movie/worker.json").write_bytes(b"{}")
        return result

    monkeypatch.setattr(record.direct, "score", replace_after)
    with pytest.raises(ValueError, match="Changed worker"):
        record.study(base, series)


@pytest.mark.parametrize("field", ["pose", "sampling_pattern", "invocations"])
def test_reject_rebound_worker_drift(pairs, field):
    base, series, _ = pairs
    root = series / "original/0001"
    dest = root / "movie"
    worker, movie = read(dest / "worker.json"), read(dest / "result.json")
    for data in (worker, movie):
        if field == "pose":
            # Still inside the analytic float32 tolerance. Direct has exact measured poses.
            data["writes"][42]["pose"]["angle"] += 1e-7
        elif field == "sampling_pattern":
            data["settings"][field] = "OTHER"
        else:
            data[field] = 96
    replace(dest / "worker.json", worker)
    movie["worker_sha256"] = digest(dest / "worker.json")
    replace(dest / "result.json", movie)
    delivery = read(root / "delivery.json")
    delivery["movie_receipt"] = digest(dest / "result.json")
    replace(root / "delivery.json", delivery)
    clock = read(root / "clock.json")
    clock["receipt"] = digest(root / "delivery.json")
    replace(root / "clock.json", clock)
    with pytest.raises(ValueError, match="Mismatched (poses|settings|invocations)"):
        record.compare(base, series, "original", record.controls()["original"])
