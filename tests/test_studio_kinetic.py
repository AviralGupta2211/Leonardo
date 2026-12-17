"""Physical and camera checks for the studio builder, all in host Python."""

from itertools import pairwise, product
from math import cos, hypot, pi, sin, sqrt, tau
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from leonardo.studio import kinetic as k
from leonardo.studio.language import interpret, validate


@pytest.mark.parametrize("drop", k._DROPS)
def test_ballistic_flights_and_restitution(drop):
    *_, height, lead = drop
    flights = list(k._flights(height, lead))
    assert flights[0][1] == pytest.approx(sqrt(2 * height / 9.81) - lead)
    assert k._clearance(flights, 0) == pytest.approx(height - 9.81 * lead**2 / 2)
    for i, (a, b) in enumerate(flights):
        apex = (a + b) / 2
        assert k._clearance(flights, apex) == pytest.approx(height * 0.92 ** (2 * i))
        assert k._clearance(flights, b) == pytest.approx(0)
        if i:
            assert a == flights[i - 1][1]
    assert k._clearance(flights, flights[-1][1] + 1) == 0


@pytest.mark.parametrize("count", [2, 24, 96, 240])
def test_contact_keys_keep_all_frame_centres(count):
    duration = (count - 1) / 24
    for *_, height, lead in k._DROPS:
        flights = list(k._flights(height, lead))
        contacts = [end for _, end in flights if 0 < end < duration]
        keys = k._samples(duration, contacts)
        frames, times = zip(*keys)
        assert list(frames) == sorted(set(frames))
        assert 1 == frames[0] < frames[-1] == count
        assert set(range(1, count + 1)) <= set(frames)
        assert set(contacts) <= set(times)
        assert all(k._clearance(flights, t) >= 0 for t in times)


def test_cradle_alternates_at_contact_and_loses_speed():
    swings = list(k._transfers(10))
    assert k._period(k._STRING, 0) == pytest.approx(tau * sqrt(k._STRING / 9.81))
    assert k._cradle(swings, 0)[0] > k._cradle(swings, 1 / 24)[0] > 0
    dt = 1e-5
    for i, (start, end, amplitude) in enumerate(swings):
        apex = k._cradle(swings, (start + end) / 2)
        expected = (0, -amplitude) if i % 2 else (amplitude, 0)
        assert apex == pytest.approx(expected)
        assert k._cradle(swings, end) == (0, 0)
        incoming = k._STRING * max(map(abs, k._cradle(swings, end - dt))) / dt
        drop = k._STRING * (1 - cos(amplitude))
        assert incoming**2 == pytest.approx(2 * 9.81 * drop, rel=0.0005)
        if i < len(swings) - 1:
            outgoing = k._STRING * max(map(abs, k._cradle(swings, end + dt))) / dt
            assert outgoing / incoming == pytest.approx(0.97, rel=0.0001)
    for frame in range(240):
        left, right = k._cradle(swings, frame / 24)
        assert left >= 0 >= right
        assert left * right == 0


@pytest.mark.parametrize("lane", k._LANES)
def test_rolling_contact_is_stationary_and_energy_is_conserved(lane):
    _, _, track, radius, amplitude, _ = lane
    arm = track - radius
    dt = 1e-5
    speeds = []
    for frame in range(240):
        t = frame / 24
        angle, _ = k._roll(lane, t)
        a, spin_a = k._roll(lane, t - dt)
        b, spin_b = k._roll(lane, t + dt)
        v = arm * (b - a) / (2 * dt)
        omega = (spin_b - spin_a) / (2 * dt)
        assert v - omega * radius == pytest.approx(0, abs=1e-9)
        # Translational and rotational kinetic energy per unit mass.
        kinetic = v**2 / 2 + radius**2 * omega**2 / 5
        potential = 9.81 * arm * (1 - cos(angle))
        assert kinetic + potential == pytest.approx(9.81 * arm * (1 - cos(amplitude)), rel=0.0006)
        assert abs(track * sin(angle)) < 2.08
        speeds.append(v)
    assert min(speeds) < 0 < max(speeds)


def _tile_gap(a, b):
    """Measure corner-to-rectangle distance in each tile's frame, including fillets."""
    h, w = k._HEIGHT - 2 * k._FILLET, k._THICKNESS - 2 * k._FILLET

    def distances(spacing, angle, other):
        for x, z in product((-w, 0), (0, h)):
            dx = spacing + x * cos(angle) + z * sin(angle)
            dz = z * cos(angle) - x * sin(angle)
            u = dx * cos(other) - dz * sin(other)
            v = dx * sin(other) + dz * cos(other)
            yield hypot(max(-w - u, u, 0), max(-v, v - h, 0))

    return min(*distances(-k._PITCH, a, b), *distances(k._PITCH, b, a)) - 2 * k._FILLET


def test_dominoes_only_tip_after_contact():
    assert k._dominoes(0) == [0] * k._COUNT
    for i in range(1, k._COUNT):
        t = i * k._STEP
        before, at, after = (k._dominoes(t + dt) for dt in (-0.001, 0, 0.001))
        assert before[i] == 0
        assert _tile_gap(before[i - 1], before[i]) > 0
        assert at[i:] == pytest.approx([0] * (k._COUNT - i))
        assert _tile_gap(at[i - 1], at[i]) == pytest.approx(0)
        assert after[i] > 0
    for i in range(201):
        angles = k._dominoes(k._FINISH * i / 200)
        for a, b in pairwise(angles):
            gap = _tile_gap(a, b)
            assert gap >= -1e-10
            if b > 1e-10:
                assert gap == pytest.approx(0)
    assert k._dominoes(k._FINISH)[-1] == pytest.approx(pi / 2)
    assert k._dominoes(k._FINISH + 1) == pytest.approx(k._dominoes(k._FINISH))


@pytest.mark.parametrize("count", [2, 41, 42, 45, 96, 240])
def test_cascade_interpolation_and_endpoints(count):
    poses = list(k._cascade((count - 1) / 24))
    assert poses[0][0] == 1 and poses[-1][0] == count
    assert poses[0][1][0] < poses[-1][1][0]
    frames = dict(poses)
    for frame in range(2, count + 1):
        assert frames[frame] != pytest.approx(frames[frame - 1])
    if count >= 42:
        assert frames[count - 1][-1] < pi / 2
        assert frames[count][-1] == pytest.approx(pi / 2)
    for (f, a), (g, b) in pairwise(poses):
        assert 0 < g - f <= 1
        assert all(x <= y + 1e-10 for x, y in zip(a, b))
        for left, right in pairwise([(x + y) / 2 for x, y in zip(a, b)]):
            if right > 1e-10:
                assert abs(_tile_gap(left, right)) < 0.001


def _envelope(mode):
    """Centres and radii covering the action, including extrema between frames."""
    if mode == "bounce":
        for x, y, pad, radius, height, _ in k._DROPS:
            for lift in (0, height):
                yield x, y, pad + radius + lift, radius
    elif mode == "pendulum":
        for side, angle in product((-1, 1), (0, k._RELEASE)):
            x = 4 * k._BOB + k._STRING * sin(angle)
            yield side * x, 0, k._PIVOT - k._STRING * cos(angle), k._BOB
        for x, y in product((-2.04, 2.04), (-0.4, 0.4)):
            yield x, y, k._PIVOT, 0.055
    elif mode == "roll":
        for y, low, track, r, amplitude, _ in k._LANES:
            for i in range(-40, 41):
                a = i * amplitude / 40
                yield (track - r) * sin(a), y, low + track - (track - r) * cos(a), r
    else:
        for i in (0, k._COUNT - 1):
            for j in range(41):
                a = pi / 2 * j / 40
                for x, y, z in product((-k._BASE, 0), (-k._WIDTH / 2, k._WIDTH / 2), (0, k._ARM)):
                    u = k._domino_x(i) + x * cos(a) + z * sin(a)
                    v = k._DECK + k._FILLET - x * sin(a) + z * cos(a)
                    yield u, y, v, k._FILLET


@pytest.mark.parametrize("mode", ["bounce", "roll", "pendulum", "domino"])
def test_composition_survives_camera_travel(mode):
    target, eye, lens = k._VIEWS[mode]
    assert len(target) == len(eye) == 3
    assert all(isinstance(v, float) for v in (*target, *eye, lens))
    dx, dy, dz = (e - t for e, t in zip(eye, target))
    # Match the studio's largest move in each direction, including the ±12°
    # requested orbit and the longer full-speed path.
    moves = [(0, 0.88, 0), (0, 1, -0.052), (0, 1, 0.052)]
    moves.extend((a, 1, 0) for a in (-0.38, -pi / 15, 0, pi / 15, 0.38))
    for orbit, scale, pan in moves:
        shift = pan * hypot(dx, dy, dz) / hypot(dx, dy)
        x = scale * (dx * cos(orbit) - dy * sin(orbit)) - shift * dy
        y = scale * (dx * sin(orbit) + dy * cos(orbit)) + shift * dx
        z = scale * dz
        horizontal, distance = hypot(x, y), hypot(x, y, z)
        for px, py, pz, radius in _envelope(mode):
            u, v, w = px - target[0] - shift * dy, py - target[1] + shift * dx, pz - target[2]
            along = (x * u + y * v) / horizontal
            right = (x * v - y * u) / horizontal
            up = (horizontal * w - z * along) / distance
            depth = distance - (horizontal * along + z * w) / distance
            # Signed distance to each frustum plane, allowing a 2.5% border.
            for offset, size in ((right, 36), (up, 36 * 9 / 16)):
                slope = 0.475 * size / lens
                assert abs(offset) + radius * hypot(1, slope) < slope * depth


def test_explicit_ball_count():
    assert k.ball_count("a bouncing red ball", "bounce") == 1
    assert k.ball_count("two blue bouncing balls", "bounce") == 2
    assert k.ball_count("bouncing spheres", "bounce") == 3
    assert k.ball_count("rolling marble", "roll") == 1
    with pytest.raises(ValueError):
        interpret("three rolling balls")


@pytest.mark.parametrize(
    ("brief", "builder"), [("one bouncing ball", "_bounce"), ("one rolling marble", "_rolling")]
)
def test_builder_uses_edited_count(monkeypatch, brief, builder):
    plan = validate(dict(interpret(brief), count=2))
    build_balls = Mock()
    monkeypatch.setattr(k, "_ground", Mock())
    monkeypatch.setattr(k, "_Finishes", Mock())
    monkeypatch.setattr(k, builder, build_balls)
    k.build(SimpleNamespace(frame_end=96), plan)
    assert build_balls.call_args.args[-1] == 2
