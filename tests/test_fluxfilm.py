"""CPU only. Synthetic RGB, worker clocks and retry receipts."""

from hashlib import sha256

import pytest

from experiments import fluxfilm_record as record
from experiments import fluxfilm_run as run
from experiments import stream_record
from experiments.alloy_cycles import digest, write
from experiments.lathe_record import read


def attempt(folder, index, status, shot="edit"):
    root = folder / str(index)
    root.mkdir()
    log = root / "delivery.log"
    log.write_text("synthetic")
    if not status:
        write(root / "delivery.json", {"test": True})
    write(
        root / "clock.json",
        {
            "shot": shot,
            "attempt": index,
            "exit": status,
            "log": digest(log),
            "wall_s": 10 * index,
            "cpu_s": 5,
            "peak_rss_bytes": 100,
            "receipt": None if status else digest(root / "delivery.json"),
        },
    )
    return root


def test_retry_accounting_and_overlapping_clocks(tmp_path):
    attempt(tmp_path, 1, 2)
    root = attempt(tmp_path, 2, 0)
    clocks = run.attempts(tmp_path, "edit")
    delivery = {
        "route": "fluxfilm",
        "solve_s": 1,
        "build_s": 5,
        "shader_s": 1,
        "render_archive_s": 11,
        "readback_s": 1,
    }
    build = {
        "timing": {
            **dict.fromkeys(("stage_s", "audit_s", "inspect_s", "certify_s", "extract_s"), 0.9),
            "wall_s": 5,
        }
    }
    rows = [
        {
            "index": i,
            "device": "test",
            "pose_s": 0.01,
            "gpu_s": 0.04,
            "setup_s": 0.1,
            "wall_s": 0.06,
        }
        for i in record.FRAMES
    ]
    movie = {
        "prep_s": 1,
        "wall_s": 11,
        "worker": {"wall_s": 7, "rows": rows},
        "sink": {"wall_s": 10, "encode_s": 8, "verify_s": 2},
    }
    result = record.timing(clocks, delivery, build, movie, 120)
    assert result["direct_over_net"] == 4
    assert result["retry_cost_s"] == 10 and result["end_to_end_s"] == 30
    assert result["diagnostics"]["gpu_s"] == pytest.approx(96 * 0.04)
    for shader in (0, 4, float("nan")):
        with pytest.raises(ValueError):
            record.timing(clocks, {**delivery, "shader_s": shader}, build, movie, 120)
    rows[47]["index"] = 47
    with pytest.raises(ValueError):
        record.timing(clocks, delivery, build, movie, 120)
    (root / "delivery.json").write_text("{}")
    with pytest.raises(ValueError, match="receipt"):
        run.attempts(tmp_path, "edit")


def test_no_selection_or_retry_gaps(tmp_path):
    attempt(tmp_path, 1, 0)
    attempt(tmp_path, 3, 0)
    with pytest.raises(ValueError, match="Noncontiguous"):
        run.attempts(tmp_path, "edit")
    attempt(tmp_path, 2, 1)
    with pytest.raises(ValueError, match="Retried successful"):
        run.attempts(tmp_path, "edit")


def test_decoded_timeline_and_local_defect(tmp_path, monkeypatch):
    assert record.FRAMES == list(range(1, 97)) and record.SIZE == (1920, 1080)
    monkeypatch.setattr(record.window_record, "SIZE", (64, 64))
    monkeypatch.setattr(record.direct3_record, "SIZE", (64, 64))
    reference = [bytes([i]) * (64 * 64 * 3) for i in record.FRAMES]
    altered = reference.copy()
    altered[47] = b"\xff" * 48 + altered[47][48:]
    movies = {}

    def movie(name, pixels):
        path = tmp_path / name
        path.mkdir()
        mp4 = path / "movie.mp4"
        mp4.write_bytes(name.encode())
        movies[mp4] = pixels
        hashes = [sha256(rgb).hexdigest() for rgb in pixels]
        return path, {
            "movie_sha256": digest(mp4),
            "rgb_sha256": hashes,
            "decoded_rgb_sha256": hashes.copy(),
        }

    monkeypatch.setattr(stream_record, "decode", lambda path, sink: iter(movies[path]))
    a, b = movie("direct", reference), movie("net", altered)
    result = record.direct3_record.score(record.decoded(*a), record.decoded(*b))
    q = result["quality"]
    assert not q["passed"] and q["failed_local_frames"] == 1
    assert q["min_block_frame"] == 48 and "min_block_ssim" in q["defects"]
    assert q["thresholds"]["min_ssim"] == 0.92
    assert [r["frame"] for r in q["frame_metrics"] if r["temporal_mae"]] == [48, 49]
    assert len(result["pixel_identical_frames"]) == 95
    altered.reverse()
    with pytest.raises(ValueError, match="Changed decoded"):
        list(record.decoded(*b))
    altered.reverse()
    altered.pop()
    with pytest.raises(ValueError):
        list(record.decoded(*b))
    b[1]["rgb_sha256"][0] = b[1]["rgb_sha256"][1]
    with pytest.raises(ValueError, match="repeated"):
        record.decoded(*b)


def test_fresh_net_delivery(tmp_path, monkeypatch):
    worker = tmp_path / run.WORKER / "relay"
    worker.parent.mkdir(parents=True)
    worker.write_bytes(b"fusion")
    info = {"sha256": {"relay": digest(worker)}}
    monkeypatch.setattr(run, "program", lambda archive: (b"net", info))

    def build(root, shot, payload, preset, blender, export):
        assert preset == "hero" and export and payload == run.dispatch_run.plan(shot)[1]
        (root / "design").mkdir()
        project = root / f"design/{shot}.blend"
        project.write_bytes(payload)
        result = {"sha256": {f"design/{shot}.blend": digest(project)}}
        write(root / f"design/{shot}-receipt.json", result)
        return result

    def render(root, shot, finish, shader, dest, **settings):
        assert shader.read_bytes() == b"net" and digest(root / "relay") == digest(worker)
        assert settings == {"samples": 2, "mode": 1, "iterations": 2, "seed": 37}
        dest.mkdir()
        (dest / "movie.mp4").write_bytes(shot.encode())
        hashes = [sha256(bytes([i])).hexdigest() for i in record.FRAMES]
        result = {
            "project": digest(root / f"design/{shot}.blend"),
            **settings,
            "sink": {
                "movie_sha256": digest(dest / "movie.mp4"),
                "rgb_sha256": hashes,
                "decoded_rgb_sha256": hashes,
            },
        }
        write(dest / "result.json", result)
        return result

    monkeypatch.setattr(run.rapidbuild, "build", build)
    monkeypatch.setattr(run.duet, "render", render)
    for shot in ("original", "edit"):
        root = tmp_path / shot
        root.mkdir()
        run.deliver(tmp_path, root, shot, None)
        d = read(root / "delivery.json")
        assert d["movie_receipt"] == digest(root / "movie/result.json")
        assert d["shot"] == shot and d["shader_s"] > 0
    with pytest.raises(ValueError, match="Inside input"):
        run.protect(tmp_path, worker.parent / "run")


def test_program_requires_actual_net(tmp_path, monkeypatch):
    from experiments import alloy_transfer

    table = alloy_transfer.source([0.5] * alloy_transfer.SIZE).encode()
    net = run.lumen4_shader.source(table, "net")
    lut = tmp_path / "finish/agx.png"
    lut.parent.mkdir()
    lut.write_bytes(b"synthetic")
    info = {"sha256": {"relay": "test"}}
    code = {run.SHADER: sha256(net).hexdigest(), "relay": "test", "agx.png": digest(lut)}
    study = {
        "build": info,
        "seed": 37,
        "size": [1920, 1080],
        "settings": {"rapid": [2, 1]},
        "results": [
            {"name": f"rapid-{shot}-net", "profile_index": 2, "code": code}
            for shot in ("original", "edit")
        ],
    }
    monkeypatch.setattr(run, "read_hashed", lambda path: (study, run.LUMEN))
    monkeypatch.setattr(run.fusion_record, "verify_build", lambda *args: info)
    monkeypatch.setattr(run, "build", lambda path: table)
    assert run.program(tmp_path) == (net, info)
    code[run.SHADER] = sha256(run.lumen4_shader.source(table, "identity")).hexdigest()
    with pytest.raises(ValueError, match="fusion-net"):
        run.program(tmp_path)


def test_retry_skips_successful_shot(tmp_path, monkeypatch):
    dest = tmp_path / "run"
    calls = []

    def timed(archive, dest, shot, blender, index):
        calls.append((shot, index))
        folder = dest / shot
        status = int(shot == "edit" and index == 1)
        attempt(folder, index, status, shot)
        if status:
            raise ValueError("failed child")

    monkeypatch.setattr(run, "timed", timed)
    args = [str(tmp_path), str(dest)]
    with pytest.raises(ValueError, match="failed child"):
        run.main([*args, "--capture"])
    with pytest.raises(FileExistsError):
        run.main([*args, "--capture"])
    run.main([*args, "--retry"])
    assert calls == [("original", 1), ("edit", 1), ("edit", 2)]


def test_report_keeps_failed_edit_and_charges_both(tmp_path, monkeypatch):
    dest = tmp_path / "capture"
    output = tmp_path / "report.json"
    (dest / "original").mkdir(parents=True)
    with pytest.raises(ValueError, match="campaign"):
        record.study(tmp_path, dest)
    (dest / "edit").mkdir()
    monkeypatch.setattr(run, "program", lambda archive: (b"net", {}))
    monkeypatch.setattr(record, "controls", lambda archive: dict.fromkeys(run.SHOTS))

    def inspect(archive, folder, shot, *args):
        return {
            "project": shot,
            "device": "test",
            "direct_s": 120,
            "end_to_end_s": 10 if shot == "original" else 20,
            "quality": {
                "passed": shot == "original",
                "defects": [] if shot == "original" else ["min_block_ssim"],
            },
        }

    monkeypatch.setattr(record, "inspect", inspect)
    args = [str(tmp_path), str(dest), str(output)]
    assert record.main(args) == 1
    result = read(output)
    assert not result["numerical_pass"] and not result["delivery_qualified"]
    assert result["pair"] == {"end_to_end_s": 30, "direct_s": 240, "direct_over_net": 8}
    with pytest.raises(ValueError, match="fresh report"):
        record.main(args)
