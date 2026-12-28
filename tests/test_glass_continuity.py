import json
from pathlib import Path

import numpy as np
import pytest

from experiments.glass_continuity import motion, trial

cv2 = pytest.importorskip("cv2")
from experiments.glass_continuity import critic, film, sound  # noqa: E402
from experiments.glass_continuity.scene import HERE, load  # noqa: E402

SHOTS = [load(HERE / name) for name in ("shot.json", "second.json")]


@pytest.mark.parametrize("shot", SHOTS)
def test_parts_never_jump_and_come_to_rest(shot):
    grid = np.arange(0, shot["frames"] + 1, 0.25)
    way = np.array([motion.traveller(shot, f)[0] for f in grid])
    pace = np.linalg.norm(np.diff(way, axis=0), axis=1)
    assert pace.max() < 0.15
    assert pace[-8:].max() < 2e-3
    assert way[:, 2].min() >= -1e-9
    assert np.allclose(way[0], shot["traveller"]["path"][0])


def test_thrown_part_meets_the_table_when_the_sound_says_so():
    shot = SHOTS[1]
    for frame, force in motion.touches(shot["traveller"]):
        assert motion.traveller(shot, frame)[0][2] == pytest.approx(0, abs=2e-3)
        assert 0 < force <= 1


def test_every_sample_has_its_place():
    for shot in SHOTS:
        mix = sound.mix(sound.stems(shot))
        assert len(mix) == shot["frames"] * sound.RATE // shot["fps"]
        assert 0.2 < np.abs(mix).max() < 1


def test_the_release_is_heard_on_its_frame():
    shot = SHOTS[0]
    heard = critic.onsets(sound.mix(sound.stems(shot)), shot["fps"])
    frame, _ = max(heard, key=lambda h: h[1])
    assert frame == pytest.approx(shot["spray"]["first"], abs=0.15)


def test_a_stem_can_change_without_the_others():
    shot = json.loads(json.dumps(SHOTS[0]))
    before = sound.stems(shot)
    shot["sound"]["spray"] = 0.5
    after = sound.stems(shot)
    assert not np.array_equal(before["spray"], after["spray"])
    for name in ("room", "glass", "traveller", "pump"):
        assert np.array_equal(before[name], after[name])


def test_finish_keeps_flat_grey_and_repeats_itself():
    look = {"grain": 1.6, "glow": 0.06, "seed": 1}
    grey = np.full((64, 96, 3), 20000, np.uint16)
    a, b = film.finish(grey, 5, look), film.finish(grey, 5, look)
    assert np.array_equal(a, b)
    assert abs(a.mean() - 20000) < 60
    assert not np.array_equal(a, film.finish(grey, 6, look))


def test_timeline_covers_picture_and_every_stem(tmp_path):
    shot = SHOTS[0]
    sound.make(shot, tmp_path)
    line = film.timeline(shot, Path("frames"), tmp_path)
    tracks = line["tracks"]["children"]
    assert [t["kind"] for t in tracks] == ["Video"] + ["Audio"] * len(sound.STEMS)
    for t in tracks:
        long = t["children"][0]["source_range"]["duration"]
        assert long["value"] / long["rate"] == 8


def test_trials_are_balanced_and_stay_inside_the_film():
    for name, plan in trial.SETUPS.values():
        shot, cases = load(HERE / name), plan()
        families = [c["family"] for c in cases]
        assert {families.count(f) for f in critic.CAUSES} == {5}
        assert families.count(None) >= 10
        for case in cases:
            ends = trial.span(case)
            assert ends is None or 1 <= ends[0] <= ends[1] < shot["frames"]


def still_life(frames=40):
    """A cheap film without a renderer: lettering and a disc on a soft ground, slowly moving."""
    rng = np.random.default_rng(3)
    ground = cv2.GaussianBlur(rng.normal(90, 60, (critic.H, critic.W, 3)), (0, 0), 25)
    ground = np.clip((ground - ground.mean()) * 12 + 90, 20, 180).astype(np.uint8).copy()
    cv2.putText(ground, "HELD", (170, 150), cv2.FONT_HERSHEY_DUPLEX, 0.45, (235,) * 3, 1, 16)
    cv2.putText(ground, "BREATH", (165, 168), cv2.FONT_HERSHEY_DUPLEX, 0.45, (235,) * 3, 1, 16)
    out = []
    for t in range(frames):
        move = np.float32([[1, 0, 0.2 * t], [0, 1, 0.1 * t]])
        x = cv2.warpAffine(ground, move, (critic.W, critic.H), borderMode=cv2.BORDER_REFLECT)
        cv2.circle(x, (380, 200), 22, (200, 160, 90), -1, 16)
        out.append(np.clip(x + rng.normal(0, 1, x.shape), 0, 255).astype(np.uint8))
    return np.stack(out)


def said(frames):
    return [f["family"] for f in critic.look(critic.Motion(frames))]


def test_quiet_film_has_no_fault():
    assert said(still_life()) == []


def test_exposure_is_not_a_fault():
    frames = still_life()
    gain = np.linspace(1, 0.7, len(frames))[:, None, None, None]
    assert said(np.round(frames * gain).astype(np.uint8)) == []


def test_odd_frame_is_found():
    frames = still_life()
    frames[20, 60:120, 60:140] = np.clip(frames[20, 60:120, 60:140] + 60.0, 0, 255)
    found = critic.look(critic.Motion(frames))
    assert [f["family"] for f in found] == ["pop"]
    assert found[0]["frames"] == [21, 21]


def test_gliding_print_is_found():
    frames = still_life()
    clean = still_life()
    for t in range(15, 40):
        by = 4.0 * motion.ease((t - 15) / 5)
        x, y = 158 + int(0.2 * t), 132 + int(0.1 * t)
        box = clean[t][y : y + 46, x : x + 74].astype(np.float32)
        move = np.float32([[1, 0, 0], [0, 1, by]])
        frames[t][y : y + 46, x : x + 74] = cv2.warpAffine(box, move, (74, 46), borderMode=1)
    assert "slip" in said(frames)
