"""Compare all stereo pairs and the exact change envelope for both cuts."""

import importlib

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
d = importlib.import_module("experiments.contact_film.delta")


def table(n=216):
    lines = ["#tb 0: 1/24", "#hash: SHA256"] + [f"0, {i}, {i}, 1, 12, {i:064x}" for i in range(n)]
    return ("\n".join(lines) + "\n").encode()


def test_decode_traces_preserve_whole_clock():
    assert d.hash_table(table(), 12) == [f"{i:064x}" for i in range(216)]
    for bad in (
        table(215),
        table(217),
        table().replace(b"0, 100, 100", b"0, 99, 100"),
        table().replace(b"1/24", b"1/30"),
        table().replace(b"#hash: SHA256", b""),
    ):
        with pytest.raises(ValueError):
            d.hash_table(bad, 12)
    with pytest.raises(ValueError):
        d.hash_table(table(), 14)


def test_transition_is_required_but_guard_pixels_may_tie():
    a = list(range(216))
    b = a.copy()
    b[55:72] = [-1] * 17
    assert d.region(a, b, 28) == list(range(56, 73))
    for i in (0, 53, 73, 215):
        c = b.copy()
        c[i] = -1
        with pytest.raises(ValueError):
            d.region(a, c, 28)
    with pytest.raises(ValueError):
        d.region(a, a, 28)


def audio():
    def render(delta):
        state = {k: np.zeros((432000, 2), dtype=np.int16) for k in ["room", "cam", *d.HITS]}
        for i, k in enumerate(d.HITS, 10):
            state[k][124000 + delta : 124160 + delta] = [i, -i]
            state[k][276000] = [6, -6]
        state["cam"][120000 + delta] = [100, -100]
        state["room"][:] = [7, -3]
        state["mix"] = sum(state.values())
        return state

    return render(0), render(4000)


def test_local_ramp_and_unmodified_tail():
    before, after = audio()
    result = d.check_tracks(before, after, 28)
    assert result["latch"] == {"changed_pairs": 320, "first": 124000, "last": 128159}
    assert result["room"]["first"] is None


@pytest.mark.parametrize(
    "part,i",
    [
        ("case", 124000),
        ("room", 120000),
        ("cam", 11),
        ("skin", 128140),
        ("latch", 276000),
        ("mix", 125000),
    ],
)
def test_faint_unapproved_changes_fail(part, i):
    before, after = audio()
    after[part][i, 1] += 1
    if part != "mix":
        after["mix"][i, 1] += 1
    with pytest.raises(ValueError):
        d.check_tracks(before, after, 28)
