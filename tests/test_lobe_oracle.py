"""Independent finite controls for diffuse and glossy count truncation."""

import json
from fractions import Fraction as F
from itertools import product
from math import prod

import pytest

from experiments import lobe_oracle as oracle
from experiments.lobe_oracle import Lighting, Material, Prefix, Step

D, G, BLOCK = Step(1, 0, 1), Step(0, 1, 1), Step(0, 0, 1)


def check(path, pairs):
    expected = oracle.brute_force(path)
    assert oracle.polynomial(path) == oracle.opaque(path) == expected
    assert oracle.conditional(path, pairs) == expected
    return expected


def test_unequal_materials_and_densities_at_each_prefix():
    path = [Step(2, 3, 5), Step(5, 7, 11), Step(11, 13, 17)]
    pairs = [(1, 4), (6, 5), (2, 15)]
    expected = [
        Prefix({(0, 0): F(1)}, F(1)),
        Prefix({(1, 0): F(2, 5), (0, 1): F(3, 5)}, F(1)),
        Prefix({(1, 1): F(29, 55), (0, 2): F(21, 55)}, F(60, 55)),
        Prefix({(1, 2): F(608, 935)}, F(1200, 935)),
    ]
    for n in range(4):
        assert check(path[:n], pairs[:n]) == expected[: n + 1]
    # A final connection from depth three cannot introduce a fourth shaded vertex.
    assert expected[-1].arrive(Step(2, 3, 7)) == F(608, 935) * F(5, 7)
    uncut = oracle.polynomial(path, diffuse_limit=3, glossy_limit=3)
    assert uncut[3].surface == uncut[3].terminal == F(1440, 935)
    assert set(uncut[3].coefficients) == {(3, 0), (2, 1), (1, 2), (0, 3)}


@pytest.mark.parametrize(
    ("path", "surfaces", "terminals"),
    [
        ([D, D, D], (1, 1, 0, 0), (1, 1, 1, 0)),
        ([G, G, G], (1, 1, 1, 0), (1, 1, 1, 1)),
        ([D, G, G], (1, 1, 1, 1), (1, 1, 1, 1)),
        ([G, D, G], (1, 1, 1, 1), (1, 1, 1, 1)),
        ([G, G, D], (1, 1, 1, 1), (1, 1, 1, 1)),
        ([D, BLOCK, G], (1, 1, 0, 0), (1, 1, 0, 0)),
    ],
)
def test_last_light_precedes_surface_cutoff(path, surfaces, terminals):
    rows = check(path, [(F(1, 2), F(1, 2))] * 3)
    assert tuple(row.surface for row in rows) == surfaces
    assert tuple(row.terminal for row in rows) == terminals


def test_local_direct_keeps_both_lobes_and_shadows_do_not_kill_the_next_ray():
    rows = oracle.opaque([D, D])
    local = Material(F(1, 2), F(1, 4)).response(2, 3, 1)
    assert local.total == F(7, 4)
    # At depth one the diffuse budget is spent. Both local lobes still contribute.
    assert oracle.radiance(rows, [Lighting(), Lighting(local.total), Lighting(11, 5)]) == (
        F(7, 4),
        5,
        0,
    )
    assert oracle.radiance(rows, [Lighting(3), Lighting(), Lighting(sky=7)]) == (3, 0, 7)
    blocked = oracle.opaque([D, BLOCK])
    assert oracle.radiance(blocked, [Lighting(3), Lighting(), Lighting(sky=7)]) == (3, 0, 0)
    assert oracle.radiance(oracle.opaque([]), [Lighting(sky=17)]) == (0, 0, 17)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        (F(1, 5), F(2, 3)),
        (F(3, 4), F(1, 9)),
        (F(1), F(0)),
        (F(0), F(1)),
    ],
)
def test_integrate_over_directions_and_proposals_with_changed_light(a, b):
    """Integrate the discrete scattering model analytically and by full conditioning.

    Each lobe shape sums to one over directions. Integrated responses therefore
    equal a and b, independently of the proposal densities. The legal length-two
    words are DG, GD, GG. The legal length-three words are DGG, GDG, GGD.
    """
    material = Material(a, b)
    shape = [(F(2, 3), F(1, 5)), (F(1, 3), F(4, 5))]
    # Proposal D has prior 1/3 and conditional direction probabilities (3/4, 1/4).
    # Proposal G has prior 2/3 and conditional direction probabilities (1/4, 3/4).
    joint = [(F(1, 4), F(1, 6)), (F(1, 12), F(1, 2))]
    assert sum(map(sum, joint)) == 1
    surface = [1, a + b, 2 * a * b + b**2, 3 * a * b**2]
    terminal = [1, a + b, (a + b) ** 2, surface[2] * (a + b)]
    direct = material.response(F(1, 2), F(1, 3), 1).total
    trials = [
        (
            [Lighting(direct * i) for i in (1, 2, 0, 4)],
            Lighting((a / 2 + b / 3) * (1 + 2 * surface[1] + 4 * surface[3])),
        ),
        (
            [Lighting(), Lighting(5 * direct), Lighting(lamp=7), Lighting()],
            Lighting(5 * (a / 2 + b / 3) * surface[1], 7 * terminal[2]),
        ),
        (
            [Lighting(2 * direct), Lighting(), Lighting(), Lighting(sky=11)],
            Lighting(2 * (a / 2 + b / 3), 0, 11 * terminal[3]),
        ),
    ]
    for lights, analytic in trials:
        total = [F(0)] * 3
        for directions in product((0, 1), repeat=3):
            pairs = [joint[i] for i in directions]
            path = [material.response(*shape[i], sum(joint[i])) for i in directions]
            probability = prod(map(sum, pairs))
            contributions = oracle.radiance(check(path, pairs), lights)
            for i, value in enumerate(contributions):
                total[i] += probability * value
        assert tuple(total) == analytic


@pytest.mark.parametrize(("d", "surface"), [(F(1, 4), F(15, 16)), (F(3, 4), F(7, 16))])
def test_proposal_label_on_total_weight_can_err_in_either_direction(d, surface):
    path = [Step(d, 1 - d, 1)] * 3
    joint = [(F(1, 2), F(1, 2))] * 3
    correct = check(path, joint)
    wrong = oracle.conditional(path, joint, carry_mixture=True)
    assert wrong[1].surface == correct[1].surface == wrong[2].terminal == 1
    assert wrong[1].coefficients != correct[1].coefficients
    assert correct[2].surface == correct[3].terminal == surface
    assert wrong[2].surface == wrong[3].terminal == F(3, 4) != surface
    assert correct[3].surface == 3 * d * (1 - d) ** 2
    assert wrong[3].surface == F(3, 8)
    # The response shares happen to work as posterior label probabilities here.
    matched = [(d, 1 - d)] * 3
    assert oracle.conditional(path, matched, carry_mixture=True) == correct


def test_small_terms_survive_when_subtracting_forbidden_energy_would_cancel():
    e = F(1, 2**90)
    path = [Step(1 - e, e, 1)] * 3
    rows = check(path, [(1 - e, e)] * 3)
    assert rows[2].surface == 2 * e - e**2
    assert 1.0 - float(1 - e) ** 2 == 0.0 < float(rows[2].surface)
    assert rows[3].surface == 3 * (1 - e) * e**2 > 0
    tiny = F(1, 10**400)
    assert float(tiny) == 0.0
    assert check([Step(tiny, tiny, 2 * tiny)] * 3, [(tiny, tiny)] * 3)[3].surface == F(3, 8)


def test_proposal_support_and_conditioning():
    assert check([D, G, G], [(1, 0), (0, 1), (0, 1)])[-1].surface == 1
    assert oracle.opaque([G])[1].surface == 1
    with pytest.raises(ValueError, match="support"):
        oracle.conditional([G], [(1, 0)])
    with pytest.raises(ValueError, match="sum"):
        oracle.conditional([D], [(1, 1)])
    with pytest.raises(ValueError, match="pair"):
        oracle.conditional([D], [])


@pytest.mark.parametrize("bad", [True, -1, float("inf"), float("nan")])
def test_invalid_values(bad):
    with pytest.raises(ValueError):
        Step(1, bad, 1)
    with pytest.raises(ValueError):
        Step(1, 0, bad)
    with pytest.raises(ValueError):
        Material(bad, 0)
    with pytest.raises(ValueError):
        oracle.radiance(oracle.opaque([]), [Lighting(sky=bad)])


def test_bounds_and_alignment():
    with pytest.raises(ValueError, match="positive"):
        Step(0, 0, 0)
    with pytest.raises(ValueError, match="limits"):
        oracle.polynomial([D], diffuse_limit=-1)
    for method in (oracle.polynomial, oracle.brute_force, oracle.opaque):
        with pytest.raises(ValueError, match="three"):
            method([D] * 4)
    with pytest.raises(ValueError):
        oracle.radiance(oracle.opaque([D]), [Lighting()])


def test_summary_contains_only_reproducible_exact_results():
    report = oracle.summary()
    assert report["trajectories"] == 125 and report["prefix_checks"] == 500
    assert [r["surface_2"] for r in report["counterexamples"]] == ["15/16", "7/16"]
    assert json.loads(json.dumps(report, allow_nan=False)) == report
