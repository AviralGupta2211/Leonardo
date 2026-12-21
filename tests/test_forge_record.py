import pytest

from experiments.forge_record import matrix
from experiments.forge_stage import light_balance, motion


def test_variants():
    hero = {label: (h, full, settings) for label, h, full, settings in matrix("hero")}
    assert len(hero) == 13
    assert {k for k, v in hero.items() if v[1]} == {"cycles", "movie", "sprint"}
    assert all(h == 1080 for h, _, _ in hero.values())
    assert all(hero[k] == (h, full, settings) for k, h, full, settings in matrix("fill"))
    with pytest.raises(ValueError):
        list(matrix("unknown"))


def test_controlled_relight():
    hero, fill = [light_balance(v) for v in ("hero", "fill")]
    assert all(a < b for a, b in zip(hero[0], fill[0], strict=True))
    assert fill[1] < hero[1] and fill[2] < hero[2]
    for t in (0, 0.2, 0.5, 0.9, 1):
        assert motion(t, 3.76, "hero") == motion(t, 3.76, "fill")
        assert motion(t, 3.76, "detail") != motion(t, 3.76, "hero")
    with pytest.raises(ValueError):
        light_balance("missing")
