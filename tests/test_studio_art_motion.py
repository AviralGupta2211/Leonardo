"""Check kinetic sets and their baked tracks in host Python."""

from math import cos, hypot, pi, sin
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from leonardo.studio import kinetic as k
from leonardo.studio.contacts import audit
from leonardo.studio.inspect_scene import _expected_heroes
from leonardo.studio.pigment import rgb


@pytest.fixture
def build(monkeypatch):
    """Capture geometry and every key at the boundary to Blender."""
    objects = []

    def mesh(name, vertices, faces, mat, position=(0, 0, 0), bevel=0, parent=None):
        data = SimpleNamespace(materials=[mat], polygons=[SimpleNamespace() for _ in faces])
        obj = SimpleNamespace(
            name=name,
            vertices=vertices,
            location=position,
            bevel=bevel,
            data=data,
            rotation_euler=SimpleNamespace(),
            keys={},
            parent=parent,
        )
        objects.append(obj)
        return obj

    def ball(name, center, radius, body, stripe=None, brass=None, parent=None):
        obj = mesh("Hero." + name, [], [], body, center, parent=parent)
        obj.radius = radius
        obj.trim = stripe
        return obj

    def pivot(name, data, position):
        return mesh(name, [], [], None, position)

    def animate(obj, channel, axis, keys):
        obj.keys[channel, axis] = dict(keys)

    def material(name, color, roughness, *args, **kwargs):
        return SimpleNamespace(name=name, color=color, roughness=roughness)

    monkeypatch.setattr(k, "_mesh", mesh)
    monkeypatch.setattr(k, "_object", pivot)
    monkeypatch.setattr(k, "_material", material)
    monkeypatch.setattr(k, "_ball", ball)
    monkeypatch.setattr(k, "_animate", animate)
    monkeypatch.setattr(k, "_tube", Mock())

    def capture(mode, count=None, art=None):
        objects.clear()
        plan = {"family": "kinetic", "subjects": [mode], "hue": "default", "seed": 83}
        if count is not None:
            plan["count"] = count
        if art is not None:
            plan["art"] = art
        view = k.build(SimpleNamespace(frame_end=96), plan)
        heroes = {o.name: o for o in objects if o.name.startswith("Hero.")}
        assert heroes.keys() == _expected_heroes(plan)
        return view, list(heroes.values()), {o.name: o for o in objects}

    return capture


def _audit(mode, heroes, bounds):
    frames = [
        {"frame": f, "heroes": {o.name: {"world_bounds": bounds(o, f)} for o in heroes}}
        for f in range(1, 97)
    ]
    result = audit({"subjects": [mode]}, {"fps": 24, "frames": frames})
    assert result["status"] == "pass", result["counterexamples"]
    return result


@pytest.mark.parametrize("count", [1, 2, 3])
def test_bare_floor_rebounds(build, count):
    art = {"bare_ground": True, "surface": "pale", "eye": "side", "palette": {"bounce": "red"}}
    (target, eye, lens), balls, objects = build("bounce", count, art)
    assert eye[0] == target[0] and eye[2] == target[2] and eye[1] < target[1]
    assert set(objects) == {"Ground", *(o.name for o in balls)}
    k._tube.assert_not_called()
    ground = objects["Ground"]
    assert min(ground.data.materials[0].color) > 0.5
    assert all(z == 0 for _, _, z in ground.vertices[:4])
    for ball in balls:
        body = ball.data.materials[0]
        assert body.color == rgb("red") and body.roughness > 0.5 and not ball.trim
        assert ball.rotation_euler.x == 0
        heights = ball.keys["location", 2]
        assert min(heights.values()) == pytest.approx(ball.radius)
        assert any(f % 1 and z == pytest.approx(ball.radius) for f, z in heights.items())
        x, y, _ = ball.location
        for z in heights.values():
            for offset, size in ((x - target[0], 36), (z - target[2], 36 * 9 / 16)):
                slope = 0.475 * size / lens
                assert abs(offset) + ball.radius * hypot(1, slope) < (y - eye[1]) * slope

    def bounds(ball, frame):
        x, y, _ = ball.location
        z, r = ball.keys["location", 2][frame], ball.radius
        return [x - r, y - r, z - r, x + r, y + r, z + r]

    result = _audit("bounce", balls, bounds)
    for check in result["checks"]:
        for impact in check.get("impacts", []):
            assert impact["support_z_m"] == pytest.approx(0, abs=0.001)


def test_domino_deck_support_and_cascade(build):
    art = {"surface": "green_felt", "eye": "high", "palette": {"domino": "ivory"}}
    (target, eye, _), tiles, objects = build("domino", art=art)
    assert eye[0] < target[0] and eye[1] < target[1] and eye[2] > k._VIEWS["domino"][1][2]
    deck = objects["Deck"]
    felt = deck.data.materials[0]
    r, g, b = felt.color
    assert felt.roughness > 0.85 and g > max(r, b)
    assert deck.location[2] + min(z for _, _, z in deck.vertices) == 0
    top = deck.location[2] + max(z for _, _, z in deck.vertices)
    assert all(tile.data.materials[0].color == rgb("ivory") for tile in tiles)
    assert objects["Ringed pips"].parent is tiles[-1]
    assert max(objects["Ringed pips"].data.materials[0].color) < 0.1
    assert tiles[-1].keys["rotation_euler", 1][96] == pytest.approx(pi / 2)

    def bounds(tile, frame):
        # Rotate the inset rectangle and expand by the actual bevel radius.
        x, y, z = tile.location
        a = tile.keys["rotation_euler", 1][frame]
        radius = tile.bevel
        corners = [
            (u + (radius if u < 0 else -radius), w + (radius if w < 0 else -radius))
            for u, _, w in tile.vertices
        ]
        xs = [x + u * cos(a) + w * sin(a) for u, w in corners]
        zs = [z + w * cos(a) - u * sin(a) for u, w in corners]
        ys = [y + v for _, v, _ in tile.vertices]
        assert min(zs) - radius == pytest.approx(top)
        assert max(abs(p - deck.location[0]) for p in xs) + radius < max(
            u for u, _, _ in deck.vertices
        )
        return [
            min(xs) - radius,
            min(ys),
            min(zs) - radius,
            max(xs) + radius,
            max(ys),
            max(zs) + radius,
        ]

    _audit("domino", tiles, bounds)


def test_padded_bounce_preserves_timing_and_legacy_plan(build):
    view, (old,), objects = build("bounce", 1)
    assert view == k._VIEWS["bounce"]
    assert "Drum" in objects and "Strike pad" in objects
    assert objects["Ground"].data.materials[0].name == "Petrol blue plaster"
    assert old.trim
    art = {"surface": "stone", "palette": {"bounce": "cobalt"}, "bare_ground": False}
    edited, (new,), objects = build("bounce", 1, art)
    assert edited == view and new.keys == old.keys
    assert new.data.materials[0].color == rgb("cobalt")
    pad = objects["Strike pad"]
    assert pad.data.materials[0] is objects["Ground"].data.materials[0]
    assert min(new.keys["location", 2].values()) - new.radius == pytest.approx(
        pad.location[2] + max(z for _, _, z in pad.vertices)
    )


@pytest.mark.parametrize(
    "mode,count,surface",
    [
        ("roll", 2, "pale_wood"),
        ("pendulum", None, "dark_wood"),
        ("bounce", 3, "charcoal"),
        ("domino", None, "dark"),
    ],
)
def test_palette_applies_to_alternating_parts(build, mode, count, surface):
    art = {"palette": {mode: "lavender"}, "surface": surface, "eye": "low"}
    (_, eye, _), heroes, objects = build(mode, count, art)
    assert all(o.data.materials[0].color == rgb("lavender") for o in heroes)
    assert eye[2] < k._view(mode, "side")[1][2]
    finish = objects["Ground"].data.materials[0]
    support = {"bounce": "Strike pad", "roll": "Circular race"}.get(mode, "Deck")
    assert finish in objects[support].data.materials
