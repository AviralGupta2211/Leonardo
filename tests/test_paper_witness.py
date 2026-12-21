"""Synthetic ground renders from an analytic rectangle integral, no renderer required."""

import json
import math

import pytest

from experiments import paper_witness as witness

WIDTH, HEIGHT = 64, 36
CAMERA = [0, 0, 10]
LIGHT = [-3, 0, 5.2, 1.1, 1.2, 60]
PLATE = [-1.25, 0, 1.7, 0.9, 1.5]
SCENE = {
    "name": "sliding card",
    "camera": [CAMERA, CAMERA],
    "light": [LIGHT, LIGHT],
    "ground": "#c8A009",
    "layers": [
        {"id": "a", "color": "#000000", "motion": [PLATE, [0.25, *PLATE[1:]]], "pattern": 1}
    ],
}


def rectangle(x0, x1, y0, y1):
    def corner(x, y):
        a, b = math.hypot(1, x), math.hypot(1, y)
        return (x / a * math.atan(y / a) + y / b * math.atan(x / b)) / 2

    return corner(x1, y1) - corner(x1, y0) - corner(x0, y1) + corner(x0, y0)


def test_quadrature_and_overlapping_blockers():
    light = [0, 0, 4, 8, 8, 1]
    # Both plates occlude the upper half, overlapping in the middle.
    plates = [[-0.25, -0.5, 1, 1.5, 1], [0.5, -1, 2, 3, 2]]
    for blockers, kind, fraction in [
        ([], "lit", 1),
        (plates, "soft", 0.5),
        (plates + [[0, 1.5, 3, 6, 3]], "hard", 0),
    ]:
        value, state, _ = witness.direct((0, 0), light, blockers)
        assert state == kind
        assert value == pytest.approx(fraction * rectangle(-1, 1, -1, 1), abs=2e-6)


def test_frozen_replay_keeps_current_illumination():
    # The plate used to cover exactly half the emitter as seen from the origin.
    initial = CAMERA, [0, 0, 5, 2, 2, 1], [(0.2, 0, 2, 0.4, 1)]
    point = (0, 0)
    live = witness.direct(point, LIGHT, [])
    replay = witness.frozen_direct(point, initial, *live)
    assert replay == pytest.approx(live[0] / 2, abs=1e-8)


def test_interpolation_and_ray_margin():
    scene = dict(SCENE, camera=[CAMERA, [1, -1, 12]], light=[LIGHT, [1, 1, 5, 2, 2, 40]])
    assert witness.pose(scene, 1) == (tuple(CAMERA), tuple(LIGHT), [tuple(PLATE)])
    assert witness.pose(scene, 96)[2][0][0] == 0.25
    camera, light, plates = witness.pose(scene, 20)
    assert camera == pytest.approx((0.104, -0.104, 10.208))
    assert light == pytest.approx((-2.584, 0.104, 5.1792, 1.1936, 1.2832, 57.92))
    assert plates[0][0] == pytest.approx(-1.094)
    # At z=5 a pixel spans 1/16, so the right edge projects to column boundary 40.
    plates = [[0, 0, 5, 1, 1]]
    for i in (1, 31, 39, 40, 41, 62):
        assert witness.ground_hit(i, 18, WIDTH, HEIGHT, CAMERA, plates) is None
    assert witness.ground_hit(42, 18, WIDTH, HEIGHT, CAMERA, plates) == pytest.approx(
        (1.3125, 0.0625)
    )


def test_transfer():
    for b in range(256):
        assert witness.encode(witness.decode(b)) == b
    assert witness.decode(10) == pytest.approx(10 / 3294.6)
    assert witness.encode(0.003) == 10
    assert witness.encode(2) == 255
    assert witness.encode(-1) == 0


def test_high_energy_cap():
    gray = (witness.decode(128),) * 3
    assert witness.shade(gray, 100, math.pi) == (176,) * 3
    assert witness.shade(gray, 0, math.pi) == (witness.encode(gray[0] * 0.34),) * 3


def synthetic(tmp_path, frozen=False):
    scene, raw = tmp_path / "scene.json", tmp_path / "frames.rgb"
    scene.write_text(json.dumps(SCENE))
    # Precompute the unobstructed emitter and the vertical clipping interval.
    grid = []
    for row in range(HEIGHT):
        for col in range(WIDTH):
            x, y = (col - 31.5) / 8, (row - 17.5) / 8
            a, b = (-3.55 - x) / 5.2, (-2.45 - x) / 5.2
            c, d = (-0.6 - y) / 5.2, (0.6 - y) / 5.2
            clear = rectangle(a, b, c, d)
            grid.append((x, y, a, b, max(c, (-0.75 - y) / 1.7), min(d, (0.75 - y) / 1.7), clear))

    def color(irr, noise):
        scale = 0.34 + 60 * irr / math.pi
        # R and G stay in the nonlinear branch, blue stays linear.
        rg = [round((v + 14.025) * scale ** (1 / 2.4) - 14.025) for v in (200, 160)]
        return [min(255, v + noise) for v in (*rg, round(9 * scale))]

    with raw.open("wb") as stream:
        for f in range(96):
            t = f / 95
            card = -1.25 + 1.5 * (3 * t**2 - 2 * t**3)
            shadow = -1.25 if frozen else card
            data = bytearray()
            for x, y, a, b, c, d, clear in grid:
                if abs(x * 0.83 - card) < 0.45 and abs(y * 0.83) < 0.75:
                    data.extend((0, 0, 0))
                    continue
                lo, hi = max(a, (shadow - 0.45 - x) / 1.7), min(b, (shadow + 0.45 - x) / 1.7)
                blocked = rectangle(lo, hi, c, d) if lo < hi and c < d else 0
                data.extend(color(clear - blocked, (f % 5) - 2))
            stream.write(data)
    return scene, raw


def test_cli_accepts_moving_with_texture(tmp_path):
    scene, raw = synthetic(tmp_path)
    out = tmp_path / "report.json"
    args = [str(scene), str(raw), "--width", "64", "--height", "36", "--out", str(out)]
    assert witness.main(args) == 0
    result = json.loads(out.read_text())
    assert str(tmp_path) not in out.read_text()
    assert result["status"] == "pass"
    assert result["frames"] == 96
    assert all(result["grid_counts"][kind] > 0 for kind in ("lit", "soft", "hard"))
    assert result["groups"]["moving"]["outside_tolerance"] == 0
    assert result["frozen_control"]["detected"]
    assert result["frozen_control"]["outside_tolerance"] > 100
    out.write_text("preserve")
    with pytest.raises(SystemExit, match="2"):
        witness.main(args)
    assert out.read_text() == "preserve"


def test_rejects_frozen_shadows_with_live_card(tmp_path):
    scene, raw = synthetic(tmp_path, frozen=True)
    result = witness.inspect(scene, raw, WIDTH, HEIGHT)
    assert result["status"] == "fail"
    assert "moving" in result["failed_groups"]
    group = result["groups"]["moving"]
    assert group["outside_tolerance"] == group["samples"] > 100


def test_no_shadow_signal_is_inconclusive(tmp_path):
    scene, raw = tmp_path / "scene", tmp_path / "raw"
    scene.write_text(json.dumps(dict(SCENE, ground="#000000")))
    raw.write_bytes(bytes(16 * 9 * 3 * 96))
    result = witness.inspect(scene, raw, 16, 9)
    assert result["status"] == "inconclusive"
    assert not result["frozen_control"]["detected"]
    assert result["groups"]["moving"]["samples"] == 0


@pytest.mark.parametrize("width,height,delta", [(16, 8, 0), (16, 9, -1), (16, 9, 1), (0, 0, 0)])
def test_reject_bad_dimensions_or_length(tmp_path, width, height, delta):
    raw = tmp_path / "raw"
    raw.write_bytes(bytes(width * height * 3 * 96 + delta))
    with pytest.raises(ValueError):
        witness.inspect(tmp_path / "scene", raw, width, height)
