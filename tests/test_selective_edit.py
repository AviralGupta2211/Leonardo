"""An edit makes only the pictures and sounds it changes, and the film is the one a full rebuild gives.

What is right comes from clean rebuilds, decoded by a comparison that knows nothing of the store.
How much was made is counted at the function that develops a picture, not read from the report.
"""

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "previs" / "finish"))
import media
import polish
import reuse


def script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "evidence/217-selective-edit" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


shot, compare = script("shot"), script("compare")
SIZE = (320, 136)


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


class Room:
    """One folder of takes, one film made with reuse, and clean rebuilds to hold it against."""

    def __init__(self, folder: Path, monkeypatch):
        self.folder, self.pictures, self.sounds, self.clean = folder, [], [], 0
        develop, layer, give = polish.develop, polish.layer, polish.splice.give_sound
        monkeypatch.setattr(polish, "ProcessPoolExecutor", Here)
        monkeypatch.setattr(polish, "develop", lambda *a: self.pictures.append(a[3]) or develop(*a))
        monkeypatch.setattr(polish, "layer", lambda *a: self.sounds.append(a[0]["file"]) or layer(*a))
        monkeypatch.setattr(polish.splice, "give_sound", lambda *a: self.sounds.append("mix") or give(*a))

    def direct(self, name="watch", **direction):
        shot.make(self.folder / "shot", name, SIZE, **direction)

    def film(self, out: str, keep: bool) -> tuple[list, list]:
        """Make the film, and say which pictures and sounds were really made for it."""
        self.pictures.clear()
        self.sounds.clear()
        plan = self.folder / "shot" / "polish.json"
        self.report = polish.polish(plan, plan.parent, self.folder / out, jobs=1, keep=keep, wav=True)
        return sorted(self.pictures), sorted(self.sounds)

    def edit(self) -> tuple[list, list]:
        """The film with reuse. It must equal a clean rebuild, and the report must agree with the count."""
        made = self.film("reused", True)
        assert self.report["reuse"]["pictures"]["made"] == len(made[0])
        assert self.report["reuse"]["sound"]["made"] == len(made[1])
        self.why = self.report["reuse"]["pictures"]["why"]
        self.before, self.clean = self.folder / f"clean{self.clean}", self.clean + 1
        self.now = self.folder / f"clean{self.clean}"
        assert self.film(self.now.name, False)[0] == list(range(96))
        assert not (self.now / "kept").exists() and not (self.now / "reuse.json").exists()
        cue = json.loads((self.folder / "shot/edit.json").read_text())["cue_sample"]
        answer = compare.compare(self.now, self.folder / "reused", cue)
        assert answer["same"], answer
        self.click = answer["sound"]["click"][1]
        return made

    def changed(self) -> list[int]:
        """The pictures in which the last two clean rebuilds differ."""
        return compare.compare(self.before, self.now)["different_pictures"]


@pytest.fixture
def room(tmp_path, monkeypatch):
    return Room(tmp_path, monkeypatch)


def entries(room: Room, kind: str) -> list[Path]:
    """The kept files of the last film, in the order of its report."""
    rows = json.loads((room.folder / "reused/reuse.json").read_text())[kind]
    store = reuse.Store(room.folder / "reused/kept")
    names = [store.name("picture" if kind == "pictures" else "sound", row["parts"]) for row in rows]
    return [store.folder / name[:2] / name for name in names]


def test_a_moved_cut_makes_six_pictures_and_no_sound_and_undo_makes_nothing(room):
    room.direct()
    assert room.edit() == (list(range(96)), ["bed.wav", "click.wav", "mix"])
    assert room.click == 96_000
    room.direct(cut_offset=3)
    assert room.edit() == ([48, 49, 50, 72, 73, 74], [])
    assert room.changed() == [48, 49, 50, 72, 73, 74]
    assert room.click == 96_000
    assert room.why == {"source picture changed": "48-50, 72-74"}
    room.direct(cut_offset=-2)
    assert room.edit() == ([46, 47, 70, 71], [])
    room.direct()
    assert room.edit() == ([], [])


def test_the_cut_marker_alone_makes_nothing_on_the_continuous_take(room):
    room.direct(variant="continuous")
    room.edit()
    room.direct(variant="continuous", cut_offset=3)
    assert json.loads((room.folder / "shot/edit.json").read_text())["cut"] == 51
    assert room.edit() == ([], [])


@pytest.mark.parametrize("variant", ["cut", "continuous"])
def test_a_moved_contact_takes_the_click_and_the_wheel_with_it(room, variant):
    room.direct(variant=variant)
    room.edit()
    room.direct(variant=variant, contact=51)
    pictures, sounds = room.edit()
    assert room.click == 102_000
    assert sounds == ["click.wav", "mix"], "the bed stays"
    assert pictures == room.changed()
    assert pictures == (list(range(48, 75)) if variant == "cut" else list(range(25, 75)))


def test_another_shot_with_rain_a_jolt_and_a_fade(room):
    room.direct("engine", contact=40, cut_offset=-1)
    room.edit()
    room.direct("engine", contact=40, cut_offset=1)
    pictures, sounds = room.edit()
    assert set(pictures) >= set(room.changed()) == {39, 40, 63, 64}
    # The jolt fades but never ends, and near() lets go of it only for whole pieces. No frame is lost to it.
    assert (pictures, sounds) == ([39, 40, 63, 64], [])
    assert room.click == 80_000
    room.direct("engine", contact=43, cut_offset=1)
    pictures, sounds = room.edit()
    assert set(pictures) >= set(room.changed()) and min(pictures) == 41, "the old jolt showed first on 41"
    assert sounds == ["click.wav", "mix"]


def test_a_source_that_changed_under_the_same_name_is_noticed_and_undone(room):
    room.direct()
    room.edit()
    take, sound = room.folder / "shot/plate.mp4", room.folder / "shot/bed.wav"
    first = take.read_bytes(), sound.read_bytes()
    marked = [f.copy() for f in media.read_frames(take)]
    for frame in marked[10:15]:
        frame[20:40, 20:40] = 255
    rows = iter(marked)
    draw, shot.draw = shot.draw, lambda *_: next(rows)
    try:
        shot.write_take(take, {}, "plate", [{"source_frame": 0, "cg_frame": 0}] * 96, SIZE)
    finally:
        shot.draw = draw
    assert room.edit() == (list(range(10, 15)), []) and room.changed() == list(range(10, 15))
    shot.write_sound(sound, 0.05 * np.sin(np.arange(192_000) / 40))
    assert room.edit() == ([], ["bed.wav", "mix"])
    take.write_bytes(first[0])
    sound.write_bytes(first[1])
    assert room.edit() == ([], [])


def test_damaged_entries_are_made_again(room):
    room.direct()
    room.edit()
    pictures, sounds = entries(room, "pictures"), entries(room, "sound")
    flipped = bytearray(pictures[5].read_bytes())
    flipped[-1000] ^= 1
    pictures[5].write_bytes(flipped)
    pictures[6].write_bytes(pictures[6].read_bytes()[:-3])
    pictures[7].write_bytes(pictures[8].read_bytes())  # whole and sound, but the wrong picture
    pictures[9].write_bytes(b"")
    pictures[10].unlink()
    sounds[1].write_bytes(sounds[0].read_bytes())
    room.direct(cut_offset=1)
    assert room.edit() == ([5, 6, 7, 9, 10, 48, 72], ["click.wav"])
    assert room.why["the kept one is damaged"] == "5-7, 9"
    room.direct(cut_offset=2)
    assert room.edit() == ([49, 73], []), "the repaired ones are good again"


def test_a_damaged_piece_is_put_together_from_kept_pictures(room):
    room.direct()
    room.edit()
    for piece in (room.folder / "reused/pieces").glob("*.mp4"):
        piece.write_bytes(piece.read_bytes()[:-50])
    assert room.edit() == ([], [])


def test_the_comparison_catches_a_store_that_forgets_the_source(room, monkeypatch):
    """The mistake this must never make: an old picture that passes for the new one."""
    name = reuse.Store.name
    monkeypatch.setattr(reuse.Store, "name", lambda self, kind, parts: name(
        self, kind, {k: v for k, v in parts.items() if k != "source picture"}))
    room.direct()
    room.film("reused", True)
    room.direct(cut_offset=3)
    assert room.film("reused", True) == ([], []), "it believes that nothing changed"
    room.film("clean", False)
    answer = compare.compare(room.folder / "clean", room.folder / "reused")
    assert not answer["same"]
    assert answer["different_pictures"] == [48, 49, 50, 72, 73, 74]


def test_two_equal_films_without_the_click_are_refused(room):
    assert compare.onset(np.zeros((192_000, 2), np.int32)) is None
    assert compare.onset(np.zeros((1, 2), np.int32)) is None and compare.onset(np.zeros((0, 2), np.int32)) is None
    first = np.zeros((9, 2), np.int32)
    first[0] = 2**30
    assert compare.onset(first) == 0
    room.direct()
    path = room.folder / "shot/polish.json"
    plan = json.loads(path.read_text())
    del plan["sound"][1]
    path.write_text(json.dumps(plan))
    room.film("reused", True)
    room.film("clean", False)
    films = room.folder / "clean", room.folder / "reused"
    assert compare.compare(*films)["same"]
    answer = compare.compare(*films, 96_000)
    assert not answer["same"] and answer["sound"]["click"] == [None, None]


def test_matching_bad_movie_tracks_cannot_hide_behind_correct_wavs(room):
    room.direct()
    room.film("original", False)
    original = room.folder / "original"
    folders = room.folder / "first", room.folder / "second"
    for folder in folders:
        folder.mkdir()
        shutil.copyfile(original / "sound.wav", folder / "sound.wav")
    for fault, audio in {
        "mute": ["-map", "1:a:0", "-af", "volume=0", "-c:a", "aac"],
        "padding": ["-map", "1:a:0", "-af", "adelay=2000S:all=1,atrim=end_sample=192000", "-c:a", "aac"],
        # Shift timestamps alone, once from the start (omit AAC priming), once inside the track.
        "start": ["-map", "0:a:0", "-c:a", "copy", "-bsf:a", r"noise=drop=lt(pts\,0),setts=ts=TS+2000"],
        "gap": ["-map", "0:a:0", "-c:a", "copy", "-bsf:a", r"setts=ts=TS+if(gte(N\,16)\,2000\,0)"],
    }.items():
        movie = folders[0] / "film.mp4"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(original / "film.mp4"),
            "-i", str(original / "sound.wav"), "-map", "0:v:0", "-c:v", "copy", *audio, str(movie),
        ], check=True)
        shutil.copyfile(movie, folders[1] / "film.mp4")
        if fault in ("start", "gap"):
            assert abs(compare.onset(compare.samples(movie)) - 96_000) <= 200
        assert compare.compare(*folders)["same"]
        answer = compare.compare(*folders, 96_000)
        assert answer["sound"]["click"] == [96_000, 96_000]
        assert not answer["same"] and not answer["click_in_place"]
        for at in answer["coded_sound"]["click"]:
            if fault == "mute":
                assert at is None
            else:
                assert at is not None and abs(at - 98_000) <= 200


def test_grade_and_camera_are_part_of_the_name(room):
    room.direct()
    room.edit()
    path = room.folder / "shot/polish.json"
    plan = json.loads(path.read_text())
    plan["pieces"][1]["warm"] = 0.4
    path.write_text(json.dumps(plan))
    assert room.edit()[0] == list(range(48, 72))
    assert room.why == {"look changed": "48-71"}
    plan["pieces"][2]["view"] = [[1.04, 0.5, 0.5], [1.1, 0.5, 0.5]]
    path.write_text(json.dumps(plan))
    pictures, _ = room.edit()
    assert pictures == list(range(73, 96)), "the first picture of a push-in stands where it stood"


def test_titles_are_always_made(room):
    room.direct()
    path = room.folder / "shot/polish.json"
    plan = json.loads(path.read_text())
    plan["pieces"][2] = {"title": "END", "frames": 24}
    path.write_text(json.dumps(plan))
    room.edit()
    for piece in (room.folder / "reused/pieces").glob("*.mp4"):
        piece.unlink()
    assert room.edit() == (list(range(72, 96)), [])


def test_a_sound_replaced_while_it_is_read_is_not_kept(room, monkeypatch):
    room.direct()
    layer = polish.layer

    def swapped(given, base, *rest):
        out = layer(given, base, *rest)
        shot.write_sound(base / given["file"], np.zeros(100))
        return out

    monkeypatch.setattr(polish, "layer", swapped)
    with pytest.raises(media.ToolError, match="sound source changed"):
        room.film("reused", True)
    assert not (room.folder / "reused/film.mp4").exists()


@pytest.mark.parametrize("direction", [{"cut_offset": 4}, {"cut_offset": -4}, {"contact": 57}])
def test_a_direction_outside_the_timing_model_is_refused(room, direction):
    with pytest.raises(ValueError, match="must be an integer from"):
        room.direct(**direction)
    assert not (room.folder / "shot").exists()
