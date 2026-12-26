"""Exercise the #184 plan, dispatch and receipt checks without a native worker."""

import json
from dataclasses import replace

import pytest

from experiments import alloy_transfer, fusion_shader, phase_shader, recon_iv_filter, strata_shader
from experiments import phase_sampler_run as run
from experiments import recon_iv_run as base
from experiments.halo_run import digest

POLICIES = ("original", "joint", "separated", "pixel", "quarter")
SOURCES = (("hero", "original"), ("hero", "edit"), ("fill", "edit"))
FRAMES = [1, 47, 48, 49, 58, 59, 68, 69, 96]


def test_arm_meanings_and_reversed_ten_arm_schedule():
    expected = {}
    for policy in POLICIES:
        high, fast = ("default", "fast") if policy == "original" else (policy, policy + "-fast")
        expected[high], expected[fast] = (policy, 6), (policy, 4)
    assert list(run.ARMS) == list(expected)
    assert run.POLICY == {a: p for a, (p, _) in expected.items()}
    jobs = list(run.panel())
    assert len(jobs) == len({t.tag for _, t in jobs}) == 60
    for i, ((arm, first), (other, last)) in enumerate(zip(jobs[:30], jobs[30:][::-1], strict=True)):
        assert arm == other == list(expected)[i // 3]
        policy, quality = expected[arm]
        assert run.ARMS[arm] == (quality, 0)
        scene, name = SOURCES[(i // 3 + i % 3) % 3]
        tag = f"phase-{scene}-{name}-37-{arm}"
        assert first == run.Trial(
            tag, quality, 0, scene, name, selected=",".join(map(str, FRAMES)), policy=policy
        )
        assert last == replace(first, tag=tag.replace("-37-", "-271-"), seed=271)


@pytest.mark.parametrize(
    "change",
    [
        {"policy": "camera"},
        {"policy": "light"},
        {"policy": []},
        {"samples": 8},
        {"height": 360},
        {"quality": 5},
        {"variant": 1},
        {"seed": 38},
        {"capture": True},
        {"selected": "1,48,96"},
        {"scene": "fill", "name": "original"},
    ],
)
def test_reject_out_of_panel_settings(change):
    with pytest.raises(ValueError):
        replace(next(run.panel())[1], **change)


@pytest.fixture
def lab(tmp_path, monkeypatch):
    build = tmp_path / "native"
    build.mkdir()
    source = fusion_shader.source(alloy_transfer.source([0.375] * alloy_transfer.SIZE).encode())
    (build / "fusion.metal").write_bytes(source)
    monkeypatch.setattr(strata_shader, "FUSION", digest(build / "fusion.metal"))
    (build / "reconstruct.metal").write_bytes(source + b"\n" + recon_iv_filter.source())

    def setup(root, finish, scene, name):
        assert root.resolve() == build and (scene, name) in SOURCES
        code = {"relay": "worker", "reconstruct.metal": digest(root / "reconstruct.metal")}
        return {}, {"scene": scene, "name": name, "code": code}

    monkeypatch.setattr(base, "setup", setup)
    return build, tmp_path / "finish", tmp_path / "study"


def test_capture_prepares_all_policies_and_never_reuses_parent(lab, monkeypatch):
    build, finish, parent = lab
    calls = []
    monkeypatch.setattr(run.Trial, "run", lambda t, p, f: calls.append((t, p, f)))
    run.capture(*lab)
    assert calls == [(t, parent, finish) for _, t in run.panel()]
    source = (build / "fusion.metal").read_bytes()
    for policy in POLICIES:
        path = parent / "programs" / policy / "reconstruct.metal"
        assert (
            path.read_bytes()
            == phase_shader.source(source, policy) + b"\n" + recon_iv_filter.source()
        )
    assert run.program(parent, "original") == (build / "reconstruct.metal").read_bytes()
    with pytest.raises(FileExistsError):
        run.capture(*lab)
    monkeypatch.setattr(run, "prepare", lambda *_: [t for _, t in run.panel()][:-1])
    with pytest.raises(ValueError, match="Wrong phase panel"):
        run.capture(*lab)
    assert len(calls) == 60


def test_capture_requires_worker_hook_before_preparation(lab, monkeypatch):
    monkeypatch.delattr(base.Trial, "_program")
    with pytest.raises(ValueError, match="worker hook"):
        run.capture(*lab)
    assert not lab[2].exists()


def test_selected_shader_dispatch_replay_and_corruption(lab, monkeypatch):
    _, finish, parent = lab
    jobs = run.prepare(*lab)
    trial = next(t for t in jobs if t.policy == "pixel" and t.quality == 4 and t.seed == 271)
    shader = parent / "programs/pixel/reconstruct.metal"
    packed = []
    monkeypatch.setattr(base, "pack", lambda *a: packed.append(a[3:]))
    monkeypatch.setattr(base, "perf_counter", iter([0, 1, 21]).__next__)
    monkeypatch.setattr(base.relay_run, "append_lut", lambda *_: None)

    def render(command, inp, log, folder, size, selected):
        assert command == [parent / "build" / trial.scene / "relay", shader, "4", "0"]
        assert size == (1920, 1080) and selected == FRAMES
        writes = []
        for index, frame in enumerate(selected, 1):
            w = base.relay_run.save_frame(folder, frame, (1, 1), bytes([frame] * 3))
            w["worker"] = {
                "device": "fixture",
                "quality": 4,
                "variant": 0,
                "index": index,
                "setup_s": 0.5,
                "pose_s": 0.1,
                "wall_s": 2,
                "gpu_s": 1.5,
                "trace_s": 1,
                "reconstruction_span_s": 0.25,
                "display_s": 0.25,
                "reduce_s": 0,
                "resolve_s": 0,
            }
            writes.append(w)
        return writes, {"cpu_s": 7, "wall_s": 19, "peak_rss_bytes": 1024}

    monkeypatch.setattr(base.relay_run, "render", render)
    result = trial.run(parent, finish)
    assert packed == [(1920, 1080, FRAMES, 4, 2, 271)]
    assert trial.receipt(parent, finish) == result
    assert result["schema"] == "phase-sampler/1" and result["policy"] == "pixel"
    assert result["code"] == {"relay": "worker", "reconstruct.metal": digest(shader)}
    folder = parent / trial.tag
    record = folder / "result.json"
    for target, key, bad in (
        (result, "policy", "quarter"),
        (result["code"], "reconstruct.metal", digest(parent / "build/reconstruct.metal")),
        (result["writes"][-1]["worker"], "quality", 6),
    ):
        saved, target[key] = target[key], bad
        record.write_text(json.dumps(result))
        with pytest.raises(ValueError):
            trial.receipt(parent, finish)
        target[key] = saved
    record.write_text(json.dumps(result))
    png = folder / "frame_0096.png"
    original = png.read_bytes()
    png.write_bytes(b"changed")
    with pytest.raises(ValueError, match="evidence"):
        trial.receipt(parent, finish)
    png.write_bytes(original)
    shader.rename(parent / "copy")
    shader.write_bytes(run.program(parent, "quarter"))
    with pytest.raises(ValueError, match="sampling program"):
        trial.receipt(parent, finish)
    shader.rename(parent / "other")
    shader.symlink_to(parent / "copy")
    with pytest.raises(ValueError, match="sampling program"):
        trial.receipt(parent, finish)
