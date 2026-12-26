"""CPU-only replay of the Metal probe protocol, including clipped tiles."""

import json
import struct
import subprocess
from hashlib import sha256
from itertools import product

import pytest

from experiments import alloy_transfer, fusion_shader, strata_shader
from experiments import strata_probe as probe
from tests.test_strata_shader import _sample


def _joint(w, h, seed, dim):
    output = bytearray()
    for y, x, s in product(range(h), range(w), range(4)):
        a, b = _sample(x, y, w, seed, dim, s)
        output.extend(struct.pack("<2f", a / 2**24, b / 2**24))
    return output


def _frame(case, joint):
    original = struct.pack("<2f", 0.0, 1 - 2**-24) * (len(joint) // 8)
    camera, light = (joint, original) if case[3] == 0 else (original, joint)
    return struct.pack("<4I", *case) + original + camera + light + joint


def test_full_reference_replay_and_public_report(tmp_path, monkeypatch):
    fusion = tmp_path / "private-input"
    source = fusion_shader.source(alloy_transfer.source([0.375] * alloy_transfer.SIZE).encode())
    fusion.write_bytes(source)
    monkeypatch.setattr(strata_shader, "FUSION", sha256(source).hexdigest())
    calls = []

    def fake_run(argv, *, check, timeout, input=None, stdout=None):
        assert check and timeout > 0
        calls.append(argv[0])
        if input is None:
            assert argv[:2] == ["xcrun", "clang++"] and probe.WORKER in argv
            return
        assert stdout == subprocess.PIPE and len(argv) == 5
        for path, policy in zip(argv[1:], strata_shader.POLICIES, strict=True):
            assert path.read_bytes() == strata_shader.diagnostic(source, policy)
        cases = list(struct.iter_unpack("<4I", input[4:]))
        assert struct.unpack("<I", input[:4]) == (len(cases),)
        assert len(cases) == len(set(cases)) == 512
        assert {c[3] for c in cases} == set(range(32))
        assert {c[2] for c in cases} == {0, 37, 271, 0xFFFFFFFF}
        data = b"".join(_frame(case, _joint(*case)) for case in cases)
        return subprocess.CompletedProcess(argv, 0, stdout=data)

    monkeypatch.setattr(subprocess, "run", fake_run)
    out = tmp_path / "out"
    report = probe.run(fusion, out)
    assert list(out.iterdir()) == [out / "report.json"]
    text = (out / "report.json").read_text()
    assert json.loads(text) == report
    assert str(tmp_path) not in text and "private-input" not in text and "device" not in text
    assert report["pairs_per_policy"] == 273920
    assert report["full_tiles"] == 16256 and report["edge_tiles"] == 1792
    assert report["joint_min_max_q24"] == [171, 16777206]
    assert report["pairs_sha256"]["joint"] == probe.EXPECTED_JOINT
    with pytest.raises(FileExistsError):
        probe.run(fusion, out)
    assert len(calls) == 2 and (out / "report.json").read_text() == text


@pytest.fixture
def small(monkeypatch):
    case = (3, 3, 37, 5)
    joint = _joint(*case)
    monkeypatch.setattr(probe, "CASES", (case,))
    monkeypatch.setattr(probe, "EXPECTED_JOINT", sha256(joint).hexdigest())
    return case, joint


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -0.01, 1.0, 2**-25])
def test_bad_joint_coordinate_at_last_edge(small, value):
    case, joint = small
    struct.pack_into("<f", joint, len(joint) - 4, value)
    with pytest.raises(ValueError, match="range|Off-grid"):
        probe.validate(_frame(case, joint))


@pytest.mark.parametrize("target,source", [(1, 0), (5, 2), (7, 6)])
def test_collision_with_valid_individual_pixels(small, target, source):
    case, joint = small
    joint[32 * target : 32 * (target + 1)] = joint[32 * source : 32 * (source + 1)]
    with pytest.raises(ValueError, match="Tile collision"):
        probe.validate(_frame(case, joint))


@pytest.mark.parametrize("axis,index,grid", [(0, 18, "8x2"), (1, 19, "2x8")])
def test_nested_partition_only_collision(small, axis, index, grid):
    # Exchange one coordinate. Both axis histograms, 4x4 and every pixel still pass.
    case, joint = small
    a, b = 4 * axis, 8 * index + 4 * axis
    joint[a : a + 4], joint[b : b + 4] = joint[b : b + 4], joint[a : a + 4]
    with pytest.raises(ValueError, match=f"Tile collision in {grid}"):
        probe.validate(_frame(case, joint))


def test_invalid_pixel_and_legal_but_incorrect_jitter(small):
    case, joint = small
    joint[-8:] = joint[-16:-8]
    with pytest.raises(ValueError, match="Pixel collision"):
        probe.validate(_frame(case, joint))
    joint = _joint(*case)
    x = struct.unpack_from("<f", joint)[0]
    struct.pack_into("<f", joint, 0, (int(x * 2**24) ^ 1) / 2**24)
    with pytest.raises(ValueError, match="CPU reference"):
        probe.validate(_frame(case, joint))


def test_reject_partial_extra_wrong_header_and_nonfinite_original(small):
    case, joint = small
    data = bytearray(_frame(case, joint))
    for bad in (data[:-1], data + b"x", data[1:]):
        with pytest.raises(ValueError, match="Truncated|Trailing|misordered"):
            probe.validate(bad)
    for offset in (16, 16 + len(joint)):
        struct.pack_into("<f", data, offset, float("nan"))
    with pytest.raises(ValueError, match="Original range"):
        probe.validate(data)


@pytest.mark.parametrize(
    "dim,policy,reason",
    [(0, 2, "Unchanged"), (5, 1, "Unchanged"), (0, 1, "changed"), (5, 2, "changed")],
)
def test_bitwise_policy_routing(monkeypatch, dim, policy, reason):
    case = (2, 2, 0, dim)
    monkeypatch.setattr(probe, "CASES", (case,))
    joint = _joint(*case)
    data = bytearray(_frame(case, joint))
    data[16 + len(joint) * policy + 3] ^= 0x80  # Including +0 vs -0 on unchanged routes.
    with pytest.raises(ValueError, match=reason):
        probe.validate(data)


@pytest.mark.parametrize("race", [False, True])
def test_no_partial_report_or_clobber(tmp_path, monkeypatch, small, race):
    case, joint = small
    fusion, out = tmp_path / "fusion", tmp_path / "out"
    fusion.write_bytes(b"mock")
    monkeypatch.setattr(strata_shader, "diagnostic", lambda source, policy: source)
    monkeypatch.setattr(probe, "compile_worker", lambda target: None)

    def fake_run(argv, **kwargs):
        if race:
            (out / "report.json").write_bytes(b"keep")
        return subprocess.CompletedProcess(argv, 0, stdout=_frame(case, joint) if race else b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(FileExistsError if race else ValueError):
        probe.run(fusion, out)
    assert [p.read_bytes() for p in out.iterdir()] == ([b"keep"] if race else [])
