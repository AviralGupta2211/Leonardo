"""Small CPU checks for paired Relay visibility sampling and work diagnostics."""

import math
import re
import struct

import pytest

from experiments import alloy_transfer, relay_shader
from experiments import veto_shader as veto


@pytest.fixture(scope="module")
def calibrated():
    n = alloy_transfer.SIZE
    return alloy_transfer.source([i / n for i in range(n)]).encode()


@pytest.fixture(scope="module", params=("joint", "tangent"))
def relay(calibrated, request):
    return relay_shader.source(calibrated, request.param)


def kernels(shader):
    return re.findall(rb"kernel void [^{]+\{", shader)


def test_paired_proposals_continuations_and_display_are_intact(relay):
    variants = {v: veto.source(relay, v) for v in veto.VARIANTS}
    assert variants.pop("identity") is relay
    assert len(set(variants.values())) == len(variants)
    header, original = relay.split(b"float3 trace(")
    before, rest = original.split(b"        uint dim=1+8*depth;")
    proposal, _ = rest.split(b"            if(shadow.intersect")
    continuation = original[original.index(b"        bool glossy=") :]
    for name, shader in variants.items():
        assert shader.startswith(header)
        assert shader.split(b"float3 trace(")[1].startswith(before)
        assert proposal in shader
        assert shader.endswith(continuation)
        assert b"vetoWork" not in shader
        assert shader.count(b"shadow.intersect(") == shader.count(b"closest.intersect(") == 1
        assert shader.count(b"weight(pdf,r.w)/pdf") == 1
        if name == "exact":
            assert b"vetoPhase" not in shader
            continue
        assert shader.count(veto.SHADOW.read_bytes()) == 1
        assert (b"vetoScale=256.0f" in shader) == (name == "selective")
        for flag in ("Uniform", "Indirect", "Midpoint"):
            assert (f"veto{flag}=true;".encode() in shader) == (name == flag.lower())


def test_reject_unknown_duplicate_stale_or_already_thinned(calibrated):
    relay = relay_shader.source(calibrated, "joint")
    for bad in (
        b"",
        calibrated,
        relay * 2,
        relay.replace(b"ringTable", b"noCalibration"),
        relay.replace(b"j<4;", b"j<5;"),
        relay.replace(b"s<spec.z", b"s<=spec.z"),
        relay.replace(b"if(depth==n) break;", b""),
        relay.replace(b"albedo+=", b"albedo-="),
        relay.replace(b"color-albedo", b"color"),
        relay.replace(b"relay_display", b"other"),
        veto.source(relay, "exact"),
        veto.source(relay, "selective"),
        veto.instrument(relay, "identity"),
    ):
        with pytest.raises(ValueError, match="calibrated Relay"):
            veto.source(bad, "selective")
    with pytest.raises(ValueError, match="variant"):
        veto.source(relay, "bad")
    with pytest.raises(ValueError, match="diagnostic"):
        veto.instrument(relay, "identity", "bad")


def test_exact_pruning_checks_both_float_accumulators(relay):
    shader = veto.source(relay, "exact")
    test = shader.index(b"if(all(nextL==L) && all(nextDetail==albedo)) continue;")
    assert shader.index(b"nextL+=T*r.xyz*k;") < test < shader.index(b"shadow.intersect(")
    assert shader.index(b"nextDetail+=(r.xyz-response(smoothSurface,wi).xyz)*k;") < test
    assert shader.index(b"shadow.intersect(") < shader.index(b"L=nextL;")
    assert shader.index(b"shadow.intersect(") < shader.index(b"albedo=nextDetail;")

    def rounded(x):
        return struct.unpack("f", struct.pack("f", x))[0]

    # Same tiny direct change can disappear after a bright reflection and
    # remain representable in the (possibly still empty) signed detail film.
    tiny = 2.0**-28
    assert rounded(1 + tiny) == 1 and rounded(-1 - tiny) == -1
    assert rounded(0 - tiny) != 0


GRID = 1 << 16


def tickets(raw, detail, scale):
    bound = max(abs(raw), abs(detail), abs(raw - detail))
    return math.ceil(min(1, max(1 / 16, bound * scale)) * GRID)


def test_four_light_rotation_exact_marginals_and_query_budget():
    metal = veto.SHADOW.read_text()
    assert "uint tickets=uint(ceil(probability*65536.0f));" in metal
    assert "bool query=vetoPhase<tickets;" in metal
    assert "vetoPhase=(vetoPhase-tickets)&65535u;" in metal
    # Include a tiny light, two unequal fractional probabilities and a
    # guaranteed highlight. Enumerate the discrete phase, no random test.
    counts = [0] * 4
    widths = [GRID // 16, 29003, GRID, 54257]
    lo, rem = divmod(sum(widths), GRID)
    for phase in range(GRID):
        queries = 0
        for j, width in enumerate(widths):
            take = phase < width
            counts[j] += take
            queries += take
            phase = (phase - width) & 65535
        assert lo <= queries <= lo + bool(rem)
    assert counts == widths
    # Uniform takes exactly three if all four proposals pass the horizons.
    assert "if(vetoUniform) probability=0.75f;" in metal
    for phase in (0, 1, 16383, 16384, 49152, 65535):
        assert sum((phase - j * 49152) % GRID < 49152 for j in range(4)) == 3


def test_stratified_prefixes_for_stable_light_intervals(relay):
    shader = veto.source(relay, "indirect")
    assert b"uint stratum=((s&1u)<<2)|(s&2u)|((s&4u)>>2);" in shader
    assert b"uint vetoPhase=(shift+(stratum<<29))>>16;" in shader
    assert b"if((vetoIndirect && !depth)" in shader
    assert b"if(measure && !vetoIndirect)" in shader
    assert shader.index(b"shadow.intersect(") < shader.index(b"if(vetoIndirect && measure)")
    for shift in (0, 1, 0x738992AB, 0xFFFFFFFF):
        phases = []
        for s in range(8):
            stratum = ((s & 1) << 2) | (s & 2) | ((s & 4) >> 2)
            phase = ((shift + (stratum << 29)) & 0xFFFFFFFF) >> 16
            phases.append(phase)
            n = len(phases)
            if n in (2, 4, 8):
                for start in (0, 1931, 62897):
                    bins = sorted(((u - start) % GRID) * n // GRID for u in phases)
                    assert bins == list(range(n))


@pytest.mark.parametrize("scale", (64, 256))
def test_signed_energy_bound_and_corrected_linear_mean(scale):
    shader = veto.SHADOW.read_text()
    assert "bound=max(bound,max(abs(detail),abs(direct-detail)))" in shader
    assert "float invP=65536.0f/float(tickets);" in shader
    assert "0.5f+(blocked ? -0.5f : 0.5f)*invP : invP;" in shader
    assert "L+=direct*gain;" in shader and "if(measure) albedo+=detail*gain;" in shader
    assert "if(blocked && (!vetoMidpoint || tickets==65536u)) continue;" in shader
    assert "else if(!vetoMidpoint)" in shader
    # The smooth contribution alone can force a full query.
    assert tickets(0.4 / scale, -0.7 / scale, scale) == GRID
    for raw, detail in ((0, 0), (1e-8, 0), (0.001371, -0.0004), (0.005, 0.004), (15, -4)):
        p = tickets(raw, detail, scale) / GRID
        assert 1 / 16 <= p <= 1
        for value in (raw, detail, raw - detail):
            if p < 1:
                assert abs(value / p) <= 1 / scale
            for visible in (0, 1):
                for midpoint in (False, True):
                    skipped = 0.5 if midpoint else 0
                    accepted = 1 / p if visible else 0
                    if midpoint:
                        accepted = 0.5 + (0.5 if visible else -0.5) / p
                    mean = (p * accepted + (1 - p) * skipped) * value
                    assert mean == pytest.approx(visible * value, abs=1e-14)


@pytest.mark.parametrize("variant", veto.VARIANTS)
def test_instrument_actual_call_sites_and_bypass_only_diagnostics(relay, variant):
    beauty = veto.source(relay, variant)
    assert b"relayAgX(rgb,lut)" in beauty and b"filtered[p]=packed_float3(sum/total);" in beauty
    for view in veto.VIEWS:
        shader = veto.instrument(relay, variant, view)
        assert kernels(shader) == kernels(relay)
        assert shader.count(b"vetoWork.z++;\n        auto hit=closest.intersect(") == 1
        assert shader.count(b"float4 r=response(mat,wi);\n            vetoWork.x++;") == 1
        assert shader.count(b"vetoOccluded(shadow.intersect(") == 1
        assert b"work.y++;\n    if(!blocked) work.w++;" in shader
        assert shader.index(b"uint4 vetoWork=0;") < shader.index(b"for(uint s=0;")
        assert shader.index(b"vetoWork.x++") < shader.index(b"shadow.intersect(")
        if variant not in ("identity", "exact"):
            assert shader.index(b"vetoWork.x++") < shader.index(b"if(query)")
            assert shader.index(b"if(query)") < shader.index(b"shadow.intersect(")
        assert (b"float3(vetoWork.xyw)" in shader) == (view == "visibility")
        assert (b"uint(work.z)<<13" in shader) == (view == "wide")
        assert (b"4u*(1u+spec.w)*spec.z>255u" in shader) == (view != "wide")
        assert b"atomic_fetch_or_explicit(errors,2u," in shader
        assert b"atomic_fetch_or_explicit(errors,1u," in shader
        assert b"relayAgX(rgb,lut)" not in shader and b"filtered[p]" not in shader
        assert b"out[3*p]=bytes.r; out[3*p+1]=bytes.g; out[3*p+2]=bytes.b;" in shader


@pytest.mark.parametrize("mode,last", list(enumerate((63, 31, 21, 15))))
def test_limits_and_no_rgb_wrap(mode, last):
    for view in ("work", "visibility"):
        assert max(veto.count_limits(last, mode, view).values()) <= 255
        with pytest.raises(ValueError, match="overflow"):
            veto.count_limits(last + 1, mode, view)
    assert veto.count_limits(256, mode, "wide") == {
        "shadow": 1024 * (1 + mode),
        "closest": 256 * (2 + mode),
    }


def test_diagnostic_totals_and_wide_channel_split():
    rgb = bytes((12, 7, 3, 0, 0, 2, 8, 4, 4))
    assert veto.totals(rgb) == {"eligible": 20, "shadow": 11, "closest": 9}
    assert veto.totals(bytes((12, 7, 3, 8, 4, 4)), "visibility") == {
        "eligible": 20,
        "shadow": 11,
        "visible": 7,
    }
    counts = [(0, 1), (255, 127), (256, 128), (4095, 1279), (4096, 1280)]
    wide = b"".join((s | (c << 13)).to_bytes(3, "little") for s, c in counts)
    assert veto.totals(wide, "wide") == {
        "shadow": sum(s for s, c in counts),
        "closest": sum(c for s, c in counts),
    }
    for bad in (b"", b"12", b"abcd"):
        with pytest.raises(ValueError):
            veto.totals(bad)
    for settings in ((True, 0), (0, 0), (257, 1), (1, -1), (1, 4), (2, 0, "bad")):
        with pytest.raises(ValueError):
            veto.count_limits(*settings)
