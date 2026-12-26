"""Portable checks for the four-spp Fusion sampler. No private table or Metal device needed."""

from hashlib import sha256
from itertools import permutations, product
from struct import pack, unpack

import pytest

from experiments import alloy_transfer, fusion_shader, strata_shader

PIXEL = b"    uint key=scramble(p+seed*2147483u);"
TILE = b"    uint2 key=strataKey(pixel,spec.x,seed);"
UINT = 2**32 - 1


@pytest.fixture(scope="module")
def fusion():
    table = alloy_transfer.source([0.375] * alloy_transfer.SIZE).encode()
    return fusion_shader.source(table)


@pytest.fixture
def pinned(fusion, monkeypatch):
    monkeypatch.setattr(strata_shader, "FUSION", sha256(fusion).hexdigest())
    return fusion


def test_exact_input_only(fusion):
    assert (
        strata_shader.FUSION == "ea6d2dce7c16fb9c70dba08176609d778a9a6258f35a77ed351efcf758a6a812"
    )
    for policy in strata_shader.POLICIES:
        with pytest.raises(ValueError, match="Fusion"):
            strata_shader.source(fusion, policy)


def test_reject_drift_appendices_and_unknown_policies(pinned, monkeypatch):
    for data in (bytearray(pinned), pinned[:-1], pinned + b"\nkernel void rv_reduce() {}"):
        with pytest.raises(ValueError, match="Fusion"):
            strata_shader.source(data, "original")
    for policy in ("", "lights", True, None, []):
        with pytest.raises(ValueError, match="policy"):
            strata_shader.source(pinned, policy)
    for data in (pinned.replace(PIXEL, b""), pinned + PIXEL):
        monkeypatch.setattr(strata_shader, "FUSION", sha256(data).hexdigest())
        with pytest.raises(ValueError, match="anchor"):
            strata_shader.source(data, "joint")


@pytest.mark.parametrize(
    "policy,path,camera",
    [
        ("original", PIXEL, PIXEL),
        ("camera", PIXEL, TILE),
        ("light", TILE, PIXEL),
        ("joint", TILE, TILE),
    ],
)
def test_only_selected_draws_change(pinned, policy, path, camera):
    text = strata_shader.source(pinned, policy)
    assert text == strata_shader.source(pinned, policy)
    if policy == "original":
        assert text is pinned
    declarations = path
    name = b"key"
    if camera != path:
        declarations += b"\n" + camera.replace(b" key=", b" cameraKey=")
        name = b"cameraKey"
    probe = strata_shader.diagnostic(pinned, policy)
    assert probe.startswith(text + b"\nkernel void strata_probe(")
    extra = probe[len(text) :]
    assert declarations in extra
    assert b"pairs[4u*p+s]=spec.w==0u ? pairSample(" + name + b",s,0)" in extra
    assert b": pairSample(key,s,spec.w);" in extra

    # Reverse just the permitted edits, including the internal argument shared by both trace calls.
    sampler = strata_shader._SAMPLER.read_bytes() + b"\n"
    assert text.count(sampler) == int(policy != "original")
    assert text.count(declarations) == 1
    arg = (b"uint2" if path == TILE else b"uint") + b" key,uint s,uint mode"
    assert text.count(arg) == 1
    primary = b"pairSample(" + name + b",s,0)"
    assert text.count(primary) == 1
    body = text.replace(sampler, b"").replace(declarations, PIXEL)
    body = body.replace(arg, b"uint key,uint s,uint mode")
    assert body.replace(primary, b"pairSample(key,s,0)") == pinned
    for dim in (b"dim+j", b"dim+5", b"dim+6"):
        assert text.count(b"pairSample(key,s," + dim + b")") == 1


def _scramble(x):
    x &= UINT
    x = ((x ^ (x >> 16)) * 0x7FEB352D) & UINT
    x = ((x ^ (x >> 15)) * 0x846CA68B) & UINT
    return x ^ (x >> 16)


def _quadrant(order, s):
    u = 1 + (((order >> 3) * 3) >> 29)
    v = (2 if u == 1 else 1) ^ (u * ((order >> 2) & 1))
    return (order & 3) ^ (u * (s & 1)) ^ (v * (s >> 1))


def _indices(lane, q, bits):
    y, x = divmod(lane, 2)
    b, a = divmod(q, 2)
    rx = 2 * a + (b ^ x ^ (bits & 1))
    ry = 2 * b + (a ^ y ^ ((bits >> 1) & 1))
    return 4 * rx + (lane ^ ((bits >> 2) & 3)), 4 * ry + ((2 * x + y) ^ ((bits >> 4) & 3))


def _check_tile(points):
    for pixel in points:
        assert {x // 4 for x, _ in pixel} == set(range(4))
        assert {y // 4 for _, y in pixel} == set(range(4))
        assert {(x // 8, y // 8) for x, y in pixel} == set(product(range(2), repeat=2))
    for k in range(5):
        cells = {(x >> k, y >> (4 - k)) for pixel in points for x, y in pixel}
        assert len(cells) == 16


def test_all_affine_maps_and_shared_flips_and_shifts():
    orders = [high | low for high in (0, 1 << 31, UINT - 7) for low in range(8)]
    maps = {tuple(_quadrant(o, s) for s in range(4)) for o in orders}
    assert maps == set(permutations(range(4)))
    # Once each lane visits all four quadrants its ordering cannot affect occupancy.
    for bits in range(64):
        _check_tile([[_indices(lane, q, bits) for q in range(4)] for lane in range(4)])


def _sample(x, y, width, seed, dim, s):
    tile = x // 2 + ((width + 1) // 2) * (y // 2)
    lane = x % 2 + 2 * (y % 2)
    stream = _scramble(tile ^ _scramble(seed ^ 0xA511E9B3)) + 64 * dim
    q = _quadrant(_scramble(stream + 4 + lane), s)
    ix, iy = _indices(lane, q, _scramble(stream))
    j = stream + 8 + 8 * lane + 2 * s
    return (ix << 20) | (_scramble(j) >> 12), (iy << 20) | (_scramble(j + 1) >> 12)


def test_host_checked_sampler_vectors():
    # Pin the sampler cross-checked as C++ unsigned arithmetic against the CPU model.
    # Multiply the corresponding strata_probe results by 2**24 to get these exact pairs.
    assert sha256(strata_shader._SAMPLER.read_bytes()).hexdigest() == (
        "584b21cd280de6cabfcf68e9bdf18c2505eb24b979bfce1c3362ec68208d5fd6"
    )
    assert [_sample(0, 0, 2, 0, 0, s) for s in range(4)] == [
        (15859880, 16685519),
        (3553017, 3183345),
        (12363842, 7487617),
        (8103355, 12500678),
    ]
    assert [_sample(1919, 1079, 1920, UINT, 31, s) for s in range(4)] == [
        (11441630, 14954567),
        (3083289, 11357624),
        (6647488, 2716897),
        (14722844, 6701095),
    ]


def test_all_fusion_dimensions_and_float_endpoints():
    dims = [0] + [1 + 8 * d + j for d in range(4) for j in (0, 1, 2, 3, 5, 6)]
    seen = set()
    for x, y, width, seed in [(0, 0, 2, 0), (2, 4, 7, 37), (1918, 1078, 1920, UINT)]:
        for dim in dims:
            tile = [
                [_sample(x + dx, y + dy, width, seed, dim, s) for s in range(4)]
                for dy, dx in product(range(2), repeat=2)
            ]
            _check_tile([[(a >> 20, b >> 20) for a, b in pixel] for pixel in tile])
            seen.add(tuple(pair for pixel in tile for pair in pixel))
    assert len(seen) == 3 * len(dims)
    for cell, jitter in product(range(16), (0, 1, (1 << 20) - 1)):
        value = ((cell << 20) | jitter) / (1 << 24)
        assert unpack("<f", pack("<f", value))[0] == value
        assert cell <= 16 * value < cell + 1
