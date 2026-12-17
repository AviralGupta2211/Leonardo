"""Opt-in sand transport for the locked 24 fps dune shot, in world metres.

Usable directly by the worker or as leonardo.studio.drift_grains. Each
disconnected triangle represents the short exposure of a backlit grain.
"""

from array import array
from math import cos, sin, tau
from random import Random
from typing import NamedTuple


class _Batch(NamedTuple):
    name: str
    count: int
    launch: tuple[int, int]
    lifetime: tuple[int, int]
    lift: tuple[float, float]
    speed: float
    color: tuple[float, float, float]


# Overlapping populations, from the long-lived fines to short surface hops.
_BATCHES = (
    _Batch("Feather", 2400, (46, 58), (27, 37), (0.23, 0.76), 1.82, (4.6, 1.75, 0.43)),
    _Batch("Veil", 3960, (46, 62), (22, 32), (0.10, 0.51), 1.55, (3.8, 1.12, 0.19)),
    _Batch("Spindrift", 3240, (49, 66), (16, 26), (0.05, 0.32), 1.36, (4.3, 1.48, 0.28)),
    _Batch("Grains", 1920, (48, 72), (9, 17), (0.03, 0.15), 1.14, (2.6, 0.73, 0.12)),
)
_FRAMES = range(46, 93, 2)
_BASIS = 64


class _Flight(NamedTuple):
    start: float
    duration: float
    x: float
    y: float
    z: float
    travel: float
    dy: float
    dz: float
    lift: float
    crosswind: float
    phase: float
    size: float


def _flights(batch, ridge, height):
    rng = Random(2417 + batch.count)
    for _ in range(batch.count):
        start = rng.uniform(*batch.launch)
        duration = min(rng.uniform(*batch.lifetime), 92 - start)
        # The launch zone travels with the gust. Soften both ends and vary
        # the impulse along the lip, with small clusters of stronger lift.
        origin = rng.uniform(-0.87, 2.68) + rng.uniform(-0.38, 0.38)
        x = origin - 0.054 * (start - 46)
        y, z = ridge(x)
        wind = 1 + 0.16 * sin(4.7 * origin) + 0.09 * sin(9.3 * origin + 1.1)
        lift = rng.uniform(*batch.lift) * wind
        travel = batch.speed * rng.uniform(0.72, 1.27) * duration / 24
        end_x = x - travel
        end_y = ridge(end_x)[0] + rng.uniform(-0.03, 0.03)
        yield _Flight(
            start,
            duration,
            x,
            y,
            z,
            travel,
            end_y - y,
            height(end_x, end_y) - z,
            lift,
            rng.uniform(-0.65, 0.65) * lift,
            rng.random() * tau,
            rng.uniform(0.69, 1.20),
        )


def _pose(grain, frame):
    """Return centre and exposure scale. Resting faces have zero area."""
    age = frame - grain.start
    t = min(1.0, max(0.0, age / grain.duration))
    arc = 4 * t * (1 - t)
    # Downwind acceleration, lateral dispersion and weak, independent
    # fluctuations. The endpoints stay pinned to the sampled surface.
    flutter = arc * sin(grain.phase + tau * t)
    along = t - 0.04 * arc
    x = grain.x - grain.travel * along
    y = grain.y + grain.dy * along + grain.crosswind * (arc + 0.18 * flutter)
    z = grain.z + grain.dz * along + grain.lift * (arc + 0.09 * flutter)
    fade = min(1.0, max(0.0, age / 2), (1 - t) * 3.0)
    return x, y, z, grain.size * fade


def _vertices(flights, frame):
    # The fixed camera looks along +Y. Taper the footprint along the wind
    # and pitch it up at takeoff, then down as the grains settle. At 720p
    # one metre spans about 218 pixels, so a typical face covers ~3 px².
    for grain in flights:
        x, y, z, scale = _pose(grain, frame)
        angle = (
            0.3 + 0.18 * sin(grain.phase) + 0.95 * ((frame - grain.start) / grain.duration - 0.5)
        )
        dx, dz = 0.005 * scale * cos(angle), 0.005 * scale * sin(angle)
        yield x - 2 * dx, y, z - 2 * dz
        yield x + dx + 0.9 * dz, y, z + dz - 0.9 * dx
        yield x + dx - 0.9 * dz, y, z + dz + 0.9 * dx


def _material(name, color):
    import bpy

    # Camera-only sunlit radiance. Coverage fades geometrically, avoiding
    # translucent layers and stochastic transparency at grain intersections.
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    if hasattr(mat, "cycles") and hasattr(mat.cycles, "emission_sampling"):
        mat.cycles.emission_sampling = "NONE"
    tree = mat.node_tree
    tree.nodes.clear()
    glow = tree.nodes.new("ShaderNodeEmission")
    glow.inputs["Color"].default_value = (*color, 1)
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    output.location = (240, 0)
    tree.links.new(glow.outputs[0], output.inputs["Surface"])
    return mat


def _animate(scene, batch, flights):
    import bpy

    name = "Gust." + batch.name
    mesh = bpy.data.meshes.new(name)
    faces = [(i, i + 1, i + 2) for i in range(0, 3 * len(flights), 3)]
    mesh.from_pydata(list(_vertices(flights, _BASIS)), [], faces)
    mesh.update()
    mesh.materials.append(_material(name, batch.color))
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    obj.visible_shadow = obj.visible_diffuse = obj.visible_glossy = False
    obj.visible_transmission = obj.visible_volume_scatter = False

    # Adjacent relative poses crossfade at odd frames. The expanded peak
    # doubles as the basis. Key storage scales linearly with grain count.
    obj.shape_key_add(name="Basis", from_mix=False)
    for frame in _FRAMES:
        if frame == _BASIS:
            continue
        key = obj.shape_key_add(name=f"Frame {frame}", from_mix=False)
        coords = array("f", (c for p in _vertices(flights, frame) for c in p))
        key.data.foreach_set("co", coords)
        for when, value in ((frame - 2, 0), (frame, 1), (frame + 2, 0)):
            key.value = value
            key.keyframe_insert("value", frame=when)
    for frame, hidden in ((1, True), (46, False), (92, True)):
        obj.hide_render = hidden
        obj.keyframe_insert("hide_render", frame=frame)
    return obj


def _cloud(batch, ridge, height, fine):
    if not fine:
        return batch, list(_flights(batch, ridge, height))
    # Preserve expected projected area. A triangle at half linear scale
    # intercepts one fourth as much light. Four independent paths occupy
    # that area in expectation before occlusion. Blend the proxy radiance
    # toward an assumed sky value for partially transmitting fine dust.
    sky = (0.95, 1.27, 2.0)
    color = tuple(0.46 * c + 0.54 * s for c, s in zip(batch.color, sky, strict=True))
    dense = batch._replace(count=4 * batch.count, color=color)
    return dense, [p._replace(size=p.size / 2) for p in _flights(dense, ridge, height)]


def build(scene, ridge, height, *, fine=False):
    """Link four editable gust meshes. Only frames 46–91 are visible."""
    return [_animate(scene, *_cloud(batch, ridge, height, fine)) for batch in _BATCHES]
