"""Check that only the intended part of the four-sample sampler changes."""

from hashlib import sha256

import pytest

from experiments import alloy_transfer, fusion_shader, phase_shader, strata_shader


@pytest.fixture
def frozen(monkeypatch):
    table = alloy_transfer.source([0.375] * alloy_transfer.SIZE).encode()
    source = fusion_shader.source(table)
    monkeypatch.setattr(strata_shader, "FUSION", sha256(source).hexdigest())
    return source


def test_exact_controls_and_strict_inputs(frozen):
    assert phase_shader.POLICIES == ("original", "joint", "separated", "pixel", "quarter")
    for name in ("source", "diagnostic"):
        make = getattr(phase_shader, name)
        for policy in ("original", "joint"):
            assert make(frozen, policy) == getattr(strata_shader, name)(frozen, policy)
        for policy in (None, [], "camera", "light", "pixels"):
            with pytest.raises(ValueError, match="policy"):
                make(frozen, policy)
        for policy in phase_shader.POLICIES:
            with pytest.raises(ValueError, match="Fusion"):
                make(frozen + b"\n", policy)


@pytest.mark.parametrize(
    "policy,pin",
    [
        ("separated", "1cee61b1a247b5d3508c7e2d085499dcc13c345565d8678976358becad78825e"),
        ("pixel", "7ff2c7fd7c3aa7cb24dd5b0c63fc529632b27151bf9b8c35dc81464adf22ba9b"),
        ("quarter", "c362249655101c3a1338fa7e647d4a3401cbc94230b7ab36658c5b242182884b"),
    ],
)
def test_single_sampler_change_and_identical_device_kernel(frozen, policy, pin):
    joint = strata_shader.source(frozen, "joint")
    kernel = strata_shader.diagnostic(frozen, "joint")[len(joint) :]
    text = phase_shader.source(frozen, policy)
    assert phase_shader.diagnostic(frozen, policy) == text + kernel
    start = b"inline uint2 strataKey("
    end = b"struct Finish {"
    sampler = text[text.index(start) : text.index(end)]
    assert sha256(sampler).hexdigest() == pin
    assert text == joint[: joint.index(start)] + sampler + joint[joint.index(end) :]
    marker = b"inline float2 pairSample(uint2"
    if policy == "quarter":
        assert text[: text.index(marker)] == joint[: joint.index(marker)]
        assert b"rx<<22u" in sampler and b"ry<<22u" in sampler and b"transposed" not in sampler
    else:
        assert text[text.index(marker) :] == joint[joint.index(marker) :]


def test_ambiguous_edit_is_rejected(frozen):
    joint = strata_shader.source(frozen, "joint")
    for policy in ("separated", "pixel", "quarter"):
        with pytest.raises(ValueError, match="anchors"):
            phase_shader._generate(frozen, policy, lambda *_: joint + joint)
