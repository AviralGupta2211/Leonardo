"""The finishing pass: on clips made here, with known answers."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "finish"))
import media
import polish
import sound

W, H, FPS = 420, 180, 24
PLAIN = {"bloom": 0, "halation": 0, "vignette": 0, "soft": 0, "fringe": 0, "grain": 0}


def take(path: Path, colour: tuple, frames: int, tone: float) -> Path:
    """A plain picture with a bright bar that moves two pixels a frame, and one steady tone."""
    data = np.full((frames, H, W, 3), colour, np.uint8)
    for n in range(frames):
        data[n, 60:120, 40 + 2 * n:48 + 2 * n] = 255
    command = [*media.FFMPEG, "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r",
               str(FPS), "-i", "-", "-f", "lavfi", "-i", f"sine=f={tone}:r=48000:d={frames / FPS}",
               "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264",
               "-crf", "8", "-colorspace", "bt709", "-c:a", "pcm_s16le", "-shortest", str(path)]
    subprocess.run(command, input=data.tobytes(), check=True)
    return path


def bar(frame: np.ndarray) -> float:
    """Where the bright bar stands, in frames of its take."""
    row = frame[90].astype(float).min(-1)
    row = np.where(row > row.max() * 0.7, row, 0)
    return ((row * np.arange(len(row))).sum() / row.sum() - 43.5) / 2


@pytest.fixture(scope="module")
def takes(tmp_path_factory):
    folder = tmp_path_factory.mktemp("takes")
    take(folder / "a.mov", (150, 60, 40), 40, 300)
    take(folder / "b.mov", (40, 60, 120), 40, 900)
    return folder


@pytest.fixture
def make(takes, tmp_path):
    """Write a plan, make the film, and give back the report and the finished file."""
    def run(pieces: list, **more) -> tuple[dict, Path]:
        plan = {"format": "previs-polish/1", "size": [W, H], "fps": FPS, "look": PLAIN,
                "pieces": pieces, **more}
        (tmp_path / "polish.json").write_text(json.dumps(plan))
        return polish.polish(tmp_path / "polish.json", takes, tmp_path / "out", jobs=2), \
            tmp_path / "out" / "film.mp4"
    return run


def still(**more) -> dict:
    return {"take": "a.mov", "frames": 12, "view": [[1, 0.5, 0.5]], **more}


def test_the_film_holds_the_frames_that_were_chosen(make):
    report, film = make([still(**{"from": 5}), still(take="b.mov", speed=2),
                         still(**{"from": 28})])
    frames = list(media.read_frames(film))
    assert len(frames) == 36 and report["seconds"] == 1.5
    want = [*range(5, 17), *range(0, 24, 2), *range(28, 40)]
    assert np.abs(np.array([bar(f) for f in frames]) - want).max() < 0.2
    assert np.abs(frames[3][20, 300].astype(int) - (150, 60, 40)).max() <= 4
    assert media.probe(film).colour["color_space"] == "bt709"


def test_light_comes_back_as_it_was():
    steps = np.linspace(0, 1, 18, dtype=np.float32)
    colours = np.stack(np.meshgrid(steps, steps, steps), -1).reshape(-1, 1, 3)
    back = polish.to_code(polish.close_down(polish.open_up(polish.to_light(colours))))
    assert np.abs(back - colours).max() < 1.5 / 255
    # brighter light must stay brighter, and nothing may leave the file's range
    grey = polish.open_up(polish.to_light(np.full((40, 1, 3), 0.5, np.float32)))
    more = polish.close_down(grey * np.linspace(0.2, 40, 40, dtype=np.float32)[:, None, None])
    steps = np.diff(more[:, 0, 1])
    assert (steps >= 0).all() and (steps[:4] > 0).all() and 0.999 < more.max() < 1.001


def test_bright_light_spills_and_a_plain_picture_stays_plain():
    look = polish.Look(halation=0.2, bloom=0.02)
    dark = np.full((800, 1800, 3), 0.01, np.float32)
    assert np.abs(polish.glow(dark, look)[0] - dark).max() < 1e-4
    lamp = dark.copy()
    lamp[380:420, 880:920] = 5
    lit = polish.glow(lamp, look)[0]
    edge = lit[400, 923] - 0.01
    assert edge[0] > 3 * edge[2] > 0, "the edge of a lamp burns red"
    assert lit[400, 1000].mean() > 0.0104, "its light reaches past the edge"
    assert lit[400, 1700].mean() < 0.0102, "and dies away"


def test_a_jolt_shakes_the_camera_and_dies_away():
    piece = polish.Piece(frames=48, take="a.mov")
    jolts = [{"at": 1.0, "size": 10}]
    off = np.abs([polish.shaken(piece, jolts, n / FPS)[:2].max() for n in range(48)])
    assert off[:24].max() == 0 and off[24:28].max() > 0.003 and off[44:].max() < 0.0005


def test_a_shaken_camera_never_looks_past_the_edge_of_the_take():
    piece = polish.Piece(frames=48, take="a.mov", hand=6, view=[[1.01, 0.1, 0.9]])
    white = np.full((H, W, 3), 200, np.uint8)
    for n in range(0, 48, 6):
        m = polish.camera(piece, [], n, FPS, (W, H), (W, H))
        corners = m @ np.array([[0, W, 0, W], [0, 0, H, H], [1, 1, 1, 1]])
        assert corners[0].min() > -3 and corners[0].max() < W + 3
        seen = polish.look_through(white, piece, [], n, FPS, (W, H))
        assert np.ptp(seen) < 0.01


def test_grain_is_even_and_new_on_every_frame():
    grain = polish.Grain((W, H))
    grey = np.full((H, W, 3), 0.4, np.float32)
    one, again, other = (grain.lay(grey, 0.02, n) for n in (3, 3, 4))
    assert np.array_equal(one, again) and not np.allclose(one, other)
    assert abs(one.mean() - 0.4) < 0.001 and 0.005 < one.std() < 0.03


def test_a_piece_is_drawn_again_only_when_its_picture_changed(make, tmp_path):
    first, second = still(), still(take="b.mov", own=-12)
    make([first, second])
    before = {p.name: p.stat().st_mtime_ns for p in (tmp_path / "out" / "pieces").glob("*.mp4")}
    make([first, {**second, "own": -3}])
    after = {p.name: p.stat().st_mtime_ns for p in (tmp_path / "out" / "pieces").glob("*.mp4")}
    assert before == after and len(after) == 2, "its sound is not its picture"
    make([first, {**second, "ev": 0.5}])
    names = {p.name for p in (tmp_path / "out" / "pieces").glob("*.mp4")}
    assert names > set(before) and len(names) == 3


def loud(track: np.ndarray, tone: float, start: float, end: float) -> float:
    """How much of one tone there is in a stretch of sound, in dB."""
    part = track[round(start * sound.RATE):round(end * sound.RATE), 0]
    wave = np.exp(-2j * np.pi * tone * np.arange(len(part)) / sound.RATE)
    return 20 * np.log10(np.abs((part * wave).mean()) * 2 + 1e-6)


def test_own_sound_keeps_time_and_may_cross_a_cut(takes, tmp_path):
    plan = {"format": "previs-polish/1", "fps": FPS, "pieces": [
        still(own={"gain": 0, "carry": 0.25}), still(take="b.mov", own={"gain": 0, "lead": 0.0}),
        still(**{"from": 24}, take="b.mov", own={"gain": 0, "lead": 0.25})]}
    (tmp_path / "p.json").write_text(json.dumps(plan))
    plan, pieces = polish.read_plan(tmp_path / "p.json")
    track, notes = polish.mix(plan, pieces, tmp_path, takes)
    assert len(track) == round(1.5 * sound.RATE) and len(notes) == 3
    assert loud(track, 300, 0.1, 0.4) > -25 and loud(track, 900, 0.1, 0.4) < -60
    assert loud(track, 300, 0.52, 0.6) > -32, "it runs on under the next shot"
    assert loud(track, 300, 0.8, 0.95) < -55 and loud(track, 900, 0.6, 0.9) > -25


def test_a_layer_can_be_shaped(takes, tmp_path):
    base = {"take": "a.mov", "until": 1.0}
    def lay(**more):
        return polish.layer({**base, **more}, tmp_path, takes, sound.RATE * 2)
    plain = lay()
    curve = lay(gain=[[0, 0], [1, -20]])
    assert abs(loud(curve, 300, 0.45, 0.55) - loud(plain, 300, 0.45, 0.55) + 10) < 1
    assert loud(lay(low=100), 300, 0.3, 0.7) < loud(plain, 300, 0.3, 0.7) - 15
    assert loud(lay(high=1000), 300, 0.3, 0.7) < loud(plain, 300, 0.3, 0.7) - 15
    assert loud(lay(speed=0.5), 150, 0.3, 0.7) > -25, "slower is also deeper"
    left = lay(pan=-1)
    assert np.abs(left[:, 1]).max() < 1e-3 < np.abs(left[:, 0]).max()
    assert np.abs(plain[round(1.1 * sound.RATE):]).max() == 0
    assert sound.rms_db(lay(echo=0.5)[round(1.1 * sound.RATE):]) > -60


def test_a_title_is_written_and_labelled(make):
    _, film = make([{"title": "SIGNAL", "note": "AI-generated video", "frames": 48}])
    last = list(media.read_frames(film))[-1]
    assert last[int(0.44 * H):int(0.55 * H)].max() > 120
    assert last[int(0.63 * H):int(0.68 * H)].max() > 40
    assert last[:int(0.3 * H)].max() < 12


@pytest.mark.parametrize(("piece", "words"), [
    (still(colour=1), "no such setting: colour"), ({"frames": 5}, "either a take or a title"),
    (still(**{"from": 35}), "has 40 frames")])
def test_mistakes_are_said_plainly(make, piece, words):
    with pytest.raises(media.ToolError, match=words):
        make([piece])
    with pytest.raises(media.ToolError, match="no such setting: volume"):
        make([still()], sound=[{"take": "a.mov", "volume": 3}])


def test_stills_and_the_command(takes, tmp_path, capsys):
    plan = {"format": "previs-polish/1", "size": [W, H], "fps": FPS, "pieces": [still(), still()]}
    (tmp_path / "p.json").write_text(json.dumps(plan))
    base = [str(tmp_path / "p.json"), "--takes", str(takes), "--out", str(tmp_path / "o")]
    assert polish.main([*base, "--still", "0.1,0.6", "--columns", "2"]) == 0
    sheet = cv2.imread(str(tmp_path / "o" / "stills.jpg"))
    assert sheet.shape == (411, 1920, 3)
    assert polish.main([*base[:2], str(tmp_path), *base[3:]]) == media.EXIT_ERROR
    assert "no such file" in capsys.readouterr().err
