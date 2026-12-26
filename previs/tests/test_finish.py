"""Joining takes, their sound, and reading a camera move: on clips made here, with known answers."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "finish"))
import cuts
import media
import motion
import sound
import splice

W, H, FPS = 420, 180, 24


def take(path: Path, colour: tuple, frames: int, tone: float, level: float = 0.1,
         matrix: str = "bt709") -> Path:
    """A plain picture with a bright bar that moves one pixel a frame, so every frame is itself."""
    colours = {"bt709": ("bt709", "bt709"), "bt601": ("bt601", "smpte170m")}[matrix]
    command = [*media.FFMPEG, "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r",
               str(FPS), "-i", "-", "-f", "lavfi", "-i",
               f"sine=f={tone}:r=48000:d={frames / FPS},volume={level / 0.125}", "-vf",
               f"scale=out_color_matrix={colours[0]}:out_range=tv,format=yuv420p", "-c:v",
               "libx264", "-crf", "8", "-colorspace", colours[1], "-color_primaries", "bt709",
               "-color_trc", "bt709", "-c:a", "pcm_s16le", "-shortest", str(path)]
    data = np.full((frames, H, W, 3), colour, np.uint8)
    for n in range(frames):
        data[n, 20:40, 10 + 2 * n:20 + 2 * n] = 255
    subprocess.run(command, input=data.tobytes(), check=True)
    return path


def bar(frame: np.ndarray) -> int:
    """Which frame of its take a picture is."""
    row = frame[30].astype(int).min(-1)
    return round((np.flatnonzero(row > 235).mean() - 14.5) / 2)


@pytest.fixture
def edit(tmp_path):
    """Three takes in three colours, an edit of them, and a function that makes the film."""
    folder = tmp_path / "takes"
    folder.mkdir()
    take(folder / "a.mov", (150, 60, 40), 40, 300)
    take(folder / "b.mov", (40, 120, 60), 48, 500, level=0.05, matrix="bt601")
    take(folder / "c.mov", (50, 60, 150), 40, 700)
    plan = {"format": "previs-edit/1", "film": "three", "fps": FPS, "width": W, "height": H,
            "shots": [{"shot": 1, "take": "a.mov", "frames": 30},
                      {"shot": 2, "take": "b.mov", "frames": 26, "from_frame": 15, "carry": 0.3},
                      {"shot": 3, "take": "c.mov", "frames": 34}],
            "sound": [{"make": "wind", "gain_db": -20}], "label": "AI-generated video"}

    def make(draft: Path | None = None, **change) -> dict:
        (tmp_path / "edit.json").write_text(json.dumps({**plan, **change}))
        return splice.splice(tmp_path / "edit.json", folder, tmp_path / "out",
                             media.Draft.open(draft) if draft else None, say=lambda *_: None)
    make.folder, make.film = folder, tmp_path / "out" / "three.mp4"
    return make


def test_a_film_holds_exactly_the_frames_that_were_chosen(edit):
    report = edit()
    frames = list(media.read_frames(edit.film))
    assert len(frames) == report["frames"] == 90
    want = [*range(30), *range(15, 41), *range(34)]
    assert [bar(f) for f in frames] == want
    middle = [frames[n][100, 380].astype(int) for n in (10, 40, 70)]
    for got, colour in zip(middle, ((150, 60, 40), (40, 120, 60), (50, 60, 150)), strict=True):
        assert np.abs(got - colour).max() <= 4, "a take in the old colour matrix must be converted"
    assert media.probe(edit.film).colour["color_space"] == "bt709"
    assert abs(report["sound"]["lufs"] + 14) <= 0.3 and report["sound"]["peak_db"] <= -0.9


def test_a_new_take_changes_its_own_shot_only(edit):
    edit()
    take(edit.folder / "b2.mov", (90, 90, 30), 48, 500)
    report = edit(shots=[{"shot": 1, "take": "a.mov", "frames": 30},
                         {"shot": 2, "take": "b2.mov", "frames": 26},
                         {"shot": 3, "take": "c.mov", "frames": 34}])
    assert [s["same_as_before"] for s in report["shots"]] == [True, False, True]


def test_an_edit_that_cannot_work_says_why(edit, tmp_path):
    one = {"shot": 1, "take": "a.mov", "frames": 30}
    media.run([*media.FFMPEG, "-f", "lavfi", "-i", "color=s=80x20", "-frames:v", "1",
               str(tmp_path / "small.png")])
    for change, message in (
            ({"shots": [{**one, "from_frame": 20}]}, "needs frames 20 to 49 of a.mov, which has 40"),
            ({"shots": [{"shot": 1, "take": "a.mov"}]}, "has no length"),
            ({"shots": [{**one, "gain": 3}]}, 'a shot has no setting "gain": it takes shot, take'),
            ({"shots": [{**one, "carry": "1"}]}, '"carry" of a shot must be a number, not "1"'),
            ({"shots": [{**one, "mirror": 1}]}, '"mirror" of a shot must be true or false, not 1'),
            ({"shots": [{"take": "a.mov"}]}, 'needs "shot", a number'),
            ({"shots": [{**one, "shot": 2}, one]}, "order of the draft, each of them once"),
            ({"shots": [one, one]}, "order of the draft, each of them once"),
            ({"shots": []}, 'no "shots"'),
            ({"film": "two words"}, 'needs "film"'),
            ({"fadeout": 2}, 'the edit has no setting "fadeout"'),
            ({"sound": [{"file": "rain.wav"}]}, "no such sound: .*rain.wav"),
            ({"sound": [{"gain_db": 3}]}, 'needs a file, or "make": "wind"'),
            ({"label": {"text": "AI", "size": 0.01}}, "at least 4% of the frame"),
            ({"label": {"text": "AI", "at": "left"}}, '"at" of the label is one of bottom left'),
            ({"label": {"size": 0.05}}, 'the label needs "text" or "picture"'),
            ({"label": {"picture": "small.png"}}, "small.png is 80x20. A label picture is as large"),
            ({"label": {"picture": "none.png"}}, "could not read the label")):
        with pytest.raises(media.ToolError, match=message):
            edit(**change)


def test_the_finished_file_is_no_louder_than_asked(edit, tmp_path):
    """Coding adds to the peaks of a sound as sharp as this, so the file itself has to be measured."""
    rng = np.random.default_rng(4)
    clicks = np.where(rng.random((96000, 2)) > 0.9, np.sign(rng.standard_normal((96000, 2))), 0)
    media.run([*media.FFMPEG, "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", "-",
               str(tmp_path / "clicks.wav")], data=clicks.astype("<f4").tobytes())
    said = edit(sound=[{"file": "clicks.wav", "gain_db": -6}])["sound"]
    lufs, peak = sound.loudness(sound.load(edit.film))
    assert peak <= -1 and (said["lufs"], said["peak_db"]) == (round(lufs, 1), round(peak, 1))


def drawn(folder: Path, width: int, height: int, *, codes: tuple = ("a", "b", "c")) -> Path:
    """A draft folder with just enough in it to join a film: three shots, the last one spoken."""
    lengths, start, shots = (30, 26, 34), 0, []
    for index, frames in enumerate(lengths, 1):
        shots.append({"index": index, "start": start, "frames": frames})
        start += frames
    (folder / "shots").mkdir(parents=True)
    spec = [{"index": n, "code": c, "speech": [{"who": "x"}] if n == 2 else []}
            for n, c in enumerate("abc", 1)]
    for name, data in (("timeline.json", {"fps": FPS, "width": width, "height": height,
                                          "frames": start, "shots": shots}),
                       ("spec.json", {"shots": spec}),
                       ("shots/drawn.json", dict(zip("123", codes, strict=True)))):
        (folder / name).write_text(json.dumps(data))
    take(folder / "clean.mp4", (90, 90, 90), start, 200)
    return folder


def test_a_film_with_its_draft(edit, tmp_path):
    """The draft gives the lengths, knows who speaks, and is shown above a film of another size."""
    lines = [{"shot": 1, "take": "a.mov"},
             {"shot": 2, "take": "b.mov", "from_frame": 15, "carry": 0.8},
             {"shot": 3, "take": "c.mov"}]
    report = edit(draft=drawn(tmp_path / "draft", W, H), width=2 * W + 20, height=2 * H + 8,
                  shots=lines)
    both = media.probe(tmp_path / "out/three-beside-draft.mp4")
    assert (both.width, both.height, both.frames) == (2 * W + 20, 2 * (2 * H + 8), 90)
    assert any("shot 2 runs on for 0.3 s, not 0.8 s" in note for note in report["notes"])
    lines[1]["mirror"] = True  # somebody listened, and there is no voice at the end
    report = edit(draft=tmp_path / "draft", shots=lines)
    assert not any("runs on" in note for note in report["notes"])
    with pytest.raises(media.ToolError, match="another shape than its draft"):
        edit(draft=tmp_path / "draft", width=W, height=2 * H)


def test_a_draft_that_changed_since_it_was_drawn_is_refused(tmp_path):
    old = drawn(tmp_path / "draft", W, H, codes=("a", "x", "c"))
    with pytest.raises(media.ToolError, match="shot 2 of the draft .* run render with --shots 2"):
        media.Draft.open(old)


def test_a_film_without_a_label_is_reported(edit):
    assert any("no label" in note for note in edit(label=None)["notes"])


# ------------------------------------------------------------------------------------------------
# Sound
# ------------------------------------------------------------------------------------------------
def tone(seconds: float, level: float, pitch: float = 440) -> np.ndarray:
    wave = level * np.sin(2 * np.pi * pitch * np.arange(round(seconds * sound.RATE)) / sound.RATE)
    return np.stack([wave, wave], -1).astype(np.float32)


def test_shots_keep_their_length_and_carried_sound_runs_on():
    loud, quiet = tone(3, 0.4), tone(3, 0.02, 900)
    one = sound.piece(loud, 0, sound.RATE)
    held = sound.piece(loud, 0, sound.RATE, carry=0.8)
    two = sound.piece(quiet, 0, sound.RATE)
    plain, carried = (sound.lay([first, two]) for first in (one, held))
    assert len(plain) == len(carried) == 2 * sound.RATE
    late = slice(round(1.45 * sound.RATE), round(1.55 * sound.RATE))  # well after the cut
    assert sound.rms_db(plain[late]) < -33 and sound.rms_db(carried[late]) > -25


def test_a_voice_is_never_played_backwards():
    """A second of humming that ends in half a second of speech, and a take that goes on or not."""
    hum, voice, after = tone(0.5, 0.1), tone(0.5, 0.4, 900), tone(0.4, 0.1)
    late = slice(round(1.2 * sound.RATE), round(1.35 * sound.RATE))
    silence = sound.piece(tone(2, 0), 0, sound.RATE)

    def heard(take: np.ndarray, mirror: bool) -> float:
        one = sound.piece(take, 0, sound.RATE, carry=0.8, mirror=mirror)
        return sound.rms_db(sound.lay([one, silence])[late])
    short, long = np.concatenate([hum, voice]), np.concatenate([hum, voice, after])
    assert heard(short, True) > -20  # the voice, backwards
    assert heard(short, False) < -100
    assert -35 < heard(long, False) < -20  # the hum that the take really has


def test_the_limiter_holds_peaks_and_leaves_quiet_sound_alone():
    quiet, burst = tone(2, 0.1), tone(2, 0.1)
    burst[48000:48480] *= 9
    held = sound.limit(burst, -1)
    assert np.abs(held).max() <= 10 ** (-1 / 20) + 1e-3
    assert np.allclose(sound.limit(quiet, -1), quiet, atol=1e-4)
    assert np.allclose(held[:40000], burst[:40000], atol=1e-3)


def test_made_wind_never_repeats_and_is_the_same_each_time():
    wind = sound.wind(4 * sound.RATE, 3)
    assert np.array_equal(wind, sound.wind(4 * sound.RATE, 3))
    half = len(wind) // 2
    assert abs(np.corrcoef(wind[:half, 0], wind[half:2 * half, 0])[0, 1]) < 0.1


# ------------------------------------------------------------------------------------------------
# Camera moves and fast shots
# ------------------------------------------------------------------------------------------------
def texture(width: int, height: int, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    picture = np.zeros((height, width), np.float32)
    for cells in (12, 40, 130):
        picture += cv2.resize(rng.uniform(0, 80, (cells * height // width + 2, cells)
                                          ).astype(np.float32), (width, height))
    return np.clip(picture, 0, 255).astype(np.uint8)


def test_a_known_turn_is_read_back():
    wall = texture(2400, 800)
    hfov, focal = 50.0, 320 / np.tan(np.radians(25))
    frames = []
    for n in range(25):  # a turn of 10 degrees to the right, painted by looking through a pinhole
        yaw = np.radians(10 * n / 24)
        x, y = np.meshgrid(np.arange(640) - 319.5, np.arange(272) - 135.5)
        ray = np.arctan2(x, focal) + yaw
        up = y / np.hypot(x, focal)
        frames.append(cv2.remap(wall, (800 + ray * 1000).astype(np.float32),
                                (400 + up * 1000).astype(np.float32), cv2.INTER_LINEAR))
    total = motion.total(motion.camera(np.stack(frames), 24, hfov), hfov)
    assert abs(total.pan * hfov / 100 - 10) < 0.4
    assert abs(total.tilt) < 0.5 and abs(total.roll) < 0.3 and abs(total.scale) < 1


def test_a_point_beside_a_railing_belongs_to_the_railing():
    depth = np.full((2, 144, 336), 200.0)
    depth[:, 70:72] = 5.0  # a thin rail in front of a far hill
    ids = np.zeros((2, 144, 336), np.uint8)
    cam = {"pos": [0, 0, 5], "target": [0, 0, 0], "hfov": 50, "roll": 0}
    lines = [{"cam": cam}, {"cam": {**cam, "pos": [0.2, 0, 5], "target": [0.2, 0, 0]}}]
    beside = np.array([[0.5, 73.5 / 144], [0.5, 30 / 144]])  # two pixels under the rail, and the hill
    near, far = motion.carry(ids, depth, lines, 0, 1, beside).away
    assert (near, far) == (5.0, 200.0)


@pytest.mark.parametrize("mixed", [False, True])
def test_a_fast_shot_is_not_a_dissolve(tmp_path, mixed):
    """Both clips rush along at 1.5 widths a second. Only one of them dissolves into another."""
    walls = [cv2.cvtColor(texture(5200, 360, seed), cv2.COLOR_GRAY2RGB) for seed in (1, 2)]
    path = tmp_path / "rush.mp4"
    with media.Writer(path, 640, 272, FPS, crf=20) as out:
        for n in range(72):
            x = 40 * n
            views = [wall[40:312, x:x + 640] for wall in walls]
            share = np.clip((n - 30) / 12, 0, 1) if mixed else 0
            out.write(cv2.addWeighted(views[0], 1 - share, views[1], share, 0))
    assert cuts.goes_on(cuts.signal(path), 36 / FPS, 12 / FPS) is not mixed
