"""An approved camera stays with its shot, and an edit behind a crossing foreground makes only what it changes.

Films are held against clean rebuilds by the comparison of evidence/217-selective-edit, which decodes them
with ffmpeg and knows nothing of plans or stores.
"""

import copy
import errno
import importlib.util
import json
import random
import subprocess
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "previs" / "finish"))
import media
import parts
import polish
import recut
import reuse


def script(path: str):
    name = "_".join(Path(path).with_suffix("").parts[-2:]).replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, ROOT / "evidence" / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


shot, compare = script("217-selective-edit/shot.py"), script("217-selective-edit/compare.py")
TAKE, SIZE, FPS = (1920, 1080), (1920, 822), 24
MOVES = {"push": {"view": [[1.04, 0.5, 0.5], [1.12, 0.52, 0.47]]},
         "bend": {"view": [[1.3, 0.4, 0.5], [1.1, 0.6, 0.45], [1.25, 0.5, 0.55]], "hand": 1.2},
         "hand": {"hand": 0.7}, "engine": {"hand": 0.5, "rumble": 1.2}}


def old_plan(seed: int = 0, count: int = 6) -> dict:
    """Shots with every kind of movement, and jolts on, just before and just after the cuts."""
    rng = random.Random(seed)
    pieces, at, cuts = [], 0, []
    for n in range(count):
        frames, speed = rng.choice([24, 36, 40]), rng.choice([1, 1, 2, 0.5])
        pieces.append({"take": f"{n % 4}.mp4", "from": 20 + rng.randrange(20), "frames": frames, "speed": speed,
                       **rng.choice(list(MOVES.values()))})
        at += frames
        cuts.append(at)
    jolts = [{"at": round(cuts[0] / FPS, 4), "size": 7}, {"at": (cuts[0] - 1) / FPS, "size": 5, "hz": 12, "fade": 0.3},
             {"at": cuts[0] / FPS + 0.05, "size": 6}, {"at": cuts[2] / FPS - 1.2, "size": 6, "fade": 0.4},
             {"at": cuts[3] / FPS - 0.2, "size": 4}]
    return {"format": "previs-polish/1", "size": list(SIZE), "fps": FPS, "pieces": pieces, "jolts": jolts}


def read(plan: dict, folder: Path) -> tuple[dict, list]:
    path = folder / "plan.json"
    path.write_text(json.dumps(plan))
    return polish.read_plan(path)


def convert(plan: dict, folder: Path) -> dict:
    path = folder / "old.json"
    path.write_text(json.dumps(plan))
    recut.write(recut.convert(path), folder / "new.json")
    return json.loads((folder / "new.json").read_text())


def cameras(plan: dict, folder: Path) -> list[tuple]:
    """For every picture of the film: its take, its frame and where the camera stands while the shutter is open."""
    plan, pieces = read(plan, folder)
    return [(p.take, p.source_frame(n), polish.stands(p, polish.near(p, plan.get("jolts", []), FPS), n, FPS, TAKE,
                                                      SIZE).tobytes()) for p in pieces for n in range(p.frames)]


def differ(a: list, b: list) -> list[int]:
    assert len(a) == len(b)
    return [n for n in range(len(a)) if a[n] != b[n]]


@pytest.mark.parametrize("seed", range(8))
def test_a_trim_changes_the_camera_of_the_pictures_that_change_shot_and_of_no_other(tmp_path, seed):
    old = old_plan(seed)
    before = cameras(old, tmp_path)
    new = convert(old, tmp_path)
    assert cameras(new, tmp_path) == before, "the conversion keeps the film to the bit"
    at = 0
    for cut in range(1, len(old["pieces"])):
        at += old["pieces"][cut - 1]["frames"]
        for by in (4, -2):
            rolled = recut.roll(new, cut, by)
            assert differ(cameras(rolled, tmp_path), before) == list(range(at, at + by) if by > 0 else range(at + by, at))
            assert recut.roll(rolled, cut, -by) == new, "undo gives the plan back"


def test_the_old_camera_belongs_to_the_piece_and_a_trim_changes_it(tmp_path):
    """The fault that this repairs, and proof that the check above can see it."""
    old = old_plan(1)
    before = cameras(old, tmp_path)
    first = old["pieces"][0]["frames"]
    changed = differ(cameras(recut.roll(old, 1, 4), tmp_path), before)
    assert len(changed) > 20 and set(changed) > set(range(first, first + 4))


def moving(**camera) -> dict:
    return {"format": "previs-polish/2", "size": list(SIZE), "fps": FPS,
            "cameras": {"a": {"from": 10, "frames": 25, "view": [[1.1, 0.5, 0.5], [1.34, 0.5, 0.5]], **camera}},
            "pieces": [{"take": "a.mp4", "from": 10, "frames": 25, "camera": "a"}]}


def zooms(plan: dict, folder: Path) -> list[float]:
    plan, pieces = read(plan, folder)
    return [round(TAKE[0] / SIZE[0] / float(polish.camera(p, [], n, FPS, (1920, 822), SIZE)[0, 0]), 6)
            for p in pieces for n in range(p.frames)]


@pytest.mark.parametrize(("beyond", "after"), [("continue", [1.35, 1.36, 1.37]), ("hold", [1.34] * 3)])
def test_what_the_move_does_outside_the_approved_stretch(tmp_path, beyond, after):
    plan = moving(beyond=beyond)
    approved = zooms(plan, tmp_path)
    assert approved[:3] == [1.1, 1.11, 1.12] and approved[-1] == 1.34
    assert zooms(recut.longer(plan, 1, 3), tmp_path) == approved + after
    earlier = copy.deepcopy(plan)
    earlier["pieces"][0] |= {"from": 7, "frames": 28}
    assert zooms(earlier, tmp_path) == ([1.07, 1.08, 1.09] if beyond == "continue" else [1.1] * 3) + approved


def test_a_pull_out_that_goes_on_stops_at_the_edge_of_the_take(tmp_path):
    plan = moving(view=[[1.2, 0.5, 0.5], [1.02, 0.5, 0.5]])
    assert zooms(recut.longer(plan, 1, 30), tmp_path)[-20:] == [1.0] * 20


def test_a_move_can_be_told_to_finish_on_the_new_cut_with_the_hand_as_it_was(tmp_path):
    plan = moving(beyond="fit")
    longer = zooms(recut.longer(plan, 1, 23), tmp_path)
    assert longer[0] == 1.1 and longer[-1] == 1.34 and longer[24] < 1.23
    _, (one,) = read(moving(beyond="fit", hand=1, seed=5), tmp_path)
    _, (two,) = read(recut.longer(moving(beyond="fit", hand=1, seed=5), 1, 8), tmp_path)
    held = [[polish.shaken(p, [], 0, (n + 0.1) / FPS).tolist() for n in range(25)] for p in (one, two)]
    assert held[0] == held[1]


def test_the_camera_keeps_time_with_the_take_when_it_is_held_or_retimed(tmp_path):
    plan = moving(hand=1, seed=9)
    normal = cameras(plan, tmp_path)
    slow, fast, still = (copy.deepcopy(plan) for _ in range(3))
    slow["pieces"][0] |= {"speed": 0.5, "frames": 49}
    fast["pieces"][0] |= {"speed": 2, "frames": 13}
    still["pieces"][0] |= {"from": 20, "speed": 1e-9, "frames": 12}

    def middle(p):
        return [polish.camera(q, [], n, FPS, TAKE, SIZE).tolist() for q in read(p, tmp_path)[1] for n in range(q.frames)]

    assert middle(slow)[::2] == middle(plan) and middle(fast) == middle(plan)[::2]
    held = np.array(middle(still))
    assert np.ptp(held, 0).max() < 1e-3 and np.allclose(held[0], middle(plan)[10])
    assert len({one[2] for one in normal}) == 25, "and it does move otherwise"


def test_two_uses_of_one_take_are_directed_apart(tmp_path):
    plan = moving(hand=1)
    plan["pieces"].append(dict(plan["pieces"][0]))
    both = cameras(plan, tmp_path)
    assert both[:25] == both[25:]
    apart = recut.again(plan, 2, "b")
    assert cameras(apart, tmp_path) == both, "a second camera starts out the same"
    apart["cameras"]["b"]["hand"] = 0
    now = cameras(apart, tmp_path)
    assert now[:25] == both[:25] and differ(now, both) == list(range(25, 50))


def test_a_jolt_stays_on_its_clock(tmp_path):
    plan = convert({"format": "previs-polish/1", "size": list(SIZE), "fps": FPS, "pieces": [
        {"take": "a.mp4", "from": 10, "frames": 24}, {"take": "b.mp4", "from": 10, "frames": 24}]}, tmp_path)
    calm = cameras(plan, tmp_path)
    plan["jolts"] = [{"id": "film", "at": 1.0, "size": 8}]
    assert differ(cameras(plan, tmp_path), calm)[0] == 24
    assert differ(cameras(recut.roll(plan, 1, 3), tmp_path), cameras(plan, tmp_path)) == [24, 25, 26]
    calm_later = cameras(recut.longer({**plan, "jolts": []}, 1, 5), tmp_path)
    assert differ(cameras(recut.longer(plan, 1, 5), tmp_path), calm_later)[0] == 24, "a second of the film"
    plan["jolts"] = [{"id": "hit", "camera": plan["pieces"][1]["camera"], "frame": 14, "size": 8}]
    assert differ(cameras(plan, tmp_path), calm)[0] == 28
    assert differ(cameras(recut.longer(plan, 1, 5), tmp_path), calm_later)[0] == 33, "a frame of the take"


def test_a_split_and_a_saved_plan_change_nothing(tmp_path):
    new = convert(old_plan(3), tmp_path)
    before = cameras(new, tmp_path)
    parted = recut.split(recut.split(new, 2, 10), 2, 4)
    assert cameras(parted, tmp_path) == before and len(parted["pieces"]) == len(new["pieces"]) + 2
    recut.write(parted, tmp_path / "saved.json")
    assert json.loads((tmp_path / "saved.json").read_text()) == parted
    assert cameras(recut.roll(parted, 2, 2), tmp_path) == before, "a cut inside one take can stand anywhere"


@pytest.mark.parametrize("side", [0, -1])
def test_again_keeps_the_approved_jolt_override(tmp_path, side):
    plan = moving(jolts={"hit": side})
    plan["pieces"].append(dict(plan["pieces"][0]))
    plan["jolts"] = [{"id": "hit", "camera": "a", "frame": 13, "size": 9}]
    approved = cameras(plan, tmp_path)
    other = recut.again(plan, 2, "b")
    assert cameras(other, tmp_path) == approved
    assert cameras(plan, tmp_path) == approved
    # A user may already have chosen the automatic name for a film-time jolt.
    plan["jolts"].append({"id": "hit b", "at": 1.3, "size": 2})
    plan["jolts"].append({"id": "kick", "at": 1.32, "size": 8})
    assert cameras(recut.again(plan, 2, "b"), tmp_path) == cameras(plan, tmp_path)


@pytest.mark.parametrize("own", [0, {"lead": 0.5}, {"lead": 0.1, "carry": 0.3, "fade": [0.03, 0.15]}])
def test_internal_splits_preserve_effective_sound_boundaries(tmp_path, own):
    plan = moving()
    plan["pieces"][0] |= {"own": own, "speed": 0.5, "frames": 48}
    # The requested lead is clipped at the start of the film.
    def mix_spec(p):
        return polish.own_sounds(read(p, tmp_path)[1], FPS)

    expected = mix_spec(plan)
    split = recut.split(plan, 1, 24)
    assert mix_spec(split) == expected
    for by in (-12, 8):
        moved = recut.roll(split, 1, by)
        assert mix_spec(moved) == expected
        assert recut.roll(moved, 1, -by) == split
    nested = recut.split(split, 2, 12)
    assert mix_spec(recut.roll(nested, 2, -4)) == expected


def test_broken_audio_link_leaves_the_saved_plan_untouched(tmp_path):
    plan = moving()
    plan["pieces"][0]["own"] = 0
    split = recut.split(plan, 1, 12)
    saved = tmp_path / "saved.json"
    recut.write(split, saved)
    broken = recut.longer(split, 1, 1)
    with pytest.raises(media.ToolError, match="continuation"):
        recut.write(broken, saved)
    assert json.loads(saved.read_text()) == split
    broken["pieces"][1]["own"] = {"gain": -2}
    recut.write(broken, saved)
    assert len(polish.own_sounds(polish.read_plan(saved)[1], FPS)) == 2


def test_rolled_internal_cut_retains_the_recorded_cue(tmp_path):
    folder = tmp_path / "shot"
    shot.make(folder, "watch", (320, 136))
    pulse = np.zeros(192_000)
    pulse[42_000:43_000] = np.random.default_rng(217).uniform(-0.7, 0.7, 1000)
    shot.write_sound(folder / "pulse.wav", pulse)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(folder / "plate.mp4"),
                    "-i", str(folder / "pulse.wav"), "-c:v", "copy", "-c:a", "pcm_s24le", "-ac", "2",
                    str(folder / "sync.mov")], check=True)
    plan = convert({"format": "previs-polish/1", "size": [320, 136], "fps": 24, "crf": 0,
                    "pieces": [{"take": "sync.mov", "frames": 24, "own": 0}]}, folder)
    path = folder / "polish.json"
    recut.write(plan, path)
    polish.polish(path, folder, tmp_path / "approved", wav=True)
    for file in ("film.mp4", "sound.wav"):
        assert np.max(np.abs(compare.samples(tmp_path / "approved" / file)[42_000:43_000])) > 2**25
    recut.write(recut.roll(recut.split(plan, 1, 12), 1, -6), path)
    in_parts(folder, tmp_path / "rolled")
    assert compare.compare(tmp_path / "approved", tmp_path / "rolled")["same"]


def test_title_and_source_jolt_export_in_both_modes(tmp_path):
    folder = tmp_path / "shot"
    shot.make(folder, "watch", (320, 136))
    path = folder / "polish.json"
    plan = recut.convert(path)
    plan["pieces"].append({"title": "END", "frames": 6})
    plan["jolts"] = [{"id": "hit", "camera": plan["pieces"][0]["camera"], "frame": 12, "size": 8}]
    recut.write(plan, path)
    polish.polish(path, folder, tmp_path / "plain", wav=True)
    in_parts(folder, tmp_path / "parts")
    answer = compare.compare(tmp_path / "plain", tmp_path / "parts", 96_000)
    assert answer["same"] and answer["pictures"] == [102, 102]


@pytest.mark.parametrize(("change", "words"), [
    ({"camera": {"from": -1}}, "whole number"), ({"camera": {"hand": float("nan")}}, "finite"),
    ({"camera": {"view": [[0, 0.5, 0.5]]}}, "zoom"), ({"camera": {"beyond": "loop"}}, "beyond"),
    ({"camera": {"over": 3}}, "no such setting"), ({"piece": {"camera": "z"}}, "one of the cameras"),
    ({"piece": {"view": [[1, 0.5, 0.5]]}}, "no such setting"), ({"jolt": {"id": "", "at": 1, "size": 2}}, "id"),
    ({"jolt": {"id": "a", "at": 1, "camera": "a", "size": 2}}, "either"),
    ({"jolt": {"id": "a", "at": 1, "size": 2, "side": 0}}, "side")])
def test_a_mistake_is_said_plainly(tmp_path, change, words):
    plan = moving(**change.get("camera", {}))
    plan["pieces"][0] |= change.get("piece", {})
    plan["jolts"] = [change["jolt"]] if "jolt" in change else []
    with pytest.raises(media.ToolError, match=words):
        read(plan, tmp_path)


def test_a_camera_belongs_to_one_take_and_a_cut_to_whole_frames(tmp_path):
    plan = moving()
    plan["pieces"].append({"take": "b.mp4", "frames": 9, "camera": "a"})
    with pytest.raises(media.ToolError, match="belongs to a.mp4"):
        read(plan, tmp_path)
    plan["pieces"][1] |= {"take": "a.mp4", "speed": 1.5}
    assert recut.roll(plan, 1, 2)["pieces"][1]["from"] == 3
    with pytest.raises(media.ToolError, match="multiple of 2"):
        recut.roll(plan, 1, 3)
    with pytest.raises(media.ToolError, match="before its beginning"):
        recut.roll(plan, 1, -2)


# ------------------------------------------------------------------------------------------------
# On pictures
# ------------------------------------------------------------------------------------------------
class Here:
    """Runs the work of the pool in this process, where it can be counted."""

    def __init__(self, *_, **__):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def submit(self, work, *args):
        answer = work(*args)
        return type("Done", (), {"result": lambda self: answer})()


@pytest.fixture
def made(monkeypatch):
    """The numbers of the pictures that were developed, counted where it is done."""
    numbers, develop = [], polish.develop
    monkeypatch.setattr(polish, "ProcessPoolExecutor", Here)
    monkeypatch.setattr(polish, "develop", lambda *a: numbers.append(a[3]) or develop(*a))
    return numbers


def test_on_real_pictures_a_moved_cut_makes_six_with_the_push_in_and_the_hand_on(tmp_path, made):
    folder = tmp_path / "shot"
    shot.make(folder, "engine", (320, 136), contact=40)
    old = json.loads((folder / "polish.json").read_text())
    for piece in old["pieces"]:
        piece |= {"hand": 0.8, "view": [[1.04, 0.5, 0.5], [1.12, 0.52, 0.48]]}
    (folder / "old.json").write_text(json.dumps(old))
    recut.write(recut.convert(folder / "old.json"), folder / "new.json")
    new = json.loads((folder / "new.json").read_text())

    def film(plan: dict, out: str, keep: bool) -> list[int]:
        made.clear()
        (folder / "now.json").write_text(json.dumps(plan))
        polish.polish(folder / "now.json", folder, tmp_path / out, jobs=1, keep=keep, wav=True)
        return sorted(made)

    film(old, "old", False)
    assert film(new, "reused", True) == list(range(96))
    assert compare.compare(tmp_path / "old", tmp_path / "reused", 80_000)["same"], "converted, the film is the same"
    rolled = recut.roll(recut.roll(new, 1, 3), 2, 3)
    assert film(rolled, "reused", True) == [40, 41, 42, 64, 65, 66]
    film(rolled, "clean", False)
    assert compare.compare(tmp_path / "clean", tmp_path / "reused", 80_000)["same"]
    assert film(new, "reused", True) == []
    assert compare.compare(tmp_path / "old", tmp_path / "reused", 80_000)["same"]
    film(old, "piece", True)
    changed = film(recut.roll(recut.roll(old, 1, 3), 2, 3), "piece", True)
    assert len(changed) > 80, "the camera of a piece changes nearly all of them"


# ------------------------------------------------------------------------------------------------
# A film in short parts
# ------------------------------------------------------------------------------------------------
def in_parts(folder: Path, out: Path, **more) -> dict:
    return parts.make(folder / "polish.json", folder, out, wav=True, **more)["reuse"]


def test_rolling_a_split_cannot_cut_off_either_end_of_a_fade(tmp_path):
    plan = moving()
    plan["pieces"][0].update(frames=24, fade=[8, 5])
    first = recut.split(plan, 1, 12)

    def levels(edit):
        return [polish.dimmed(p, n) for p in read(edit, tmp_path)[1] for n in range(p.frames)]

    for by in (-8, -5, 8, 10):
        with pytest.raises(media.ToolError, match="fade"):
            recut.roll(first, 1, by)
    for by in (-4, 7):
        rolled = recut.roll(first, 1, by)
        assert levels(rolled) == levels(plan)
        assert recut.roll(rolled, 1, -by) == first
    assert levels(recut.split(plan, 1, 19)) == levels(plan)
    with pytest.raises(media.ToolError, match="fade"):
        recut.longer(first, 1, -6)


def test_moved_plans_keep_the_original_sound_font_and_take_root(tmp_path):
    source, moves = tmp_path / "source", tmp_path / "elsewhere"
    for folder, pulse in ((source, 1500), (moves, 4800)):
        folder.mkdir()
        x = np.zeros(6000)
        x[pulse] = 0.75
        shot.write_sound(folder / "impact.wav", x)
        (folder / "title.ttf").write_bytes(folder.name.encode())
    (tmp_path / "alias").symlink_to(moves, target_is_directory=True)
    source_plan, moved = source / "original.json", tmp_path / "alias/new.json"
    rolled, undo = tmp_path / "roll.json", source / "undo.json"
    plan = {"format": "previs-polish/1", "pieces": [{"take": "image.mp4", "frames": 12},
            {"title": "TEST", "frames": 12, "font": "title.ttf"}],
            "sound": [{"file": "impact.wav", "fade": [0, 0]}, {"take": "audio.mov"},
                      {"file": str((source / "impact.wav").resolve())}]}
    recut.write(plan, source_plan)
    assert recut.main(["convert", str(source_plan), str(moved)]) == media.EXIT_OK
    assert recut.main(["roll", str(moved), "1", "2", "--out", str(rolled)]) == media.EXIT_OK
    assert recut.main(["roll", str(rolled), "1", "-2", "--out", str(undo)]) == media.EXIT_OK
    for path in (source_plan, moved, rolled, undo):
        new, pieces = polish.read_plan(path)
        assert Path(pieces[1].font).samefile(source / "title.ttf")
        assert pieces[0].take == "image.mp4" and new["sound"][1:] == plan["sound"][1:]
        layer = new["sound"][0]
        assert not Path(layer["file"]).is_absolute()
        heard = polish.layer(layer, path.parent, tmp_path / "takes", 6000)
        assert np.argmax(np.abs(heard[:, 0])) == 1500
    assert polish.read_plan(undo)[0] == recut.convert(source_plan)


def test_cross_directory_split_keeps_a_piece_file_through_reuse_and_undo(tmp_path):
    source, other, out = tmp_path / "source", tmp_path / "edits", tmp_path / "film"
    shot.make(source, "watch", (320, 136))
    other.mkdir()
    for parent, pulse in ((source, 12_000), (other, 30_000)):
        samples = np.zeros(48_000)
        samples[pulse:pulse+128] = np.random.default_rng(234).uniform(-0.7, 0.7, 128)
        shot.write_sound(parent / "effect.wav", samples)
    original, moved = source / "original.json", other / "moved.json"
    split, back = tmp_path / "split.json", source / "restored.json"
    recut.write({"format": "previs-polish/1", "size": [320, 136], "pieces": [
        {"take": "plate.mp4", "frames": 24, "own": {"file": "effect.wav"}}]}, original)
    assert recut.main(["convert", str(original), str(moved)]) == media.EXIT_OK
    assert recut.main(["split", str(moved), "1", "12", "--out", str(split)]) == media.EXIT_OK
    assert recut.main(["roll", str(split), "1", "3", "--out", str(back)]) == media.EXIT_OK
    assert recut.main(["roll", str(back), "1", "-3", "--out", str(back)]) == media.EXIT_OK
    expected = None
    for path in (original, moved, split, back):
        plan, pieces = polish.read_plan(path)
        assert (path.parent / plan["pieces"][0]["own"]["file"]).samefile(source / "effect.wav")
        assert pieces[0].take == "plate.mp4"
        parts.make(path, source, out, wav=True)
        audio = (out / "sound.wav").read_bytes(), compare.samples(out / "film.mp4")
        if expected is None:
            expected = audio
            assert 12_000 <= np.argmax(np.abs(audio[1]).max(axis=1)) < 12_128
        assert audio[0] == expected[0] and np.array_equal(audio[1], expected[1])


def test_repeated_shots_sharing_an_effect_are_rebased_only_once(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    for parent, pulse in ((source, 12_000), (tmp_path, 30_000)):
        samples = np.zeros(48_000)
        samples[pulse:pulse + 128] = np.random.default_rng(234).uniform(-0.7, 0.7, 128)
        shot.write_sound(parent / "effect.wav", samples)
    original, saved = source / "original.json", source / "edits/repeat.json"
    recut.write({"format": "previs-polish/1", "pieces": [
        {"take": "plate.mp4", "frames": 24, "own": {"file": "effect.wav"}}]}, original)
    plan = recut.convert(original)
    plan["pieces"].append(dict(plan["pieces"][0]))
    repeated = recut.again(plan, 2, "other")
    recut.write(repeated, saved, source=original)
    new, pieces = polish.read_plan(saved)
    assert all(p["own"]["file"] == "effect.wav" for p in repeated["pieces"])
    assert all((saved.parent / p["own"]["file"]).samefile(source / "effect.wav") for p in new["pieces"])
    track, _ = polish.mix(new, pieces, saved.parent, source)
    for segment in np.split(track, 2):
        assert 12_000 <= np.argmax(np.abs(segment[:, 0])) < 12_128


def _picture_take(folder, size=(320, 136)):
    source = np.random.default_rng(234).integers(0, 256, (136, 320, 3), np.uint8)
    store = reuse.Store(folder / "pictures", packed=True)
    name = "42" * 32
    store.put(name, source)
    (folder / "clip.json").write_text(json.dumps({
        "format": "previs-frames/1", "size": size, "fps": 24, "store": "pictures",
        "frames": [[name, reuse.digest_array(source)]]}))
    plan = {"format": "previs-polish/1", "size": [160, 68], "fps": 24,
            "pieces": [{"take": "clip.json", "frames": 1}]}
    recut.write(plan, folder / "polish.json")
    return store.folder / name[:2] / name


@pytest.mark.parametrize("target", ["film.mp4", "sound.wav", "report.json", "reuse.json"])
@pytest.mark.parametrize("linked", [False, True])
def test_a_referenced_picture_may_not_be_a_delivery_file(tmp_path, target, linked):
    p = _picture_take(tmp_path)
    out = tmp_path / "film"
    out.mkdir()
    before, final = p.read_bytes(), out / target
    if linked:
        final.hardlink_to(p)
    else:
        p.rename(final)
        p.symlink_to(final)
    with pytest.raises(media.ToolError, match="unsafe output"):
        in_parts(tmp_path, out)
    assert list(out.iterdir()) == [final]
    assert p.read_bytes() == before == final.read_bytes()


def test_a_bad_frame_size_cannot_poison_the_camera_cache(tmp_path):
    out = tmp_path / "film"
    _picture_take(tmp_path, (160, 68))
    with pytest.raises(media.ToolError, match="declared size"):
        in_parts(tmp_path, out)
    assert not (out / "film.mp4").exists()
    _picture_take(tmp_path)
    plan, _ = polish.read_plan(tmp_path / "polish.json")
    plan["pieces"][0]["view"] = [[2, 0.25, 0.25]]
    recut.write(plan, tmp_path / "polish.json")
    assert in_parts(tmp_path, out)["pictures"]["made"] == 1
    in_parts(tmp_path, tmp_path / "clean")
    assert (out / "film.mp4").read_bytes() == (tmp_path / "clean/film.mp4").read_bytes()
    _picture_take(tmp_path, (160, 68))
    with pytest.raises(media.ToolError, match="declared size"):
        in_parts(tmp_path, out)


OUTPUTS = ["sound.wav", "film.mp4", "reuse.json", "report.json"]


@pytest.mark.parametrize("rate", [24, 24000 / 1001])
def test_cold_and_warm_seek_keep_the_same_pictures_and_pcm(tmp_path, rate):
    # An accurate input seek half a frame before picture 25 used to yield 25, 25, 26.
    # Also include a real hold. A duplicate is correct only at its specified position.
    pictures = np.repeat(np.arange(48, dtype=np.uint8) * 5, 160 * 68)
    pictures.reshape(48, -1)[28] = pictures.reshape(48, -1)[27]
    pulse = np.zeros(round(48 * 48000 / rate))
    pulse[42_000:43_000] = np.random.default_rng(236).uniform(-0.7, 0.7, 1000)
    shot.write_sound(tmp_path / "pulse.wav", pulse)
    media.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "160x68",
               "-r", str(polish._rate(rate)), "-i", "-", "-i", str(tmp_path / "pulse.wav"), "-c:v", "libx264",
               "-pix_fmt", "yuv420p", "-c:a", "pcm_s24le", "-ac", "2", str(tmp_path / "sync.mov")], data=pictures.tobytes())
    path, warm, cold = (tmp_path / n for n in ("polish.json", "warm", "cold"))
    plan = convert({"format": "previs-polish/1", "size": [160, 68], "fps": rate, "crf": 0,
                    "pieces": [{"take": "sync.mov", "frames": 48, "own": 0}]}, tmp_path)
    recut.write(plan, path)
    polish.polish(path, tmp_path, tmp_path / "plain", wav=True)
    in_parts(tmp_path, warm)
    recut.write(recut.split(plan, 1, 25), path)
    assert in_parts(tmp_path, warm)["pictures"]["made"] == 0
    assert in_parts(tmp_path, cold)["coded_again"] == 48
    assert compare.compare(cold, warm, 42_000)["same"]
    assert compare.compare(tmp_path / "plain", cold, 42_000)["same"]


def _sounded_list(folder):
    picture = _picture_take(folder)
    plan = json.loads((folder / "polish.json").read_text())
    clip = folder / "clip.json"
    manifest = json.loads(clip.read_text())
    manifest["frames"] *= 6
    clip.write_text(json.dumps(manifest))
    plan["pieces"][0]["frames"] = 6
    plan["pieces"] *= 2
    shot.write_sound(folder / "hit.wav", np.random.default_rng(76).uniform(-0.4, 0.4, 9000))
    plan["sound"] = [{"file": "hit.wav", "at": 0.1}]
    recut.write(plan, folder / "polish.json")
    return picture, plan


@pytest.mark.parametrize("evict_parts", [False, True])
def test_a_warm_export_still_needs_its_real_source_pictures(tmp_path, evict_parts, monkeypatch):
    picture, plan = _sounded_list(tmp_path)
    out = tmp_path / "film"
    in_parts(tmp_path, out)
    plan["sound"][0]["at"] = 0.2
    recut.write(plan, tmp_path / "polish.json")
    if evict_parts:
        for file in (out / "parts").iterdir():
            file.unlink()
    before = {name: (out / name).read_bytes() for name in OUTPUTS}
    raw = picture.read_bytes()
    picture.unlink()
    store = reuse.Store(tmp_path / "pictures", packed=True)
    for damage in ("removed", "new seal", "old seal"):
        if damage == "new seal":
            store.put(picture.name, np.zeros((136, 320, 3), np.uint8))
        elif damage == "old seal":
            picture.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        with pytest.raises(media.ToolError, match="picture 0"):
            in_parts(tmp_path, out)
        assert {name: (out / name).read_bytes() for name in OUTPUTS} == before
    picture.write_bytes(raw)
    # No source decoding for a warm audio-only edit, including a picture reused across cuts.
    with monkeypatch.context() as patch:
        patch.setattr(parts.Take, "read", lambda *_: pytest.fail("unneeded source decode"))
        assert in_parts(tmp_path, out)["pictures"]["made"] == 0
    assert (out / "sound.wav").read_bytes() != before["sound.wav"]
    in_parts(tmp_path, tmp_path / "fresh")
    assert compare.compare(tmp_path / "fresh", out)["same"]


def test_validate_requested_pictures_at_delivery_even_after_a_cold_decode(tmp_path, monkeypatch):
    picture = _picture_take(tmp_path)
    out = tmp_path / "film"
    check = parts.check

    def change_input(*args):
        result = check(*args)
        reuse.Store(tmp_path / "pictures").put(picture.name, np.zeros((136, 320, 3), np.uint8))
        return result

    with monkeypatch.context() as patch:
        patch.setattr(parts, "check", change_input)
        with pytest.raises(media.ToolError, match="picture 0"):
            in_parts(tmp_path, out)
    assert not any((out / name).exists() for name in OUTPUTS)
    _picture_take(tmp_path)
    clip = tmp_path / "clip.json"
    manifest = json.loads(clip.read_text())
    # A missing unused handle does not make this particular edit invalid.
    manifest["frames"].append(["00" * 32, "00" * 32])
    clip.write_text(json.dumps(manifest))
    in_parts(tmp_path, out)
    store = reuse.Store(tmp_path / "pictures")
    # A valid lossless repack of the same pixels needs a new receipt, not a new film.
    store.put(picture.name, store.get(picture.name)[0])
    assert in_parts(tmp_path, out)["coded_again"] == 0


def test_wav_tracks_silence_undo_and_opt_out(tmp_path):
    _, plan = _sounded_list(tmp_path)
    path, out = tmp_path / "polish.json", tmp_path / "film"
    wav = out / "sound.wav"
    in_parts(tmp_path, out)
    original = wav.read_bytes()
    approved = tmp_path / "mix.wav"
    approved.hardlink_to(wav)
    recut.write({**plan, "sound": []}, path)
    for _ in range(2):
        in_parts(tmp_path, out)
        assert not wav.exists() and not media.probe(out / "film.mp4").has_audio
    recut.write(plan, path)
    in_parts(tmp_path, out)
    assert wav.read_bytes() == original == approved.read_bytes()
    parts.make(path, tmp_path, out, wav=False)
    assert not wav.exists() and media.probe(out / "film.mp4").has_audio
    in_parts(tmp_path, out)
    assert wav.read_bytes() == original


@pytest.mark.parametrize("unsafe", ["unowned", "changed", "linked", "input"])
@pytest.mark.parametrize("publish", [False, True])
def test_unverified_wav_is_never_replaced_or_retired(tmp_path, unsafe, publish):
    _, plan = _sounded_list(tmp_path)
    path, out = tmp_path / "polish.json", tmp_path / "film"
    wav = out / "sound.wav"
    in_parts(tmp_path, out)
    if unsafe == "unowned":
        (out / "reuse.json").write_text("{}")
    elif unsafe == "changed":
        wav.write_bytes(b"user recording")
    elif unsafe == "linked":
        wav.rename(tmp_path / "recording.wav")
        wav.symlink_to(tmp_path / "recording.wav")
    else:
        # A real, previously delivered WAV becomes an input through a hard link.
        (tmp_path / "new-source.wav").hardlink_to(wav)
        plan["sound"][0]["file"] = "new-source.wav"
    recut.write(plan, path)
    before = {name: (out / name).read_bytes() for name in OUTPUTS}
    with pytest.raises(media.ToolError, match="unsafe output|cannot verify previous"):
        parts.make(path, tmp_path, out, wav=publish)
    assert {name: (out / name).read_bytes() for name in OUTPUTS} == before
    assert wav.is_symlink() == (unsafe == "linked")


@pytest.mark.parametrize("fail", OUTPUTS)
@pytest.mark.parametrize("after", [False, True])
def test_retiring_audio_rolls_back_with_the_other_files(tmp_path, monkeypatch, fail, after):
    stage, out = tmp_path / "next", tmp_path / "film"
    stage.mkdir()
    out.mkdir()
    for name in OUTPUTS:
        (out / name).write_text(name)
        # With --wav off there can still be a temporary WAV for AAC coding.
        (stage / name).write_text("new")
    unlink, replace = Path.unlink, Path.replace

    def stop(operation, source, target=None, **kwargs):
        affected = source if target is None else target
        interrupt = affected == out / fail and (target is None or source.parent == stage)
        if interrupt and not after:
            raise KeyboardInterrupt
        operation(source, *(() if target is None else (target,)), **kwargs)
        if interrupt:
            raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", lambda src, **kw: stop(unlink, src, **kw))
        patch.setattr(Path, "replace", lambda src, dst: stop(replace, src, dst))
        with pytest.raises(KeyboardInterrupt):
            parts._publish(stage, out, OUTPUTS[1:], retire=("sound.wav",))
    assert {p.name: p.read_text() for p in out.iterdir()} == {name: name for name in OUTPUTS}


@pytest.mark.parametrize("fail", OUTPUTS)
@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("after", [False, True])
def test_every_failed_publication_preserves_the_previous_delivery(tmp_path, monkeypatch, fail, existing, after):
    out = tmp_path / "result"
    stage = tmp_path / "stage"
    out.mkdir()
    stage.mkdir()
    for name in OUTPUTS:
        (stage / name).write_bytes(b"new")
        if existing:
            (out / name).write_text(name)
            (tmp_path / name).hardlink_to(out / name)
    replace = Path.replace

    def interrupt(self, target):
        if self == stage / fail:
            if after:
                replace(self, target)
                raise KeyboardInterrupt
            raise OSError(errno.ENOSPC, "disk full")
        return replace(self, target)

    monkeypatch.setattr(Path, "replace", interrupt)
    with pytest.raises(KeyboardInterrupt if after else OSError):
        parts._publish(stage, out, OUTPUTS)
    assert {p.name for p in out.iterdir()} == (set(OUTPUTS) if existing else set())
    if existing:
        for name in OUTPUTS:
            assert (out / name).samefile(tmp_path / name) and (out / name).read_text() == name


def test_publish_makes_no_replacements_without_a_complete_set_and_recovery_links(tmp_path, monkeypatch):
    out, stage = tmp_path / "film", tmp_path / "stage"
    out.mkdir()
    stage.mkdir()
    for name in OUTPUTS:
        (out / name).write_text(name)
    (stage / "sound.wav").write_bytes(b"new")
    with pytest.raises(media.ToolError, match="incomplete"):
        parts._publish(stage, out, OUTPUTS)
    for name in OUTPUTS[1:]:
        (stage / name).write_bytes(b"new")
    link = Path.hardlink_to

    def full(self, source):
        if self.name == "film.mp4":
            raise OSError(errno.ENOSPC, "no room for recovery links")
        link(self, source)

    monkeypatch.setattr(Path, "hardlink_to", full)
    with pytest.raises(OSError, match="recovery links"):
        parts._publish(stage, out, OUTPUTS)
    assert {p.name for p in out.iterdir()} == set(OUTPUTS)
    assert all((out / name).read_text() == name and (stage / name).read_bytes() == b"new" for name in OUTPUTS)


def test_publication_does_not_copy_over_a_backup_and_preserves_recovery_links(tmp_path, monkeypatch):
    out = tmp_path / "result"
    stage = tmp_path / "stage"
    out.mkdir()
    stage.mkdir()
    for name in OUTPUTS:
        (stage / name).write_bytes(b"new")
        (out / name).write_text(name)
    backup = tmp_path / "old.wav"
    backup.hardlink_to(out / "sound.wav")
    replace = Path.replace

    def two_errors(self, target):
        if self == stage / "film.mp4" or self.parent.name.startswith(".previous-"):
            raise OSError(errno.EIO, "device unavailable")
        return replace(self, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", two_errors)
        with pytest.raises(media.ToolError, match="could not restore"):
            parts._publish(stage, out, OUTPUTS)
    previous, = out.glob(".previous-*")
    assert (previous / "sound.wav").samefile(backup)
    assert backup.read_text() == "sound.wav"
    assert (out / "film.mp4").read_text() == "film.mp4"


@pytest.mark.parametrize("interrupt", [False, True])
@pytest.mark.parametrize("folder", [".previous-", ".polish-"])
def test_publication_is_complete_if_cleanup_fails(tmp_path, monkeypatch, capsys, folder, interrupt):
    remove = parts.shutil.rmtree

    def fail_cleanup(path):
        if path.name.startswith(folder):
            for file in sorted(path.iterdir())[:2]:
                file.unlink()
            if interrupt:
                raise KeyboardInterrupt
            raise OSError(errno.EIO, "cannot remove temporary files")
        remove(path)

    with monkeypatch.context() as patch:
        patch.setattr(parts.shutil, "rmtree", fail_cleanup)
        with parts._workspace(tmp_path) as scratch:
            for name in OUTPUTS:
                (tmp_path / name).write_text("old")
                (scratch / name).write_text("current")
            parts._publish(scratch, tmp_path, OUTPUTS)
    leftover, = tmp_path.glob(".*")
    assert leftover.name.startswith(folder) and str(leftover) in capsys.readouterr().err
    assert all((tmp_path / name).read_text() == "current" for name in OUTPUTS)


def test_failed_movie_rename_does_not_mix_two_real_edit_deliveries(tmp_path, monkeypatch):
    folder, out = tmp_path / "shot", tmp_path / "film"
    shot.make(folder, "watch", (320, 136))
    in_parts(folder, out)
    prior = {name: (out / name).read_bytes() for name in OUTPUTS}
    backup = tmp_path / "approved.wav"
    backup.hardlink_to(out / "sound.wav")
    shot.make(folder, "watch", (320, 136), contact=51)
    replace = Path.replace

    def full(self, target):
        if target == out / "film.mp4":
            raise OSError(errno.ENOSPC, "no room to deliver")
        return replace(self, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", full)
        with pytest.raises(OSError, match="no room to deliver"):
            in_parts(folder, out)
    assert prior == {name: (out / name).read_bytes() for name in OUTPUTS}
    assert (out / "sound.wav").samefile(backup)
    in_parts(folder, out)
    assert backup.read_bytes() == prior["sound.wav"] != (out / "sound.wav").read_bytes()
    assert (out / "film.mp4").read_bytes() != prior["film.mp4"]
    assert not list(out.glob(".*"))


def test_the_control_of_issue_217_makes_six_pictures_and_equals_a_plain_rebuild(tmp_path):
    folder, out = tmp_path / "shot", tmp_path / "parts"
    for direction, pictures, sounds, click in (({}, 96, 3, 96_000), ({"cut_offset": 3}, 6, 0, 96_000), ({}, 0, 0, 96_000),
                                               ({"contact": 51}, 24, 2, 102_000)):
        shot.make(folder, "watch", (320, 136), **direction)
        told = in_parts(folder, out)
        assert (told["pictures"]["made"], told["sound"]["made"]) == (pictures, sounds)
        polish.polish(folder / "polish.json", folder, tmp_path / "plain", wav=True)
        answer = compare.compare(tmp_path / "plain", out, click)
        assert answer["same"], answer
    # Three of the 27 pictures that the contact changes were there from the cut +3: the hand on 48 to 50.


def test_a_film_in_parts_does_not_depend_on_what_was_there_before(tmp_path):
    folder = tmp_path / "shot"
    for cut_offset in (0, 3, -2):
        shot.make(folder, "engine", (320, 136), contact=40, cut_offset=cut_offset)
        in_parts(folder, tmp_path / "edited")
    in_parts(folder, tmp_path / "fresh")
    assert (tmp_path / "edited/film.mp4").read_bytes() == (tmp_path / "fresh/film.mp4").read_bytes()


def test_titles_slowed_takes_and_odd_rates_are_the_same_in_parts(tmp_path):
    folder = tmp_path / "shot"
    shot.make(folder, "watch", (320, 136))
    plan = json.loads((folder / "polish.json").read_text())
    plan["pieces"] = [{"take": "plate.mp4", "from": 40, "frames": 31, "speed": 0.5}, {"title": "END", "frames": 17},
                      {"take": "insert.mp4", "from": 3, "frames": 25, "speed": 2}]
    (folder / "polish.json").write_text(json.dumps(plan))
    in_parts(folder, tmp_path / "parts")
    polish.polish(folder / "polish.json", folder, tmp_path / "plain", wav=True)
    assert compare.compare(tmp_path / "plain", tmp_path / "parts")["same"]
    assert in_parts(folder, tmp_path / "parts")["coded_again"] == 0, "a title is kept as well"


def test_a_picture_goes_into_less_room_and_comes_back_to_the_bit(tmp_path):
    rng = np.random.default_rng(1)
    grain = np.clip(120 + 4 * rng.standard_normal((90, 160, 1)) + rng.standard_normal((90, 160, 3)), 0, 255).astype(np.uint8)
    for data in (grain, np.dstack([grain, grain[..., 0]]), grain[..., 0], rng.integers(0, 256, (5, 7, 3), np.uint8),
                 np.zeros((1, 1, 3), np.uint8)):
        assert np.array_equal(reuse.unpack(reuse.pack(data), data.shape), data)
    assert len(reuse.pack(grain)) < 0.5 * grain.size
    store = reuse.Store(tmp_path, packed=True)
    store.put("ab" * 32, grain)
    assert np.array_equal(reuse.Store(tmp_path).get("ab" * 32)[0], grain)


def test_the_store_keeps_its_limit_and_touches_nothing_of_anybody_else(tmp_path):
    folder, out = tmp_path / "shot", tmp_path / "film"
    shot.make(folder, "watch", (320, 136))
    in_parts(folder, out)
    mine = [out / "kept/ab/notes.txt", out / "kept/README", out / "parts/holiday.mp4"]
    for file in mine:
        file.parent.mkdir(exist_ok=True)
        file.write_text("mine")
    before = {f.name: f.read_bytes() for f in folder.iterdir()}
    shot.make(folder, "watch", (320, 136), cut_offset=2)
    told = in_parts(folder, out, limit=9_000_000)
    assert told["removed"]["entries"] and told["removed"]["parts"]
    assert told["store_bytes"] + told["part_bytes"] < 9_000_000 + 100
    assert all(file.read_text() == "mine" for file in mine)
    assert {f: (folder / f).read_bytes() for f in ("bed.wav", "click.wav")} == {f: before[f] for f in ("bed.wav", "click.wav")}
    shot.make(folder, "watch", (320, 136), cut_offset=1)
    assert in_parts(folder, out, limit=9_000_000)["pictures"]["made"] <= 6, "the pictures near the cuts are still there"
    in_parts(folder, out, limit=0)
    polish.polish(folder / "polish.json", folder, tmp_path / "plain", wav=True)
    assert compare.compare(tmp_path / "plain", out, 96_000)["same"], "with nothing kept the film is right too"


def test_a_take_in_the_parts_folder_is_refused_before_eviction(tmp_path):
    folder, out = tmp_path / "shot", tmp_path / "film"
    shot.make(folder, "watch", (320, 136))
    take = out / "parts" / ("ef" * 32 + ".mp4")
    take.parent.mkdir(parents=True)
    (folder / "plate.mp4").rename(take)
    before = take.read_bytes()
    # Even if a take is reached through an alias, it must never enter the eviction pool.
    (folder / "plate.mp4").symlink_to(take)
    with pytest.raises(media.ToolError, match="cache"):
        in_parts(folder, out, limit=0)
    assert take.read_bytes() == before and not (out / "film.mp4").exists()


def test_eviction_requires_intact_entries_and_part_pairs(tmp_path):
    folder, out = tmp_path / "shot", tmp_path / "film"
    shot.make(folder, "watch", (320, 136))
    in_parts(folder, out)
    file = out / "parts" / ("ab" * 32 + ".mp4")
    entry = out / "kept/cd" / ("cd" * 32)
    entry.parent.mkdir(exist_ok=True)
    for path in (entry, file, file.with_suffix(".json")):
        path.write_bytes(b"artist data")
    # Replacing just the clip breaks the bond with a genuine, previously written note.
    replaced = next(p for p in (out / "parts").glob("*.mp4") if p != file)
    replaced.write_bytes(b"another film")
    before = {p: p.read_bytes() for p in (entry, file, file.with_suffix(".json"),
                                           replaced, replaced.with_suffix(".json"))}
    # A different encoding makes all the old parts eligible for eviction.
    plan = json.loads((folder / "polish.json").read_text())
    plan["crf"] = 12
    (folder / "polish.json").write_text(json.dumps(plan))
    told = in_parts(folder, out, limit=0)
    assert told["removed"]["parts"] and told["removed"]["entries"]
    assert all(p.is_file() and p.read_bytes() == data for p, data in before.items())
    in_parts(folder, tmp_path / "fresh")
    assert compare.compare(out, tmp_path / "fresh", 96_000)["same"]


def test_an_output_cache_must_not_follow_a_linked_bucket(tmp_path):
    folder, out = tmp_path / "shot", tmp_path / "film"
    shot.make(folder, "watch", (320, 136))
    other = tmp_path / "other project"
    store = reuse.Store(other)
    name = "cd" * 32
    store.put(name, np.arange(8))
    (out / "kept").mkdir(parents=True)
    (out / "kept/cd").symlink_to(other / "cd", target_is_directory=True)
    with pytest.raises(media.ToolError, match="cache"):
        in_parts(folder, out, limit=0)
    assert store.whole(name) and len(list((other / "cd").iterdir())) == 1


def test_a_referenced_part_is_safe_under_different_directory_spelling(tmp_path):
    out = tmp_path / "Film"
    out.mkdir()
    alias = tmp_path / "film"
    if not alias.exists() or not alias.samefile(out):
        pytest.skip("requires a case-insensitive volume")
    folder = tmp_path / "shot"
    shot.make(folder, "watch", (320, 136))
    in_parts(folder, out)
    original = next((out / "parts").glob("*.mp4"))
    note = original.with_suffix(".json")
    before = original.read_bytes(), note.read_bytes()
    plan = {"format": "previs-polish/1", "size": [320, 136], "fps": 24, "crf": 12,
            "pieces": [{"take": str(alias / "parts" / original.name), "frames": 1}]}
    (folder / "polish.json").write_text(json.dumps(plan))
    with pytest.raises(media.ToolError, match="cache"):
        in_parts(folder, out, limit=0)
    assert (original.read_bytes(), note.read_bytes()) == before


@pytest.mark.parametrize("via", ["store", "bucket", "frame"])
def test_a_frame_list_cannot_share_its_only_store_with_the_output_cache(tmp_path, via):
    out = tmp_path / "film"
    store = reuse.Store(out / "kept")
    picture = np.zeros((136, 320, 3), np.uint8)
    name = "21" * 32
    store.put(name, picture)
    folder = store.folder
    if via != "store":
        folder = tmp_path / "layers"
        relative = Path("21") if via == "bucket" else Path("21") / name
        link = folder / relative
        link.parent.mkdir(parents=True)
        link.symlink_to(store.folder / relative, target_is_directory=via == "bucket")
    (tmp_path / "clip.json").write_text(json.dumps({
        "format": "previs-frames/1", "size": [320, 136], "fps": 24, "store": str(folder.relative_to(tmp_path)),
        "frames": [[name, reuse.digest_array(picture)]]}))
    (tmp_path / "polish.json").write_text(json.dumps({
        "format": "previs-polish/1", "size": [320, 136], "fps": 24,
        "pieces": [{"take": "clip.json", "frames": 1}]}))
    with pytest.raises(media.ToolError, match="cache"):
        in_parts(tmp_path, out, limit=0)
    assert np.array_equal(reuse.Store(folder).get(name)[0], picture)
    assert not (out / "film.mp4").exists()


def test_recut_refuses_a_take_as_its_output_and_preserves_explicit_in_place_edits(tmp_path):
    store = reuse.Store(tmp_path / "layers", packed=True)
    picture = np.zeros((32, 48, 3), np.uint8)
    name = "43" * 32
    store.put(name, picture)
    clip, plan = tmp_path / "close.json", tmp_path / "shots.json"
    clip.write_text(json.dumps({"format": "previs-frames/1", "store": "layers", "fps": 24,
                                "size": [48, 32], "frames": [[name, reuse.digest_array(picture)]] * 3}))
    recut.write({"format": "previs-polish/1", "pieces": [{"take": clip.name, "frames": 1}]}, plan)
    source = clip.read_bytes()
    args = ["longer", str(plan), "1", "1", "--out"]
    assert recut.main([*args, str(clip)]) == media.EXIT_ERROR
    with pytest.raises(media.ToolError):
        recut.write(recut.convert(plan), clip)
    assert clip.read_bytes() == source
    take, _ = parts.open_take(clip, 24, store)
    assert np.array_equal(next(take.read([0])), picture)
    target = tmp_path / "later.json"
    assert recut.main([*args, str(target)]) == media.EXIT_OK
    assert polish.read_plan(target)[1][0].frames == 2
    assert recut.main([*args, str(plan)]) == media.EXIT_OK
    assert polish.read_plan(plan)[1][0].frames == 2
    assert recut.main(["convert", str(plan), str(plan)]) == media.EXIT_ERROR
    assert polish.read_plan(plan)[0]["format"] == "previs-polish/1"


@pytest.mark.parametrize("kind", ["file", "link", "dangling", "hardlink", "plan"])
def test_recut_never_replaces_a_different_destination(tmp_path, kind):
    plan, out, other = (tmp_path / n for n in ("current.json", "renamed.json", "other"))
    recut.write(old_plan(), plan)
    if kind == "plan":
        recut.write(old_plan(seed=1), out)
    elif kind == "file":
        out.write_bytes(b"original")
    elif kind == "hardlink":
        out.hardlink_to(plan)
    else:
        if kind == "link":
            other.write_bytes(b"keep")
        out.symlink_to(other)
    before = {p.name: (p.lstat().st_ino, p.read_bytes() if p.exists() else None) for p in tmp_path.iterdir()}
    assert recut.main(["longer", str(plan), "1", "1", "--out", str(out)]) == media.EXIT_ERROR
    assert {p.name: (p.lstat().st_ino, p.read_bytes() if p.exists() else None) for p in tmp_path.iterdir()} == before


@pytest.mark.parametrize("kind", ["link", "hardlink", "discarded", "foreign"])
def test_example_builder_refuses_unowned_destinations_before_writing(tmp_path, kind):
    builder = script("219-moving-edit/build.py")
    shot = tmp_path / "shot"
    shot.mkdir()
    other, plan = tmp_path / "other", shot / "plan.json"
    other.write_bytes(b"not part of this project")
    if kind == "foreign":
        plan.write_bytes(b"existing file")
    elif kind == "hardlink":
        plan.hardlink_to(other)
    else:
        plan.symlink_to(other if kind == "link" else tmp_path / "missing")
    old = plan.lstat().st_ino
    recipe = builder.scene.recipe()
    with pytest.raises(FileExistsError):
        builder.describe(shot, recipe, (320, 136), 16, ".mp4")
    with pytest.raises(FileExistsError):
        builder.build(shot, recipe, (320, 136))
    assert list(shot.iterdir()) == [plan] and plan.lstat().st_ino == old
    assert other.read_bytes() == b"not part of this project" and not (tmp_path / "missing").exists()


def test_example_builder_only_refreshes_private_files_and_keeps_last_good_take(tmp_path, monkeypatch):
    builder = script("219-moving-edit/build.py")
    given, size = builder.scene.recipe(), (320, 136)
    builder.describe(tmp_path, given, size, 16, ".mp4")
    builder.describe(tmp_path, given, size, 12, ".mp4", refresh=True)
    assert polish.read_plan(tmp_path / "plan.json")[0]["crf"] == 12
    sentinel = tmp_path / "source"
    sentinel.write_bytes(b"approved")
    linked = tmp_path / "wide.mp4"
    linked.symlink_to(sentinel)
    with pytest.raises(FileExistsError):
        builder.build(tmp_path, given, size, refresh=True)
    assert linked.is_symlink() and not (tmp_path / "hum.wav").exists()
    assert sentinel.read_bytes() == b"approved"
    sound = tmp_path / "hum.wav"
    sound.write_bytes(b"prior sound")

    def fail(cmd, **kwargs):
        Path(cmd[-1]).write_bytes(b"cut short")
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(builder.subprocess, "run", fail)
    with pytest.raises(subprocess.CalledProcessError):
        builder.write_sound(sound, np.zeros(24), refresh=True)
    assert sound.read_bytes() == b"prior sound"
    assert not list(tmp_path.glob(".shot-*"))


def test_a_full_disk_costs_what_is_kept_and_not_the_film(tmp_path, monkeypatch):
    folder, write = tmp_path / "shot", reuse.Store._write
    shot.make(folder, "watch", (320, 136))

    def full(self, target, name, head, body):
        if len(body) > 20_000:
            raise OSError(errno.ENOSPC, "No space left on device")
        write(self, target, name, head, body)
    monkeypatch.setattr(reuse.Store, "_write", full)
    told = in_parts(folder, tmp_path / "film")
    assert told["not_kept_for_lack_of_room"] >= 96
    polish.polish(folder / "polish.json", folder, tmp_path / "plain", wav=True)
    assert compare.compare(tmp_path / "plain", tmp_path / "film", 96_000)["same"]


def test_an_interrupted_run_leaves_the_last_film_and_nothing_half_written(tmp_path, monkeypatch):
    folder, out = tmp_path / "shot", tmp_path / "film"
    shot.make(folder, "watch", (320, 136))
    in_parts(folder, out)
    last = (out / "film.mp4").read_bytes()
    shot.make(folder, "watch", (320, 136), cut_offset=3)
    with monkeypatch.context() as patch:
        code, count = parts.Room._code, []

        def stop(self, part, pictures):
            count.append(part)
            if len(count) == 3:
                raise KeyboardInterrupt
            return code(self, part, pictures)
        patch.setattr(parts.Room, "_code", stop)
        with pytest.raises(KeyboardInterrupt):
            in_parts(folder, out, jobs=1)
    assert (out / "film.mp4").read_bytes() == last
    assert not [f for f in out.rglob(".*") if f.exists()]
    in_parts(folder, out)
    in_parts(folder, tmp_path / "fresh")
    assert (out / "film.mp4").read_bytes() == (tmp_path / "fresh/film.mp4").read_bytes()


def test_a_take_that_changes_under_its_name_is_noticed(tmp_path):
    folder, out = tmp_path / "shot", tmp_path / "film"
    shot.make(folder, "watch", (320, 136))
    in_parts(folder, out)
    (folder / "plate.mp4").write_bytes((folder / "insert.mp4").read_bytes())
    assert in_parts(folder, out)["pictures"]["made"] == 72


# ------------------------------------------------------------------------------------------------
# Behind the hand
# ------------------------------------------------------------------------------------------------
study = script("219-moving-edit/study.py")


def test_default_study_allows_the_shadow_just_before_the_reveal():
    preview = json.loads((ROOT / "evidence/219-moving-edit/study.json").read_text())
    first = preview["first"]["edits"]
    assert first["another wheel behind the hand"]["changed_while_covered"] == "91"
    assert study.edits_pass(first, study.scene.RECIPE, tuple(preview["size"]))
    assert study.edits_pass(preview["withheld"]["edits"], study.scene.WITHHELD, tuple(preview["size"]))


@pytest.mark.parametrize("change", ["none", "pixel", "foreground", "occlusion", "missing", "tool", "gap", "empty",
                                    "uncovered", "boundary", "indirect"])
def test_study_exit_status_enforces_the_protected_pixels_and_both_refusals(tmp_path, monkeypatch, change):
    result = json.loads((ROOT / "evidence/219-moving-edit/mac-study-release.json").read_text())
    edits, faults = result["withheld"]["edits"], result["withheld"]["faults"]
    wheel = edits["another wheel behind the hand"]
    if change == "pixel":
        wheel["protected"]["changed"] = 1
    elif change == "foreground":
        edits["another wheel for the whole shot"]["protected"]["hand_or_its_shadow_changed"] = 1
    elif change == "occlusion":
        wheel["changed_while_covered"] = "76"
    elif change == "missing":
        del wheel["protected"]
    elif change == "tool":
        faults["a gap of one sample in the sound"]["tool_refuses_too"] = False
    elif change == "gap":
        del faults["a gap of one sample in the sound"]
    elif change == "empty":
        faults.clear()
    elif change == "uncovered":
        wheel["covered"] = "74-78, 80-84"
    elif change == "boundary":
        wheel["last_visible_and_first_visible"] = [73, 86]
    elif change == "indirect":
        wheel["changed_while_covered"] = "84"

    def replay(folder, *_):
        folder.mkdir(parents=True)
        return result[folder.parent.name][folder.name]

    def reference(base, size):
        # Fixed independent controls for the two 1920 × 822 trials.
        assert size == (1920, 822)
        covered = range(77, 92) if base is study.scene.RECIPE else range(74, 85)
        return list(covered), {"another wheel behind the hand": "", "another wheel for the whole shot": ""}

    out = tmp_path / "result"
    monkeypatch.setattr(study, "wheel_reference", reference)
    monkeypatch.setattr(study, "edits", replay)
    monkeypatch.setattr(study, "faults", replay)
    monkeypatch.setattr(sys, "argv", ["study.py", str(out), "--height", "822"])
    assert study.main() == (0 if change == "none" else 1)
    assert json.loads((out / "result.json").read_text())["all_as_it_should_be"] == (change == "none")


@pytest.mark.parametrize("name", ["cut +3", "contact +3", "another wheel behind the hand", "a quieter strike"])
def test_a_direction_in_the_withheld_scene_makes_what_changes_and_nothing_else(tmp_path, name):
    told = study.edits(tmp_path, study.scene.WITHHELD, (320, 136), {"first film", name, "undo"})
    assert all(one["right"] for one in told.values()), told
    one = told[name]
    differ = one["pictures_that_differ_from_the_first_film"]
    count = sum(int(b or a) - int(a) + 1 for a, _, b in (r.partition("-") for r in differ.split(", ") if r))
    # A change of the last bit can be lost between RGB and the video. Nothing else may be made for nothing.
    assert count <= one["pictures_made"] <= count + 3
    assert (one["pictures_made"], one["sounds_made"]) == {"cut +3": (3, 0), "a quieter strike": (0, 2)}.get(
        name, (one["pictures_made"], one["sounds_made"]))
    assert one["layers_drawn"]["hand"] == one["layers_drawn"]["hand shadow"] == 0
    assert told["undo"]["pictures_made"] == told["undo"]["pictures_coded"] == 0
    if "protected" in one:
        assert one["protected"]["changed"] == one["protected"]["hand_or_its_shadow_changed"] == 0
        assert one["protected"]["pixels"] > 500_000 and one["changed_there"] == [False, True]


def test_every_planted_fault_is_refused_and_repaired(tmp_path):
    told = study.faults(tmp_path, study.scene.RECIPE, (320, 136))
    assert len(told) == 18
    assert any("picture" in f for f in told["one picture two fifths late"]["faults"])
    assert all(one["refused"] and one["right_after_repair"] for one in told.values()), told
    # Faults of the finished file: the last check of the tool would not have let them out either.
    assert [one["tool_refuses_too"] for one in told.values() if "tool_refuses_too" in one] == [True] * 8
    hurt = told["damaged entries"]
    assert hurt["noticed"] == hurt["damaged"] > 100 and hurt["as_before_after_one_run"] >= 2
    late = told["the same late sound twice"]["faults"]
    assert sum("blocks of sound are not on their place in time" in f for f in late) == 2


def test_timing_driver_reads_the_finished_edit_report(tmp_path, monkeypatch):
    bench = script("219-moving-edit/bench.py")

    def finish(args, **options):
        assert options["check"] and Path(args[1]).is_file()
        old = {"pictures": {"made": 3}, "sound": {"made": 0}, "coded_again": 12}
        (tmp_path / "film").mkdir()
        (tmp_path / "film/report.json").write_text(json.dumps({"reuse": old}))

    monkeypatch.setattr(bench.subprocess, "run", finish)
    work = bench.run("parts", tmp_path, {}, 3, (320, 136), 16, False)
    assert work == {"pictures_made": 3, "sounds_made": 0, "pictures_coded": 12}


@pytest.mark.parametrize("damaged", (True, False))
def test_verification_is_charged_to_every_delivery_and_a_late_fault_fails(tmp_path, monkeypatch, damaged):
    bench = script("219-moving-edit/bench.py")
    clock, compared = [0], []
    monkeypatch.setattr(bench, "EDITS", {"contact": ({"part__contact": 111}, 0)})
    monkeypatch.setattr(bench, "memory", lambda pid: 123)
    monkeypatch.setattr(bench.time, "perf_counter", lambda: clock[0])

    def make(way, folder, given, by, size, crf, draw):
        clock[0] += 2
        (folder / "film").mkdir(parents=True)
        for file in (folder / "film/film.mp4", folder / "film/sound.wav"):
            file.write_text(way)
        return {"seconds": 2, "memory": 123}

    def check(good, actual, count, cue):
        clock[0] += 3
        way = actual[0].read_text()
        assert good != actual and (count, cue) == (144, 222000)
        assert all(f.read_text() == ("parts" if way == "parts" else "clean") for f in good)
        compared.append(way)
        late = damaged and way == "parts" and len(compared) > 8
        return {"right": not late, "faults": ["late"] if late else []}

    monkeypatch.setattr(bench, "run", make)
    monkeypatch.setattr(bench, "judge", check)
    out = tmp_path / "trial"
    monkeypatch.setattr(sys, "argv", ["bench.py", str(out)])
    assert bench.main() == int(damaged)
    result = json.loads((out / "result.json").read_text())
    assert compared == [w for i in range(3) for w in bench.WAYS[i:] + bench.WAYS[:i]]
    assert len(result["faults"]) == int(damaged)
    if damaged:
        assert result["faults"][0]["faults"] == ["late"]
    assert [r["seconds"] for r in result["runs"]] == [5] * 12
    assert all(r["editor_seconds"] == 2 and r["judge_seconds"] == 3 for r in result["runs"])
    assert result["edits"]["contact"].get("faster_than_reuse") == (None if damaged else [1, 1, 1])
    assert all(r["seconds"] == 2 for r in result["references"])


@pytest.mark.parametrize("failure", ["missing report", "editor exit", "judge crash", "reference"])
def test_timing_driver_keeps_a_failed_delivery_and_the_completed_work(tmp_path, monkeypatch, failure):
    import subprocess

    bench = script("219-moving-edit/bench.py")
    monkeypatch.setattr(bench, "EDITS", {"first": ({}, 0)})
    out = tmp_path / "trial"
    monkeypatch.setattr(sys, "argv", ["bench.py", str(out)])
    attempts = []

    def make(way, folder, *args):
        attempts.append(way)
        if failure == "reference":
            raise RuntimeError("no reference")
        if way == "pieces" and failure == "editor exit":
            raise subprocess.CalledProcessError(7, ["simulate"])
        if way == "pieces" and failure == "missing report":
            raise FileNotFoundError("private path")
        (folder / "film").mkdir(parents=True)
        for file in bench.film(folder):
            file.write_text(way)
        return {}

    def check(*args):
        if attempts[-1] == "pieces":
            raise ValueError("judge crash")
        return {"right": True, "faults": []}

    monkeypatch.setattr(bench, "run", make)
    monkeypatch.setattr(bench, "judge", check)
    with pytest.raises((FileNotFoundError, subprocess.CalledProcessError, ValueError, RuntimeError)):
        bench.main()
    record = (out / "result.json").read_text()
    assert "private path" not in record
    result = json.loads(record)
    assert result["status"] == "failed" and not result["edits"]
    step = result["faults"][-1]
    assert step["stage"] == {"reference": "reference", "judge crash": "judge"}.get(failure, "editor")
    assert step["edit"] == "first"
    if failure == "reference":
        assert not result["runs"] and step["way"] == "clean"
    else:
        assert [r["way"] for r in result["runs"]] == ["clean"]
        assert (step["round"], step["way"]) == (1, "pieces")
    if failure == "editor exit":
        assert step["exit_code"] == 7


@pytest.mark.parametrize("omit", ["file", "counts"])
def test_timing_driver_refuses_a_stale_report_on_the_second_edit(tmp_path, monkeypatch, omit):
    bench = script("219-moving-edit/bench.py")
    folder = tmp_path / "film"
    folder.mkdir()
    previous = folder / "reuse.json"
    previous.write_text("cache index")
    calls = []

    def deliver(args, **options):
        if not calls:
            work = {"pictures": {"made": 144}, "sound": {"made": 3}}
            (folder / "report.json").write_text(json.dumps({"reuse": work}))
        elif omit == "counts":
            (folder / "report.json").write_text("{}")
        calls.append(args)

    monkeypatch.setattr(bench.subprocess, "run", deliver)
    assert bench.run("reuse", tmp_path, {}, 0, (320, 136), 16, True)["pictures_made"] == 144
    with pytest.raises((FileNotFoundError, ValueError)):
        bench.run("reuse", tmp_path, {}, 3, (320, 136), 16, False)
    assert len(calls) == 2 and previous.read_text() == "cache index"
