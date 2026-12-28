"""Synthetic visible, moving and fully covered controls for the optional finish."""

import importlib

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
inlay = importlib.import_module("experiments.match_cut.inlay")


def control():
    old = np.full((71, 145, 3), 20000, dtype=np.uint16)
    new = np.full_like(old, 39520)
    alpha = np.zeros(old.shape[:2], np.uint16)
    alpha[15:-15, 7:-7] = 65535
    fg = np.zeros_like(alpha)
    fg[:, 86:] = np.linspace(1, 65535, fg.shape[1] - 86, dtype=np.uint16)
    visible = np.rint(alpha * (1 - fg.astype("f") / 65535)).astype("uint16")
    return old, new, alpha, fg, visible


def test_no_black_line_in_uniform_material():
    values = control()
    old, _new, alpha, _fg, visible = values
    out = inlay.face(*values, (0.1, 0))
    y = 23
    # A black notch at the first partial column was visible on the original filter.
    band = out[y, 78:100].astype("i4")
    assert band.min() >= old[y, 0, 0]
    assert np.max(abs(np.diff(band, axis=0))) < 2100
    assert np.array_equal(out[(alpha == 0) | (visible == 0)], old[(alpha == 0) | (visible == 0)])
    assert np.array_equal(out[52], old[52])
    assert not np.array_equal(out[y], old[y])
    assert np.array_equal(out, inlay.face(*values, (0, 0)))


def test_one_count_of_roundoff_outside_support_cannot_lend_colour():
    old, mount, coverage, fg, _ = control()
    fg.fill(0)
    seen = np.maximum(coverage, 1)
    mount[coverage == 0] = 0
    clean = inlay.face(old, mount, coverage, fg, seen, (0, 0))
    mount[coverage == 0] = [65535, 0, 0]
    varied = inlay.face(old, mount, coverage, fg, seen, (0, 0))
    assert np.array_equal(clean, varied)


def test_foreground_never_used_as_a_reflection():
    values = control()
    old, new, a, fg, v = values
    first = inlay.face(*values, (0, 1))
    qualified = (fg == 0) & (a > 0)
    # Replace the hidden pixels of every contributor with contrasting colours.
    old[~qualified] = [65535, 0, 0]
    new[~qualified] = [0, 65535, 65535]
    second = inlay.face(*values, (0, 1))
    assert np.array_equal(first[qualified], second[qualified])
    assert np.array_equal(second[v == 0], old[v == 0])
    assert np.array_equal(
        inlay.face(old, new, a, np.full_like(fg, 65535), np.zeros_like(v), (0, 1)), old
    )


def test_extra_softness_is_applied_to_the_gem_too():
    old, new, a, fg, v = control()
    new[20:23, 22:65] = [63000, 13000, 7000]
    new[24:26, 22:65] = [24500, 22500, 21500]
    still = inlay.face(old, new, a, fg, v, (0, 0.2))
    recoil = inlay.face(old, new, a, fg, v, (1, -4.8))

    def sharp(q):
        col = q[17:31, 40, 0].astype("f")
        return abs(np.diff(col)).max()

    assert 0 < sharp(recoil) < sharp(still) * 0.75
    assert np.array_equal(recoil, inlay.face(old, new, a, fg, v, (1, 4.8)))


@pytest.mark.parametrize("index", range(5))
def test_bad_type(index):
    entries = list(control())
    entries[index] = entries[index].astype("uint8")
    with pytest.raises(ValueError):
        inlay.face(*entries, (0, 1))


@pytest.mark.parametrize(
    "bad", [(0, 14), (30, 0), (float("nan"), 0), (0, float("inf")), (1,), (0, 0, 0)]
)
def test_invalid_trail(bad):
    with pytest.raises(ValueError):
        inlay.face(*control(), bad)


def test_inconsistent_visibility():
    old, new, a, fg, v = control()
    v[30, 10] = 0
    with pytest.raises(ValueError, match="visibility"):
        inlay.face(old, new, a, fg, v, (0, 0))
