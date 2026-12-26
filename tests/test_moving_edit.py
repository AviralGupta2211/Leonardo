"""An approved camera stays with its shot, and an edit behind a crossing foreground makes only what it changes.

Films are held against clean rebuilds by the comparison of evidence/217-selective-edit, which decodes them
with ffmpeg and knows nothing of plans or stores.
"""

import copy
import importlib.util
import json
import random
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "previs" / "finish"))
import media
import polish
import recut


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
