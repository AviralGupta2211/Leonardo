"""CPU replay of both #177 wire batches. No Metal tools or private data."""

import json
import struct
import subprocess
from hashlib import sha256
from itertools import product
from pathlib import Path

import pytest

from experiments import alloy_transfer, fusion_shader, phase_probe, phase_shader, strata_shader
from experiments import strata_probe as base
from tests import test_strata_shader as ref


def _f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def _original(pixel, seed, dim, s):
    # Replay the recorded #177 device bytes. The constant dimension rounds the
    # product separately, while the dynamic dimensions match a fused multiply-add.
    key, k = ref._scramble(pixel + seed * 2147483), ref._scramble(dim + 127)
    dx, dy = _f32(0.754877666), _f32(0.569840296)
    if k & 1:
        dx, dy = dy, dx
    result = []
    for axis, t in enumerate((-dx if k & 2 else dx, dy)):
        offset = (ref._scramble(key ^ (k + axis)) >> 8) / 2**24
        delta = t * (s ^ (k & 7))
        result.append(_f32(offset + (delta if dim else _f32(delta))) % 1)
    return struct.pack("<2f", *result)


def _samples(w, h, seed, dim):
    def swap(i):
        return i // 4 * 4 + (0, 2, 1, 3)[i % 4]

    blocks = {p: bytearray() for p in phase_shader.POLICIES}
    for y, x in product(range(h), range(w)):
        pixel = w * y + x
        lane = ref._scramble(pixel) % 4
        tile = x // 2 + (w + 1) // 2 * (y // 2)
        stream = ref._scramble(tile ^ ref._scramble(seed ^ 0xA511E9B3)) + 64 * dim
        for s in range(4):
            blocks["original"] += _original(pixel, seed, dim, s)
            args = seed, dim, s
            joint = ref._sample(x, y, w, *args)
            spaced = ref._sample(swap(x), swap(y), (w + 3) // 4 * 4, *args)
            # Give each pixel a whole virtual #177 tile and select one lane.
            single = ref._sample(2 * x + lane % 2, 2 * y + lane // 2, 2 * w, *args)
            j = stream + 8 * (1 + x % 2 + 2 * (y % 2)) + 2 * s
            quarter = [(v >> 22 << 22) | (ref._scramble(j + i) >> 10) for i, v in enumerate(joint)]
            for p, (a, b) in zip(
                phase_shader.POLICIES[1:], (joint, spaced, single, quarter), strict=True
            ):
                blocks[p] += struct.pack("<2f", a / 2**24, b / 2**24)
    return blocks


def _encode(case, blocks):
    return [
        struct.pack("<4I", *case) + b"".join(blocks[p] for p in batch)
        for batch in phase_probe.BATCHES
    ]


def test_full_cpu_replay_and_publication(tmp_path, monkeypatch):
    prior = Path(base.__file__).resolve().parents[1] / "evidence/177-strata/device.json"
    recorded = json.loads(prior.read_bytes())
    for policy in ("original", "joint"):
        assert phase_probe.EXPECTED[policy] == recorded["pairs_sha256"][policy]
    source = fusion_shader.source(alloy_transfer.source([0.375] * alloy_transfer.SIZE).encode())
    monkeypatch.setattr(strata_shader, "FUSION", sha256(source).hexdigest())
    fusion, dest = tmp_path / "fusion", tmp_path / "out"
    fusion.write_bytes(source)
    outputs = [bytearray(), bytearray()]
    for case in base.CASES:
        for out, data in zip(outputs, _encode(case, _samples(*case)), strict=True):
            out.extend(data)
    calls = []

    def fake_run(argv, *, check, timeout, input, stdout):
        assert check and timeout > 0 and stdout == subprocess.PIPE
        assert struct.unpack("<I", input[:4]) == (512,)
        assert tuple(struct.iter_unpack("<4I", input[4:])) == base.CASES
        batch = phase_probe.BATCHES[len(calls)]
        for path, policy in zip(argv[1:], batch, strict=True):
            assert path.read_bytes() == phase_shader.diagnostic(source, policy)
        calls.append(argv[0])
        return subprocess.CompletedProcess(argv, 0, stdout=bytes(outputs[len(calls) - 1]))

    monkeypatch.setattr(base, "compile_worker", lambda _: None)
    monkeypatch.setattr(subprocess, "run", fake_run)
    report = phase_probe.run(fusion, dest)
    assert len(calls) == 2 and calls[0] == calls[1]
    assert list(dest.iterdir()) == [dest / "report.json"]
    text = (dest / "report.json").read_text()
    assert json.loads(text) == report and str(tmp_path) not in text
    assert report["pairs_sha256"] == phase_probe.EXPECTED
    assert report["pairs_per_policy"] == 273920 and report["dispatches"] == 4096
    assert report["joint_quarters_preserved"] and not report["independence_tested"]
    c = report["coverage"]
    assert (c["separated"]["full_groups"], c["separated"]["edge_groups"]) == (15360, 3840)
    assert c["joint"]["adjacent_sixteenths"] == c["quarter"]["adjacent_4x4"] == 16256
    assert c["quarter"]["adjacent_sixteenths"] == 0
    assert c["pixel"]["adjacent_4x4"] == 1497 and c["separated"]["adjacent_4x4"] == 1496
    with pytest.raises(FileExistsError):
        phase_probe.run(fusion, dest)
    assert len(calls) == 2 and (dest / "report.json").read_text() == text


@pytest.fixture
def small(monkeypatch):
    case = (6, 6, 271, 31)
    blocks = _samples(*case)
    monkeypatch.setattr(base, "CASES", (case,))
    monkeypatch.setattr(
        phase_probe, "EXPECTED", {p: sha256(b).hexdigest() for p, b in blocks.items()}
    )
    return case, blocks


def test_clipped_group_collision_and_quarter_permutation(small):
    case, blocks = small
    phase_probe.validate(*_encode(case, blocks))
    # (4,0) and (4,2) belong to the same clipped group. Each pixel still passes.
    b = blocks["separated"]
    b[16 * 32 : 17 * 32] = b[4 * 32 : 5 * 32]
    with pytest.raises(ValueError, match="separated collision"):
        phase_probe.validate(*_encode(case, blocks))
    blocks = _samples(*case)
    q = blocks["quarter"]
    q[:8], q[8:16] = q[8:16], q[:8]
    with pytest.raises(ValueError, match="quarter assignment"):
        phase_probe.validate(*_encode(case, blocks))


def test_separated_membership_at_all_footprint_remainders():
    for w, h in product(range(1, 9), repeat=2):
        points = [(x, y) for y, x, _ in product(range(h), range(w), range(4))]
        observed = {tuple(g[::4]) for g in phase_probe._groups(points, w, 2)}
        expected = set()
        for y, x in product(range(h), range(w)):
            if x % 4 < 2 and y % 4 < 2:
                group = product((y, y + 2), (x, x + 2))
                expected.add(tuple((i, j) for j, i in group if i < w and j < h))
        assert observed == expected


@pytest.mark.parametrize("policy", ["original", "separated", "pixel", "quarter"])
def test_joint_cannot_substitute_for_another_policy(small, policy):
    case, blocks = small
    blocks[policy] = blocks["joint"]
    with pytest.raises(ValueError, match=f"{policy} (collision|sample digest)"):
        phase_probe.validate(*_encode(case, blocks))


def test_reject_invalid_values_and_legal_jitter_drift(small):
    case, blocks = small
    b = blocks["pixel"]
    x = struct.unpack_from("<f", b)[0]
    for value in (float("nan"), float("inf"), 1.0, -0.01, 2**-25):
        struct.pack_into("<f", b, 0, value)
        with pytest.raises(ValueError, match="range|Off-grid"):
            phase_probe.validate(*_encode(case, blocks))
    struct.pack_into("<f", b, 0, (int(x * 2**24) ^ 1) / 2**24)
    with pytest.raises(ValueError, match="pixel sample digest"):
        phase_probe.validate(*_encode(case, blocks))


def test_bad_batch_or_repeat(small):
    first, second = _encode(*small)
    for bad in (second[:-1], second[1:], second + b"x"):
        with pytest.raises(ValueError, match="Truncated|misordered|Trailing"):
            phase_probe.validate(first, bad)
    changed = bytearray(second)
    changed[16] ^= 1
    with pytest.raises(ValueError, match="original across batches"):
        phase_probe.validate(first, changed)


def test_failed_second_batch_leaves_no_public_or_private_files(tmp_path, monkeypatch, small):
    fusion, dest = tmp_path / "input", tmp_path / "out"
    fusion.write_bytes(b"mock")
    monkeypatch.setattr(phase_shader, "diagnostic", lambda data, policy: data)
    monkeypatch.setattr(base, "compile_worker", lambda _: None)
    first, second = _encode(*small)
    responses = iter((first, second[:-1]))

    def fake_run(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 0, stdout=next(responses))

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(ValueError, match="Truncated"):
        phase_probe.run(fusion, dest)
    assert list(dest.iterdir()) == []
