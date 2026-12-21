"""CPU-only protocol and allocation checks. No renderer, project, or GPU."""

import io
import json
import re
from collections import Counter
from contextlib import nullcontext
from pathlib import Path

import pytest

from experiments import quota_shader as quota
from experiments import relay_shader
from experiments.alloy_transfer import SIZE, source


@pytest.fixture(scope="module")
def calibrated():
    return source([i / SIZE for i in range(SIZE)]).encode()


@pytest.fixture(scope="module")
def joint(calibrated):
    return relay_shader.source(calibrated, "joint")


@pytest.mark.parametrize("base", relay_shader.VARIANTS)
def test_relay_protocol_and_unchanged_calibration(calibrated, base):
    data = relay_shader.source(calibrated, base)
    variants = {v: quota.source(data, v) for v in quota.VARIANTS}
    assert variants.pop("identity") == data
    before, kernel = data.split(quota.ENTRY)
    # Compare everything outside the sampling loop, including the four
    # normalized plane writes, filter, display, error flag and buffer bindings.
    bodies = set()
    for name, generated in variants.items():
        assert generated.count(b"kernel void ") == 3
        assert generated.startswith(before)
        helpers, updated = generated[len(before) :].split(quota.ENTRY)
        assert updated.replace(quota.ROUTED, quota.ORIGINAL) == kernel
        assert quota.ROUTED in updated and quota.ORIGINAL not in updated
        assert (b"quotaUniform = true;" in helpers) == (name == "uniform")
        assert (b"quotaStrong = true;" in helpers) == (name == "strong")
        bodies.add(helpers.split(b"\n", 2)[2])
    assert bodies == {quota.TRACE.read_bytes() + b"\n"}


def test_reject_unrecognized_or_already_routed(joint, calibrated):
    for bad in (
        b"",
        calibrated,
        joint * 2,
        joint.replace(b"ringTable", b"missing"),
        joint.replace(b"s<spec.z", b"s<=spec.z"),
        joint.replace(b"j<4;", b"j<5;"),
        joint.replace(b"depth<=n", b"depth<=n+1"),
        joint.replace(b"(color-albedo)*inv", b"color*inv"),
        joint.replace(b"kernel void relay_filter", b"kernel void unknown"),
        quota.source(joint, "uniform"),
    ):
        with pytest.raises(ValueError, match="calibrated Relay"):
            quota.source(bad, "selective")
    with pytest.raises(ValueError, match="variant"):
        quota.source(joint, "unknown")


def test_votes_exclude_both_participating_pixels():
    shader = quota.TRACE.read_text()
    risk, routing = shader.split("inline float3 quotaCollect")
    votes = Counter(map(int, re.findall(r"simd_shuffle_xor\(\w+,(\d+)\)", risk)))
    assert votes == {1: 2, 16: 2, 17: 2}
    partners = set(map(int, re.findall(r"simd_shuffle_xor\([^,]+,(\d+)\)", routing)))
    assert partners == {8}
    assert "simd_sum(1u)==32u" in routing
    for lane in range(32):
        pair = {lane, lane ^ 8}
        inputs = {p ^ mask for p in pair for mask in votes}
        assert len(inputs) == 6
        assert inputs <= set(range(32)) - pair


def pair_schedule(samples, variant, scores):
    """Track (target pixel, sample index) tags instead of RGB through one pair."""
    k = (samples + 2) // 4
    pilots = samples - k
    threshold = samples if variant == "strong" else samples + k
    give = [scores[1 - i] * pilots > scores[i] * threshold for i in range(2)]
    send = [any(give)] * 2 if variant == "uniform" else give
    collected = []
    for lane in range(2):
        other = 1 - lane
        advance = k if send[lane] and not send[other] else 0
        collected.extend((lane, i) for i in range(pilots))
        target = other if send[lane] else lane
        collected.extend((target, i + advance) for i in range(pilots, samples))
    return collected


@pytest.mark.parametrize("variant", ["uniform", "selective", "strong"])
def test_all_budgets_unique_prefixes_and_correct_divisors(variant):
    shader = quota.TRACE.read_text()
    assert "uint packet=(spec.z+2u)/4u;" in shader
    assert "for(uint i=0;i<spec.z;++i)" in shader
    assert "send=give || (quotaUniform && want);" in shader
    assert "receive=simd_shuffle_xor(uint(send),8)!=0u;" in shader
    assert "target=send ? other : pixel;" in shader
    assert "key=scramble(target.x+spec.x*target.y+seed*2147483u);" in shader
    assert "advance=send && !receive ? packet : 0u;" in shader
    assert "return spec.z+uint(receive)*packet-uint(send)*packet;" in shader
    assert shader.count("=trace(") == 1
    for value in ("rgb", "detail", "nrm", "g"):
        assert f"{value}=quotaCollect({value},send,receive);" in shader
    for spp in range(1, 257):
        d = quota.ray_counts(640, 360, spp, 2, variant)
        for scores in ((1, 1), (1, 10), (10, 1)):
            tags = pair_schedule(spp, variant, scores)
            counts = (spp, spp)
            if scores[0] != scores[1]:
                counts = (d["spp_min"], d["spp_max"])
                if scores[0] > scores[1]:
                    counts = counts[::-1]
            assert min(counts) >= 1
            assert sorted(tags) == [(p, i) for p in range(2) for i in range(counts[p])]
            assert len(tags) * (640 * 360 // 2) == d["primary_rays"]


def test_two_sample_threshold_and_matched_control():
    # At two spp, 1:3 breaks even under the V/n proxy. Require a strict gain
    # unless using the more aggressive policy. Swapping is a real workload.
    assert pair_schedule(2, "selective", (1, 3)) == [(0, 0), (0, 1), (1, 0), (1, 1)]
    assert pair_schedule(2, "strong", (1, 3)) == [(0, 0), (1, 2), (1, 0), (1, 1)]
    assert pair_schedule(2, "selective", (1, 4)) == [(0, 0), (1, 2), (1, 0), (1, 1)]
    assert pair_schedule(2, "uniform", (1, 4)) == [(0, 0), (1, 1), (1, 0), (0, 1)]


@pytest.mark.parametrize("mode", range(4))
def test_intersection_bounds(mode):
    d = quota.ray_counts(1920, 1080, 8, mode)
    assert (d["spp_min"], d["spp_max"]) == (6, 10)
    assert d["primary_rays"] == d["total_rays_min"] == 16_588_800
    assert d["secondary_rays_max"] == (1 + mode) * d["primary_rays"]
    assert d["shadow_rays_max"] == 4 * d["secondary_rays_max"]
    assert d["total_rays_max"] == (6 + 5 * mode) * d["primary_rays"]


@pytest.mark.parametrize(
    "args",
    [
        (1280, 720, 2, 1),
        (640, 360, True, 1),
        (640, 360, 0, 1),
        (640, 360, 257, 1),
        (640, 360, 2, 4),
        (640, 360, 2, 1, "bad"),
    ],
)
def test_bad_counts(args):
    with pytest.raises(ValueError):
        quota.ray_counts(*args)


@pytest.mark.parametrize("selection", [None, "selective"])
def test_cli_in_memory(joint, monkeypatch, capsys, selection):
    src, dest = Path("input.metal"), Path("new")
    variants = (selection,) if selection else quota.VARIANTS
    expected = {dest / f"{v}.metal": quota.source(joint, v) for v in variants}
    writes = {}
    created = []
    original = Path.open

    def fake_open(path, mode="r", *args, **kwargs):
        if path == quota.TRACE:
            return original(path, mode, *args, **kwargs)
        if path == src:
            assert mode == "rb"
            return io.BytesIO(joint)
        assert created == [dest] and mode == "xb" and path not in writes
        writes[path] = io.BytesIO()
        return nullcontext(writes[path])

    options = ["--variant", selection] if selection else []
    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", fake_open)
        patch.setattr(Path, "mkdir", lambda path: created.append(path))
        quota.main(
            [str(src), str(dest), "--height", "360", "--samples", "4", "--mode", "3", *options]
        )
    assert {path: f.getvalue() for path, f in writes.items()} == expected
    report = json.loads(capsys.readouterr().out)
    assert report["per_frame"] == {v: quota.ray_counts(640, 360, 4, 3, v) for v in variants}
