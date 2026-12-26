"""Keep the sampler comparisons on the same full-frame, four-sample path."""

from dataclasses import replace
from hashlib import sha256
from itertools import product

import pytest

from experiments import recon_iv_run as base
from experiments import strata_run as run
from experiments.recon_iv_plan import FRAMES, SEEDS, SOURCES
from experiments.strata_shader import POLICIES


def test_grid_and_order():
    jobs = list(run.panel())
    assert len(jobs) == len({t.tag for _, t in jobs}) == 48
    assert sum(len(t.selected.split(",")) for _, t in jobs) == 432
    assert list(run.ARMS)[:2] == ["default", "fast"]
    assert {(t.policy, t.quality, (t.scene, t.name), t.seed) for _, t in jobs} == set(
        product(POLICIES, (4, 6), SOURCES, SEEDS)
    )
    for (arm, a), (other, b) in zip(jobs[:24], reversed(jobs[24:]), strict=True):
        assert arm == other
        assert (a.seed, b.seed) == (37, 271)
        assert a == replace(b, tag=a.tag, seed=37)
        assert (a.quality, a.variant) == run.ARMS[arm]
        assert a.policy == run.POLICY[arm]
        assert a.tag == f"strata-{a.scene}-{a.name}-37-{arm}"
        assert tuple(map(int, a.selected.split(","))) == FRAMES


@pytest.mark.parametrize(
    "field,value",
    [
        ("policy", "foreign"),
        ("samples", 8),
        ("height", 360),
        ("name", "bad"),
        ("quality", 0),
        ("quality", 5),
        ("variant", 1),
        ("capture", True),
        ("selected", "1,48,96"),
        ("seed", 31),
        ("samples", 4.0),
    ],
)
def test_trial_locks_the_experiment(field, value):
    with pytest.raises(ValueError):
        replace(next(run.panel())[1], **{field: value})


@pytest.fixture
def lab(tmp_path, monkeypatch):
    build = tmp_path / "native"
    build.mkdir()
    frozen = b"frozen"
    (build / "fusion.metal").write_bytes(frozen)
    (build / "reconstruct.metal").write_bytes(frozen + b"\nresolve")
    monkeypatch.setattr(
        run.strata_shader, "source", lambda s, p: s if p == "original" else s + p.encode()
    )
    monkeypatch.setattr(run.recon_iv_filter, "source", lambda: b"resolve")

    def fixture(build, finish, scene, name):
        assert (build / "fusion.metal").read_bytes() == frozen
        return {}, {
            "scene": scene,
            "name": name,
            "code": {"reconstruct.metal": "original", "relay": "pin"},
        }

    monkeypatch.setattr(base, "setup", fixture)
    return build, tmp_path / "finish", tmp_path / "study"


def test_only_dynamic_shader_changes_and_dispatch_uses_it(lab, monkeypatch):
    build, finish, parent = lab
    jobs = run.prepare(*lab)
    with pytest.raises(FileExistsError):
        run.prepare(*lab)
    assert (parent / "build").resolve() == build
    assert (build / "reconstruct.metal").read_bytes() == b"frozen\nresolve"
    for t in jobs:
        _, spec = t._setup(parent, finish)
        assert spec["policy"] == t.policy and spec["schema"] == "strata/1"
        assert spec["samples"] == 4 and spec["frames"] == list(FRAMES)
        assert spec["mode"] == spec["profile"] == 2 and spec["size"] == [1920, 1080]
        assert spec["code"] == {
            "reconstruct.metal": sha256(run.program(parent, t.policy)).hexdigest(),
            "relay": "pin",
        }
    trial = next(t for t in jobs if t.policy == "joint" and t.quality == 4)
    calls = []
    monkeypatch.setattr(base, "pack", lambda *a: calls.append(a[3:]))
    monkeypatch.setattr(base.relay_run, "append_lut", lambda *_: None)

    def intercept(command, *_):
        assert command == [
            parent / "build" / trial.scene / "relay",
            run.location(parent, "joint"),
            "4",
            "0",
        ]
        raise RuntimeError("stop before native launch")

    monkeypatch.setattr(base.relay_run, "render", intercept)
    with pytest.raises(RuntimeError, match="stop before native"):
        trial.run(parent, finish)
    assert calls == [(1920, 1080, list(FRAMES), 4, 2, trial.seed)]


def test_relabelled_shader_or_symlink_is_rejected(lab):
    _, finish, parent = lab
    jobs = run.prepare(*lab)
    trial = next(t for t in jobs if t.policy == "camera")
    path = trial._program(parent)
    path.write_bytes(run.program(parent, "light"))
    with pytest.raises(ValueError, match="sampling policy"):
        trial._setup(parent, finish)
    path.rename(parent / "copy.metal")
    (parent / "copy.metal").write_bytes(run.program(parent, "camera"))
    path.symlink_to(parent / "copy.metal")
    with pytest.raises(ValueError, match="sampling policy"):
        trial._setup(parent, finish)
