"""Independent camera phase, pitch guard and constrained motion checks."""

import itertools

import pytest


@pytest.fixture(scope="module")
def lab():
    np = pytest.importorskip("numpy")
    pytest.importorskip("cv2")
    from experiments.iris import rail_check, rail_map, ramp

    return np, rail_check, rail_map, ramp


def test_facet_coordinates(lab):
    np, _, geo, _ = lab
    a = np.arange(geo.COUNT) * (2 * np.pi / geo.COUNT)
    points = np.column_stack((39 * np.cos(a), 39 * np.sin(a), np.zeros_like(a)))
    mesh = np.tile(points, (16, 1))
    mesh[: geo.COUNT, 2] = 16
    xyz = geo.centers(mesh)
    assert xyz.shape == (12, 1248, 3)
    assert xyz[0, 0, 2] == pytest.approx(16 * 0.08)
    assert xyz[-1, -1, 0] == pytest.approx((points[0, 0] + points[-1, 0]) / 2)
    with pytest.raises(ValueError):
        geo.centers(mesh[:-1])
    mesh[-1, 0] += 1
    with pytest.raises(ValueError):
        geo.centers(mesh)


def test_camera_translation_does_not_change_pitch(lab):
    np, _, geo, _ = lab
    x = np.arange(geo.COUNT)
    p = np.zeros((3, geo.COUNT, 3))
    p[:, :, 0] = x / 960
    p[:, :, 1] = np.array([0.1, 0.2, 0.3])[:, None]
    m = np.eye(4)
    xy, n, pitch = geo.project(m, p)
    assert xy[0, 0].tolist() == pytest.approx([959.5, 485.5])
    assert np.allclose(abs(pitch[:, 10:-10]), 8)
    m[0, 3] = 100 / 960
    back, n2, pitch2 = geo.project(m, p)
    assert np.allclose(n2, n) and np.allclose(pitch, pitch2)
    assert np.allclose(back - xy, (100, 0))
    m[3, 3] = -1
    with pytest.raises(ValueError):
        geo.project(m, p)


@pytest.mark.parametrize("delta,expected", [(4.9, 0), (5, 0), (-5.1, 600), (6, 600)])
def test_ridge_direction_and_visibility(lab, delta, expected):
    np, subject, _, _ = lab
    a = np.zeros((6, 100, 6))
    a[:] = [14, 25, 1, 0, 10, 1]
    b = a.copy()
    b[..., 0] += delta
    b[..., 1] += 150
    seen, _, _, cycles = subject.cues(a, b, b)
    assert seen.sum() == 600 and np.count_nonzero(abs(cycles) > 0.5) == expected
    assert np.allclose(cycles, delta / 10)
    a[:2, :, 5] = 0
    with pytest.raises(ValueError):
        subject.cues(a, b, b)


def test_motion_reduces_screen_difference_without_hiding_a_flash(lab):
    np, subject, _, _ = lab
    x = np.arange(200)
    band = (np.cos(x * 0.4) * 30 + 80).astype(np.float32)
    pictures = [np.tile(np.roll(band, i), (40, 1)) for i in (-4, 0, 4)]
    maps = np.tile([0.0, 10.0, 1.0, 0.0, 16.0, 1.0], (3, 10, 100, 1))
    for i in range(3):
        maps[i, :, :, 0] = x[:100] + 20 + 4 * i
    real = subject.measure(pictures, maps)
    assert real["screen_mae"] > 10 and real["surface_mae"] == 0
    pictures[1] += 23
    assert subject.measure(pictures, maps)["surface_mae"] == pytest.approx(23)


def test_solver_against_exhaustive_active_sets(lab):
    np, _, _, planner = lab
    # Compare with a different solution method. For all free, low and high coordinate
    # assignments, solve for the stationary point and retain the best feasible one.
    old = np.array([0.12, 0.38, 0.67, 0.72, 0.27])
    low = np.array([0.27, 0.23, 0.31, 0.25, 0.28])
    high = np.array([0.47, 0.52, 0.48, 0.50, 0.49])
    prior = old.sum()
    d = np.diff(np.eye(5), axis=0, prepend=np.zeros((1, 5)), append=np.zeros((1, 5)))
    H = np.eye(5) + 9 * d.T @ d

    def cost(x):
        return np.sum((x - old) ** 2) + 9 * np.sum((d @ x) ** 2)

    optimum = None
    for case in itertools.product((-1, 0, 1), repeat=5):
        active = np.array(case)
        fixed = active != 0
        if fixed.all():
            continue
        x = np.where(active > 0, high, np.where(active < 0, low, 0.0))
        free = ~fixed
        matrix = np.ones((free.sum() + 1, free.sum() + 1))
        matrix[:-1, :-1] = H[free, :][:, free]
        matrix[-1, -1] = 0
        rhs = np.append((old - H @ x)[free], prior - x.sum())
        x[free] = np.linalg.solve(matrix, rhs)[:-1]
        if (
            (x >= low - 1e-9).all()
            and (x <= high + 1e-9).all()
            and (optimum is None or cost(x) < cost(optimum))
        ):
            optimum = x
    found = planner.solve(old, low, high)
    assert optimum is not None and np.allclose(found, optimum, atol=1e-8, rtol=0)
    assert abs(found.sum() - prior) < 1e-10


def test_infeasible_travel_stops(lab):
    _, _, _, planner = lab
    for low, high in (
        ([0, 0], [0.2, 0.2]),
        ([0.7, 0.8], [1, 1]),
        ([0, 0.7], [0.5, 0.4]),
        ([0, 0], [float("nan"), 1]),
    ):
        with pytest.raises(ValueError):
            planner.solve([0.4, 0.4], low, high)


def test_require_projection_margin_sample_count_and_seating(lab):
    from experiments.iris.ramp_check import assess

    def row(n=950, crossings=0, peak=0.489, ok=True):
        return {
            "rails": {"total": n, "above_half_pitch": crossings, "peak_cycles": peak},
            "focus": {"ok": ok},
        }

    base = row(1000, 78, 0.61)
    assert all(assess(base, row()).values())
    for rejected in (row(n=949), row(crossings=1), row(peak=0.49), row(ok=False)):
        assert not all(assess(base, rejected).values())
    assert not all(assess(row(), row()).values())
