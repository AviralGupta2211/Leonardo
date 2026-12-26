"""CPU-only checks for the frozen Fusion splice and its conditional estimator."""

import math
import re
from fractions import Fraction

import pytest

from experiments import alloy_transfer, fusion_shader
from experiments.continuation_shader import source


@pytest.fixture(scope="module")
def fusion():
    table = alloy_transfer.source([0.375] * alloy_transfer.SIZE).encode()
    return fusion_shader.source(table)


@pytest.mark.parametrize("policy", ("full", "uniform", "adaptive"))
def test_full_probability_returns_the_original_bytes(fusion, policy):
    assert source(fusion, policy, 1.0, 2**32 - 1) is fusion
    assert source(fusion, policy, math.nextafter(1.0, 0.0)) is fusion
    assert source(fusion, "full") is fusion


@pytest.mark.parametrize("policy", ("uniform", "adaptive"))
def test_only_the_mode_two_suffix_can_change(fusion, policy):
    program = source(fusion, policy)
    assert program.count(b"kernel void ") == 2
    assert program.count(b"[[buffer(") == fusion.count(b"[[buffer(")
    assert program.count(b"shadow.intersect(") == program.count(b"closest.intersect(") == 1
    assert program.count(b"{") == program.count(b"}")
    # The exact same primary, BSDF and lamp dimensions, MIS and signed detail.
    start = b"float3 trace("
    cap = b"        if(depth==n) break;\n"
    next_hit = b"        uint obj=hit.instance_id;"
    kernel = b"kernel void fusion_trace("
    assert program.startswith(fusion[: fusion.index(start)])
    prefix = fusion[fusion.index(start) : fusion.index(cap) + len(cap)]
    assert b"L+=T*k;" in prefix and b"if(depth==1) albedo+=priorDelta*k;" in prefix
    assert b"return L+T*shot[20].xyz;" in prefix
    assert prefix in program
    gate = program.split(cap)[1].split(next_hit)[0]
    assert gate.startswith(b"        if(mode==2u && depth==2u && !guidesOnly) {")
    assert b"if(coin>=tickets) return L;\n                T*=65536.0f/float(tickets);" in gate
    assert b"pairSample" not in gate and b"prior=" not in gate and b"albedo" not in gate
    suffix = fusion[fusion.index(next_hit) : fusion.index(kernel)]
    assert suffix in program
    # Trace and display interfaces, camera, guide-only path, all four stores and AgX.
    loop = b"    for(uint s=0;s<spec.z;s++)"
    assert fusion[fusion.index(kernel) : fusion.index(loop)] in program
    sample = fusion[fusion.index(loop) : fusion.index(b"guide,false);") + len(b"guide,false);")]
    assert sample in program.replace(b"path.trace(", b"trace(")
    film = fusion[fusion.index(b"    float inv=1.0f/float(spec.z);") :]
    assert program.replace(b"path.trace(", b"trace(").endswith(film)


def test_seed_changes_only_the_integer_event(fusion):
    for policy in ("uniform", "adaptive"):
        first = source(fusion, policy, coin_seed=0)
        other = source(fusion, policy, coin_seed=4294967295)
        assert first == source(fusion, policy)
        assert first != other
        assert first.replace(b"eventKey^0u", b"eventKey^4294967295u") == other
        assert b"uint eventKey=scramble(pixelIndex+0x9e3779b9u*(s+1u));" in first
        assert b"uint coin=scramble(eventKey^0u)>>16;" in first
        assert b"uint key=scramble(p+seed*2147483u);" in first
        assert b"Continuation path={p" in first
        assert first.count(b"uint coin=") == 1


def _tickets(program):
    return int(re.search(rb"uint tickets=(\d+)u;", program)[1])


def _check_mean(tickets):
    # Count every possible high word. Average the two branches with exact rationals.
    count = sum(coin < tickets for coin in range(65536))
    assert 0 < count == tickets <= 65536
    prefix = Fraction(17, 13)
    for delta in (0, Fraction(1, 2**20), Fraction(701, 3), Fraction(-1, 7)):
        kept = prefix + delta * Fraction(65536, tickets)
        mean = (count * kept + (65536 - count) * prefix) / 65536
        assert mean == prefix + delta


@pytest.mark.parametrize(
    "probability,tickets",
    [(5e-324, 1), (1 / 65536, 1), (0.1, 6554), (0.5, 32768), (65535 / 65536, 65535)],
)
def test_uniform_coin_uses_exact_quantized_probability(fusion, probability, tickets):
    program = source(fusion, "uniform", probability)
    assert b"pilot" not in program and b"if(s==0u)" not in program
    assert _tickets(program) == tickets
    assert tickets - 1 < probability * 65536 <= tickets
    _check_mean(tickets)


def test_pilot_covers_returned_tail_including_terminal_lamp_and_sky(fusion):
    program = source(fusion, "adaptive", 0.25)
    assert b"Continuation path={p,float3(0),false};" in program
    assert b"if(s==0u) {\n                pilot=L;\n                reached=true;" in program
    assert b"reached=true;\n                tickets=65536u;\n            } else {" in program
    assert b"if(tickets<65536u)" in program
    assert b"float3 risk=pilot+abs(T);" in program
    assert b"float peak=max(risk.x,max(risk.y,risk.z));" in program
    assert b"all(isfinite(risk)) ? saturate(peak) : 1.0f" in program
    assert b"tickets+=uint(ceil(float(65536u-tickets)*boost));" in program
    assert (
        b"guide,false);\n        if(s==0u && path.reached) path.pilot=abs(color-path.pilot);"
        in program
    )
    # An incomplete pilot has zero tail. A bright prefix alone earns no boost.
    floor = _tickets(program)
    assert floor == 16384
    for before, after, throughput, expected in (
        (None, 20, 0, floor),
        (20, 20, 0, floor),
        (20, 20, 0.25, 28672),
        (20, 20.125, 0.25, 34816),
        (20, 20.125, 2, 65536),
        (0, 1, 0, 65536),
    ):
        tail = abs(after - before) if before is not None else 0
        boost = min(1, tail + abs(throughput))
        tickets = floor + math.ceil((65536 - floor) * boost)
        assert floor <= tickets == expected <= 65536
        _check_mean(tickets)


def test_adaptive_rounds_the_boost_against_remaining_tickets(fusion):
    # Different dominant channels in the pilot and current throughput. Both the
    # original floor and the extra ticket count land between integer thresholds.
    floor = _tickets(source(fusion, "adaptive", 0.1))
    assert floor == 6554
    pilot = (Fraction(1, 8), 0, 0)
    throughput = (0, Fraction(1, 16), 0)
    boost = max(abs(d) + abs(t) for d, t in zip(pilot, throughput, strict=True))
    tickets = floor + math.ceil((65536 - floor) * boost)
    assert tickets == 13927
    _check_mean(tickets)


@pytest.mark.parametrize("policy", ("full", "uniform", "adaptive"))
def test_frozen_program_rejects_drift_but_preserves_calibration(fusion, policy):
    for damaged in (
        b"",
        fusion + b"\n",
        fusion.replace(b"if(depth==n) break;", b""),
        fusion.replace(b"uint n=1+min(mode,3u);", b"uint n=2;"),
        fusion.replace(b"guide+=base.xyz;", b"guide+=0;"),
        fusion.replace(b"0.375000000h", b"", 1),
        source(fusion, "uniform"),
    ):
        with pytest.raises(ValueError, match="Fusion"):
            source(damaged, policy)
    different = fusion.replace(b"0.375000000h", b"0.125000000h")
    assert source(different, policy) == source(fusion, policy).replace(
        b"0.375000000h", b"0.125000000h"
    )


@pytest.mark.parametrize("p", [False, True, 0.0, -0.1, 1.01, math.nan, math.inf, -math.inf, "0.5"])
def test_invalid_probability(fusion, p):
    with pytest.raises(ValueError, match="probability"):
        source(fusion, "adaptive", p)


@pytest.mark.parametrize("seed", [-1, 2**32, 0.5, True, "1"])
def test_invalid_coin_seed(fusion, seed):
    with pytest.raises(ValueError, match="coin_seed"):
        source(fusion, "uniform", coin_seed=seed)


def test_invalid_program_or_policy(fusion):
    with pytest.raises(ValueError, match="Fusion"):
        source(fusion.decode(), "uniform")
    with pytest.raises(ValueError, match="policy"):
        source(fusion, "unknown", 1.0)
