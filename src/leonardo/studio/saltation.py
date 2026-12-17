"""Editable, metre-scale wind transport for the 96-frame, 24 fps dune shot.

Importable directly by the Blender worker or as leonardo.studio.saltation.
The sheets approximate integrated scattering along the locked view. The
geometry carries both the large curls and the fine texture through space.
"""

from math import cos, exp, sin
from random import Random
from typing import NamedTuple


class _Sheet(NamedTuple):
    name: str
    left: float
    right: float
    speed: float
    lift: float
    depth: float
    phase: float
    opacity: tuple[tuple[int, float], ...]


# Frame, peak optical coverage. A high leading wisp, a denser body and
# a last low breath from farther down the crest. Never more than three layers.
_SHEETS = (
    _Sheet(
        "Feather",
        -0.65,
        2.88,
        2.18,
        0.89,
        0.44,
        1.1,
        ((46, 0), (54, 0.36), (61, 0.44), (73, 0.20), (86, 0)),
    ),
    _Sheet(
        "Veil",
        -1.35,
        2.95,
        1.87,
        0.62,
        -0.32,
        3.4,
        ((49, 0), (58, 0.50), (65, 0.58), (78, 0.26), (92, 0)),
    ),
    _Sheet(
        "Spindrift",
        -1.46,
        1.97,
        1.55,
        0.34,
        0.16,
        5.2,
        ((55, 0), (63, 0.38), (69, 0.41), (78, 0.16), (87, 0)),
    ),
)
_HOPS = ((46, 0), (53, 0.55), (64, 0.64), (75, 0.35), (86, 0))
_NX, _NV = 80, 20

# Centres on the sheet (u, v), radius in metres and signed turn in radians.
# The high fines roll over a longer fetch than the shallow, broken foot.
_EDDIES = {
    "Feather": (
        (0.15, 0.58, 0.21, 2.6),
        (0.31, 0.40, 0.27, -1.9),
        (0.49, 0.62, 0.32, 2.8),
        (0.65, 0.28, 0.18, -2.1),
        (0.78, 0.49, 0.24, 2.3),
    ),
    "Veil": (
        (0.16, 0.36, 0.22, -2.0),
        (0.29, 0.55, 0.29, 2.8),
        (0.46, 0.30, 0.18, 1.8),
        (0.57, 0.52, 0.25, -2.4),
        (0.73, 0.43, 0.32, 2.6),
        (0.88, 0.29, 0.16, -2.1),
    ),
    "Spindrift": (
        (0.17, 0.40, 0.15, 2.1),
        (0.36, 0.52, 0.18, -2.6),
        (0.49, 0.29, 0.12, 1.7),
        (0.66, 0.45, 0.20, 2.4),
        (0.82, 0.33, 0.14, -2.2),
    ),
}


def _smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def _rolls(layer, u, v, shear):
    # Work in metres at peak shear so a turnover reads as a curl in the
    # air, even on the long, shallow Spindrift mesh. Backtrace the texture
    # through each roll and retain its tangent for the moving vertices.
    width = layer.right - layer.left
    x, z = width * u - shear * v, layer.lift * v
    tx = tz = cloud = 0.0
    for cu, cv, radius, turn in _EDDIES[layer.name]:
        dx = width * (u - cu) - shear * (v - cv)
        dz = layer.lift * (v - cv)
        falloff = exp(-(dx * dx + dz * dz) / radius**2)
        angle = turn * falloff
        cloud += falloff
        tx -= angle * dz
        tz += angle * dx
        c, s = cos(angle), sin(angle)
        x += (c - 1) * dx + s * dz
        z += (c - 1) * dz - s * dx
    return x, z, tx, tz, min(1.0, cloud)


def _sheet(layer, ridge):
    """Return topology, feathering, material coordinates and a moving grid."""
    faces, weights, flow, parcels = [], [], [], []
    peak = max(layer.opacity, key=lambda item: item[1])[0]
    peak_age = (peak - layer.opacity[0][0]) / 24
    shear = 0.60 * layer.speed * peak_age
    for j in range(_NV + 1):
        v = j / _NV
        for i in range(_NX + 1):
            u = i / _NX
            k = len(weights)
            if i and j:
                faces.append((k - _NX - 2, k - _NX - 1, k, k - 1))
            x, z, tx, tz, cloud = _rolls(layer, u, v, shear)
            edge = _smooth(u / 0.15) * _smooth((1 - u) / 0.20)
            edge *= _smooth(v / 0.11) * _smooth((1 - v) / 0.38)
            # A narrow downwind tongue opens into a ragged, rolled crown.
            lead = 0.0
            if layer.name == "Feather":
                lead = 0.48 * _smooth(v / 0.55)
                taper = _smooth(u / 0.32)
                edge *= taper + (1 - taper) * exp(-(((v - 0.59) / 0.14) ** 2))
            lobe = 0.48 + 0.52 * _smooth(1.5 * cloud)
            weights.append(edge * lobe * _smooth((1.03 - z / layer.lift) / 0.40))
            flow.extend((2.0 * x, 4.2 * z, layer.phase))
            origin = layer.left + (layer.right - layer.left) * u
            parcels.append((origin, v, tx, tz, cloud, lead))

    def positions(frame):
        t = (frame - layer.opacity[0][0]) / 24
        spread = 1 - exp(-4.6 * t)
        for origin, v, tx, tz, cloud, lead in parcels:
            # Let the tangent turn the dust as the gust passes. Anchor the
            # lowest row and keep the larger rotation in the material.
            phase = 2.8 * (t - peak_age) + 0.4 * sin(origin + layer.phase)
            roll = spread * _smooth(v / 0.3) * 0.125 * sin(phase)
            travel = layer.speed * t * (0.64 + 0.60 * v) + spread * lead
            x = origin - travel + roll * tx
            y, z = ridge(x)
            wave = 3.7 * (x + 0.76 * layer.speed * t) + layer.phase
            crest = 0.98 + 0.17 * cloud + 0.13 * sin(wave)
            # Initially comb the ridge, then pull the foot free as the
            # source runs dry. Faster fines fan out on both sides in Y.
            lift = layer.lift * spread * (v * crest + 0.22 * max(0, t - 0.62))
            drift = layer.depth * t * (0.15 + v) + 0.06 * spread * v * sin(wave)
            yield x, y + drift, z + lift + roll * tz

    return faces, weights, flow, positions


def _grains(ridge, height):
    """One mesh of short exposure streaks, with ballistic takeoff and landing."""
    rng = Random(412)
    hops, faces, weights = [], [], []
    for _ in range(192):
        start = rng.uniform(46, 73)
        duration = rng.uniform(0.24, 0.48)
        x = rng.uniform(-0.90, 2.75) - (start - 46) * 0.064
        y = ridge(x)[0] - rng.uniform(0, 0.045)
        dx = -duration * rng.uniform(1.5, 2.8)
        dy = duration * rng.uniform(-0.20, 0.35)
        z = height(x, y)
        dz = height(x + dx, y + dy) - z
        hops.append((start, duration, x, y, z, dx, dy, dz, rng.uniform(0.0008, 0.0020)))
        k = len(weights)
        faces.append((k, k + 1, k + 2, k + 3))
        weights.extend((0, rng.uniform(0.45, 1), 0, rng.uniform(0.45, 1)))

    def positions(frame):
        for start, duration, x, y, z, dx, dy, dz, radius in hops:
            u = min(1.0, max(0.0, (frame - start) / (24 * duration)))
            g = 4.905 * duration**2
            fade = _smooth(min(u, 1 - u) * 4)
            # Tangent of the flight arc, integrated over a short shutter.
            step = fade * 0.006 / duration
            cx, cy, cz = x + u * dx, y + u * dy, z + u * (dz + g * (1 - u))
            tx, tz = dx * step, (dz + g * (1 - 2 * u)) * step
            yield cx + tx, cy + dy * step, cz + tz
            yield cx, cy, cz - radius * fade
            yield cx - tx, cy - dy * step, cz - tz
            yield cx, cy, cz + radius * fade

    return faces, weights, None, positions


def _material(name, opacity, textured):
    import bpy

    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"
    elif hasattr(mat, "blend_method"):
        mat.blend_method = "BLEND"
    if hasattr(mat, "cycles") and hasattr(mat.cycles, "emission_sampling"):
        mat.cycles.emission_sampling = "NONE"
    tree = mat.node_tree
    tree.nodes.clear()
    link = tree.links.new

    def node(kind, x, y):
        n = tree.nodes.new("ShaderNode" + kind)
        n.location = (x, y)
        return n

    def product(a, b, x, y):
        n = node("Math", x, y)
        n.operation = "MULTIPLY"
        link(a, n.inputs[0])
        link(b, n.inputs[1])
        return n.outputs[0]

    mask = node("Attribute", -740, 340)
    mask.attribute_name = "Coverage"
    density = mask.outputs["Fac"]
    if textured:
        coords = node("Attribute", -1230, 0)
        coords.attribute_name = "Flow"
        for i, scale in enumerate((1.0, 4.5)):
            y = -370 * i
            noise = node("TexNoise", -1000, y)
            link(coords.outputs["Vector"], noise.inputs["Vector"])
            noise.inputs["Scale"].default_value = scale
            noise.inputs["Detail"].default_value = (3.0, 1.5)[i]
            noise.inputs["Distortion"].default_value = (0.38, 0.12)[i]
            contrast = node("MapRange", -750, y)
            contrast.interpolation_type = "SMOOTHSTEP"
            contrast.clamp = True
            link(noise.outputs["Fac"], contrast.inputs["Value"])
            contrast.inputs["From Min"].default_value = (0.35, 0.30)[i]
            contrast.inputs["From Max"].default_value = (0.56, 0.62)[i]
            contrast.inputs["To Min"].default_value = (0.0, 0.42)[i]
            density = product(density, contrast.outputs[0], -510 + 190 * i, 280 - 140 * i)

    amount = node("Value", -320, 420)
    amount.label = "Gust opacity"
    for frame, value in opacity:
        amount.outputs[0].default_value = value
        amount.outputs[0].keyframe_insert("default_value", frame=frame)

    # Single-scattering approximation for the fixed low sun. Transparent
    # transmission plus warm radiance, without casting light on the dune.
    alpha = product(density, amount.outputs[0], -110, 340)
    clear = node("BsdfTransparent", -120, 80)
    glow = node("Emission", -120, -100)
    glow.inputs["Color"].default_value = (1.0, 0.57, 0.19, 1)
    glow.inputs["Strength"].default_value = 2.65 if textured else 3.1
    mix = node("MixShader", 110, 200)
    link(alpha, mix.inputs[0])
    link(clear.outputs[0], mix.inputs[1])
    link(glow.outputs[0], mix.inputs[2])
    link(mix.outputs[0], node("OutputMaterial", 320, 200).inputs["Surface"])
    return mat


def _animate(scene, name, opacity, geometry):
    import bpy

    faces, weights, flow, positions = geometry
    first, last = opacity[0][0], opacity[-1][0]
    mesh = bpy.data.meshes.new(name)
    # Keep an expanded pose as the editable basis. At launch the sheet
    # occupies a line and every resting streak has zero area.
    peak = max(opacity, key=lambda item: item[1])[0]
    mesh.from_pydata(list(positions(peak)), [], faces)
    mesh.attributes.new("Coverage", "FLOAT", "POINT").data.foreach_set("value", weights)
    if flow is not None:
        mesh.attributes.new("Flow", "FLOAT_VECTOR", "POINT").data.foreach_set("vector", flow)
    mesh.update()
    mesh.materials.append(_material(name, opacity, flow is not None))
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    obj.visible_shadow = obj.visible_diffuse = obj.visible_glossy = False
    obj.visible_transmission = obj.visible_volume_scatter = False

    # Relative snapshots blend adjacent poses without handlers, simulation
    # caches or access to Blender's version-specific Action channel API.
    obj.shape_key_add(name="Basis", from_mix=False)
    for frame in range(first, last + 1):
        if frame == peak:
            continue
        key = obj.shape_key_add(name=f"Frame {frame}", from_mix=False)
        key.data.foreach_set("co", [c for point in positions(frame) for c in point])
        for f, value in ((frame - 1, 0), (frame, 1), (frame + 1, 0)):
            key.value = value
            key.keyframe_insert("value", frame=f)
    for frame, hidden in ((1, True), (first, False), (last, True)):
        obj.hide_render = hidden
        obj.keyframe_insert("hide_render", frame=frame)
    return obj


def build(scene, ridge, height):
    """Link and return four Gust objects, leaving scene settings untouched.

    ridge(x) gives (y, z) and height(x, y) gives z in world metres. Compare
    frames 45 (clear), 54 (lift), 64 (peak), 77 (drift) and 92 (clear).
    """
    objects = [
        _animate(scene, "Gust." + layer.name, layer.opacity, _sheet(layer, ridge))
        for layer in _SHEETS
    ]
    objects.append(_animate(scene, "Gust.Grains", _HOPS, _grains(ridge, height)))
    return objects
