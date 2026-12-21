"""Put Veto's generated light loop into Fusion's calibrated paired HDR program."""

from . import fusion_shader, relay_shader, veto_shader
from .lathe_schema import require

VARIANTS = ("identity", "selective", "strong", "indirect", "midpoint", "exact")


def _parts(data):
    """Separate pre-trace declarations and direct lighting from the immutable path."""
    trace = b"float3 trace(instance_acceleration_structure scene,"
    start = b"        origin+=dir*limit+offset*ng;\n"
    end = b"        bool glossy=pairSample(key,s,dim+6)"
    require(all(data.count(k) == 1 for k in (trace, start, end)), "Unexpected trace structure")
    i, j, k = data.index(trace), data.index(start) + len(start), data.index(end)
    require(i < j < k and data[j:k].count(b"shadow.intersect(") == 1, "Unexpected light loop")
    return data[:i], data[i:j], data[j:k], data[k:]


def source(table: bytes, variant: str) -> bytes:
    """Use the same Fusion guides and full signed detail at both path budgets."""
    require(variant in VARIANTS, "Unknown Kernel3 variant")
    relay = relay_shader.source(table, "tangent")
    prefix, path, lights, tail = _parts(relay)
    header, before, loop, after = _parts(veto_shader.source(relay, variant))
    require(
        header.startswith(prefix) and before == path and after == tail,
        "Veto changed outside direct lighting",
    )
    fusion = fusion_shader.source(table)
    base, guided, original, display = _parts(fusion)
    require(prefix == base and original == lights, "Incompatible Fusion light loop")
    result = header + guided + loop + display
    require((result == fusion) == (variant == "identity"), "Unexpected Fusion identity")
    return result
