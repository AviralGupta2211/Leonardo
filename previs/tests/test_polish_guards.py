"""Finishing regression checks on small, frame-numbered RGB takes."""

import json
import math
import sys
from fractions import Fraction
from pathlib import Path

import pytest
from PIL import Image

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "finish"))
import media
import polish

SIZE = (64, 32)
FPS = 8


def video(path, values, fps=FPS, size=SIZE):
    with media.Writer(path, *size, fps, crf=1, extra=polish.CODEC) as writer:
        for value in values:
            writer.write(np.full((size[1], size[0], 3), value, np.uint8))
    return path


@pytest.fixture(scope="module")
def take(tmp_path_factory):
    path = tmp_path_factory.mktemp("source") / "steps.mp4"
    return video(path, [30 + i * 26 for i in range(8)])


def plan(tmp_path, **options):
    settings = {
        "format": "previs-polish/1",
        "size": SIZE,
        "fps": FPS,
        "look": {"grain": 0},
        "pieces": [{"take": "steps.mp4", "frames": 8}],
    }
    path = tmp_path / "plan.json"
    path.write_text(json.dumps({**settings, **options}), encoding="utf-8")
    return path


def assert_steps(values, indices):
    assert len(values) == len(indices)
    for value, index in zip(values, indices, strict=True):
        expected = 0 if index is None else 30 + 26 * index
        assert abs(int(value) - expected) <= 5


@pytest.mark.parametrize(
    "indices", [[6, 0, 3, 1, 5, 3, 7], [3, 1], [0], [5, 5, 1], [2, 0, 6, 3, 7]]
)
def test_sheet_keeps_order_repeats_and_partial_rows(tmp_path, take, indices):
    times = [n / FPS for n in indices]
    sheet = polish.stills(plan(tmp_path), take.parent, tmp_path, times, columns=3)
    rows = (len(indices) + 2) // 3
    with Image.open(sheet) as image:
        assert image.size == (1920, rows * 320)
        values = [
            image.getpixel((x * 640 + 320, y * 320 + 160))[0] for y in range(rows) for x in range(3)
        ]
    assert_steps(values, indices + [None] * (rows * 3 - len(indices)))


def test_sheet_crosses_cuts_with_fractional_source_steps(tmp_path, take, monkeypatch):
    path = plan(
        tmp_path,
        pieces=[
            {"take": take.name, "from": 1, "speed": 1.5, "frames": 5},
            {"take": take.name, "from": 2, "speed": 0.5, "frames": 4},
        ],
    )
    reads = []
    read = media.read_frames

    def counted(source):
        reads.append(source)
        return read(source)

    monkeypatch.setattr(media, "read_frames", counted)
    times = [i / FPS for i in (8, 0, 4, 6, 7, 0, 2, 5)]
    with Image.open(polish.stills(path, take.parent, tmp_path, times, columns=4)) as image:
        values = [
            image.getpixel((x * 480 + 240, y * 240 + 120))[0] for y in range(2) for x in range(4)
        ]
    assert_steps(values, [4, 1, 7, 2, 3, 1, 4, 2])
    assert reads == [take, take]


def test_still_times_are_half_open_at_the_cut_and_end(tmp_path, take):
    pieces = [{"take": take.name, "frames": 2}, {"take": take.name, "frames": 2, "from": 6}]
    times = [math.nextafter(0.25, 0), 0.25, math.nextafter(0.5, 0)]
    path = polish.stills(plan(tmp_path, pieces=pieces), take.parent, tmp_path, times, 3)
    with Image.open(path) as image:
        assert_steps([image.getpixel((x, 160))[0] for x in (320, 960, 1600)], [1, 6, 7])


def test_last_requested_source_frame_and_unexpected_decode_end(take, monkeypatch):
    too_long = polish.Piece(5, take.name, first=1, speed=2)
    with pytest.raises(media.ToolError, match="needs 10"):
        list(polish.pictures(too_long, [], take.parent, SIZE, FPS, {0}))
    monkeypatch.setattr(media, "read_frames", lambda *_: iter(()))
    with pytest.raises(media.ToolError, match="ended"):
        list(polish.pictures(polish.Piece(1, take.name), [], take.parent, SIZE, FPS))


@pytest.mark.parametrize("times", [[], [-0.001], [1], [0, 1.1], [float("nan")], [float("inf")]])
def test_invalid_times_leave_previous_sheet_alone(tmp_path, take, times):
    sheet = tmp_path / "stills.jpg"
    sheet.write_bytes(b"previous")
    with pytest.raises(media.ToolError):
        polish.stills(plan(tmp_path), take.parent, tmp_path, times)
    assert sheet.read_bytes() == b"previous"


@pytest.mark.parametrize("columns", [0, -2, 1921, 1.5, True])
def test_invalid_columns(tmp_path, take, columns):
    with pytest.raises(media.ToolError):
        polish.stills(plan(tmp_path), take.parent, tmp_path, [0], columns)


@pytest.mark.parametrize(
    "bad",
    [
        {"from": -1},
        {"from": 0.5},
        {"from": False},
        {"speed": 0},
        {"speed": -1},
        {"speed": True},
        {"speed": "2"},
        {"speed": float("nan")},
        {"speed": float("inf")},
        {"frames": 0},
        {"frames": -1},
        {"frames": 1.5},
        {"frames": True},
    ],
)
def test_reject_bad_source_selection_before_work(tmp_path, bad):
    piece = {"take": "steps.mp4", "frames": 2, **bad}
    with pytest.raises(media.ToolError):
        polish.read_plan(plan(tmp_path, pieces=[piece]))


@pytest.mark.parametrize("bad", [{"speed": 0}, {"speed": float("nan")}, {"from": -0.125}])
def test_bad_layer_cannot_wrap_to_the_end_of_the_sound(tmp_path, bad):
    with pytest.raises(media.ToolError, match="speed|nonnegative"):
        polish.layer({"file": "source.wav", **bad}, tmp_path, tmp_path, 48000)


@pytest.mark.parametrize("bad", [{"pieces": []}, {"fps": 0}, {"fps": -1}, {"fps": float("nan")}])
def test_reject_invalid_timeline(tmp_path, bad):
    with pytest.raises(media.ToolError):
        polish.read_plan(plan(tmp_path, **bad))


@pytest.mark.parametrize("only", [set(), {0}, {2}, {1, 2}, {True}])
def test_empty_or_invalid_selection_cannot_replace_a_film(tmp_path, monkeypatch, only):
    def unexpected(*args):
        pytest.fail("invalid selection started a render")

    monkeypatch.setattr(polish, "ProcessPoolExecutor", unexpected)
    film = tmp_path / "film.mp4"
    film.write_bytes(b"previous")
    with pytest.raises(media.ToolError):
        polish.polish(plan(tmp_path), tmp_path, tmp_path, only=only)
    assert film.read_bytes() == b"previous"


@pytest.mark.parametrize(
    "flag,value", [("--still", ""), ("--still", "0,b"), ("--only", ""), ("--only", "1,")]
)
def test_bad_cli_selection_is_a_tool_error(tmp_path, monkeypatch, capsys, flag, value):
    monkeypatch.setattr(polish, "ProcessPoolExecutor", lambda *a: pytest.fail("started a render"))
    args = [str(plan(tmp_path)), "--takes", str(tmp_path), "--out", str(tmp_path)]
    assert polish.main([*args, flag, value]) == media.EXIT_ERROR
    assert "polish:" in capsys.readouterr().err


def make(take, out, *, fps=FPS, frames=4):
    piece = polish.Piece(frames, take.name, first=1, speed=2, look=polish.Look(grain=0))
    return polish.make_piece(piece, [], take.parent, out, SIZE, fps, 12)


def test_valid_cache_hit_preserves_video_and_fractional_rate(tmp_path, monkeypatch):
    take = tmp_path / "ntsc.mp4"
    raw = b"".join(bytes([30 + 26 * i]) * (64 * 32 * 3) for i in range(8))
    media.run(
        [
            *media.FFMPEG,
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            "64x32",
            "-r",
            "30000/1001",
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-video_track_timescale",
            "30000",
            str(take),
        ],
        data=raw,
    )
    fps = 30000 / 1001
    path = make(take, tmp_path, fps=fps, frames=3)
    initial = path.stat()
    assert_steps([f[16, 32, 0] for f in media.read_frames(path)], [1, 3, 5])
    check_clock(path, 3, Fraction(30000, 1001))
    monkeypatch.setattr(polish, "pictures", lambda *a: pytest.fail("re-rendered a valid piece"))
    assert make(take, tmp_path, fps=fps, frames=3) == path
    assert (path.stat().st_ino, path.stat().st_mtime_ns) == (initial.st_ino, initial.st_mtime_ns)


@pytest.mark.parametrize("damage", ["truncated", "same_shape", "short", "size", "rate", "packet"])
def test_corrupt_cache_is_rebuilt_from_the_original_take(tmp_path, take, damage):
    original = media.file_hash(take)
    path = make(take, tmp_path)
    if damage == "truncated":
        path.write_bytes(path.read_bytes()[:64])
    elif damage == "packet":
        data = bytearray(path.read_bytes())
        start = data.index(b"mdat") + 4
        data[start:start + 4] = b"\xff" * 4
        path.write_bytes(data)
        assert media.probe(path).frames == 4
    else:
        video(
            path,
            [20] * (3 if damage == "short" else 4),
            fps=12 if damage == "rate" else FPS,
            size=(32, 32) if damage == "size" else SIZE,
        )
    if damage in ("short", "size", "rate", "packet"):
        # A matching checksum alone cannot establish the expected conform.
        path.with_suffix(".sha256").write_text(f"{media.file_hash(path)}  {path.name}\n")
    damaged = media.file_hash(path)
    assert make(take, tmp_path) == path
    assert media.file_hash(path) != damaged
    clip = media.probe(path)
    assert (clip.width, clip.height, clip.frames, clip.fps) == (*SIZE, 4, FPS)
    assert_steps([f[16, 32, 0] for f in media.read_frames(path)], [1, 3, 5, 7])
    assert media.file_hash(take) == original


def test_replaced_take_and_swapped_receipt_do_not_poison_previous_key(tmp_path, take):
    source = tmp_path / take.name
    source.write_bytes(take.read_bytes())
    first = make(source, tmp_path)
    first_hash = media.file_hash(first)
    video(source, [120] * 8)
    second = make(source, tmp_path)
    assert first != second and media.file_hash(first) == first_hash
    assert media.file_hash(second) != first_hash
    for suffix in (".mp4", ".sha256"):
        first.with_suffix(suffix).write_bytes(second.with_suffix(suffix).read_bytes())
    source.write_bytes(take.read_bytes())
    assert make(source, tmp_path) == first
    assert_steps([f[16, 32, 0] for f in media.read_frames(first)], [1, 3, 5, 7])


def test_interrupted_encoder_never_publishes_a_partial_piece(tmp_path, take, monkeypatch):
    writer, paths = media.Writer, []

    def recording(path, *args, **kwargs):
        paths.append(path)
        return writer(path, *args, **kwargs)

    def interrupted(*_):
        yield 0, np.zeros((32, 64, 3), dtype=np.uint8)
        raise media.ToolError("interrupted")

    monkeypatch.setattr(media, "Writer", recording)
    monkeypatch.setattr(polish, "pictures", interrupted)
    for _ in range(2):
        with pytest.raises(media.ToolError, match="interrupted"):
            make(take, tmp_path)
    assert len(set(paths)) == 2
    assert not list((tmp_path / "pieces").iterdir())


def test_cached_piece_cannot_overwrite_another_input(tmp_path, take):
    # The first piece would repair a damaged cache entry which the second names as a take.
    source = tmp_path / take.name
    source.write_bytes(take.read_bytes())
    cache = make(source, tmp_path, fps=float(FPS))
    video(cache, [70] * 4)
    original = media.file_hash(cache)
    first = {"take": source.name, "frames": 4, "from": 1, "speed": 2}
    second = {"take": str(cache.relative_to(tmp_path)), "frames": 2}
    path = plan(tmp_path, pieces=[first, second], crf=12)
    with pytest.raises(media.ToolError, match="output"):
        polish.polish(path, tmp_path, tmp_path, jobs=1)
    assert media.file_hash(cache) == original
    assert not (tmp_path / "film.mp4").exists()


def check_clock(path, frames, fps):
    report = json.loads(
        media.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v",
                "-of",
                "json",
                "-show_entries",
                "stream=has_b_frames,time_base,avg_frame_rate:packet=pts,dts,duration",
                str(path),
            ]
        ).stdout
    )
    (stream,) = report["streams"]
    assert stream["has_b_frames"] == 0
    assert Fraction(stream["avg_frame_rate"]) == fps
    tick = Fraction(stream["time_base"])
    assert len(report["packets"]) == frames
    for i, packet in enumerate(report["packets"]):
        assert packet["pts"] == packet["dts"]
        assert packet["pts"] * tick * fps == i
        assert packet["duration"] * tick * fps == 1


@pytest.mark.parametrize("speed", [1, 1.5, 2])
def test_speed_does_not_authorize_a_rate_change(tmp_path, take, speed):
    path = plan(tmp_path, fps=4, pieces=[{"take": take.name, "frames": 3, "speed": speed}])
    out = tmp_path / "out"
    with pytest.raises(media.ToolError, match="fps"):
        polish.stills(path, take.parent, out, [0])
    with pytest.raises(media.ToolError, match="fps"):
        polish.polish(path, take.parent, out, jobs=1)
    assert not out.exists()


def test_refuse_multiple_video_streams(tmp_path, take):
    dual = tmp_path / "dual.mp4"
    media.run(
        [*media.FFMPEG, "-i", str(take), "-map", "0:v", "-map", "0:v", "-c", "copy", str(dual)]
    )
    path = plan(tmp_path, pieces=[{"take": dual.name, "frames": 3}])
    with pytest.raises(media.ToolError, match="one video stream"):
        polish.stills(path, tmp_path, tmp_path, [0])


def test_matching_average_rate_cannot_hide_an_irregular_frame(tmp_path):
    take = tmp_path / "uneven.mp4"
    # At 16 ticks per second the packets start at 0, 2, 4, 7, 8, 10, 12, 14.
    media.run(
        [
            *media.FFMPEG,
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=64x32:rate=8",
            "-frames:v",
            "8",
            "-vf",
            "settb=1/16,setpts='2*N+eq(N,3)'",
            "-fps_mode",
            "passthrough",
            "-enc_time_base",
            "1:16",
            "-c:v",
            "libx264",
            "-bf",
            "0",
            "-video_track_timescale",
            "16",
            str(take),
        ]
    )
    assert media.probe(take).fps == FPS
    path = plan(tmp_path, pieces=[{"take": take.name, "frames": 8}])
    with pytest.raises(media.ToolError, match="conform"):
        polish.stills(path, tmp_path, tmp_path, [0])


@pytest.mark.parametrize("case", ["movie", "plan", "symlink", "hardlink", "sound", "outputs"])
def test_preflight_protects_plan_takes_and_audio_before_writes(tmp_path, take, case):
    film, report = tmp_path / "film.mp4", tmp_path / "report.json"
    source = tmp_path / take.name
    source.write_bytes(take.read_bytes())
    if case == "movie":
        source = source.rename(film)
    elif case == "symlink":
        film.symlink_to(source)
    elif case == "hardlink":
        report.hardlink_to(source)
    elif case in ("outputs", "sound"):
        film.write_bytes(b"previous")
        if case == "outputs":
            report.hardlink_to(film)
    layers = [{"file": "film.mp4"}] if case == "sound" else []
    path = plan(tmp_path, pieces=[{"take": source.name, "frames": 3}], sound=layers)
    if case == "plan":
        path = path.rename(report)
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    with pytest.raises(media.ToolError, match="output"):
        polish.polish(path, tmp_path, tmp_path, jobs=1)
    assert set(tmp_path.iterdir()) == set(before)
    assert all(p.read_bytes() == data for p, data in before.items())


def test_sheet_cannot_replace_plan_or_unselected_source(tmp_path, take):
    target = tmp_path / "stills.jpg"
    path = plan(tmp_path).rename(target)
    with pytest.raises(media.ToolError, match="output"):
        polish.stills(path, take.parent, tmp_path, [0])
    target.write_bytes(b"original")
    path = plan(tmp_path, sound=[{"file": target.name}])
    with pytest.raises(media.ToolError, match="output"):
        polish.stills(path, take.parent, tmp_path, [0])
    assert target.read_bytes() == b"original"


def test_same_folder_cli_refuses_to_replace_its_inputs(tmp_path, take):
    (tmp_path / "film.mp4").write_bytes(take.read_bytes())
    (tmp_path / "silent.txt").write_text("keep")
    media.run(
        [*media.FFMPEG, "-f", "lavfi", "-i", "sine=f=440:r=48000:d=1", str(tmp_path / "sound.wav")]
    )
    path = plan(tmp_path, pieces=[{"take": "film.mp4", "frames": 8}], sound=[{"file": "sound.wav"}])
    before = {f: media.file_hash(f) for f in tmp_path.iterdir()}
    argv = [str(path), "--takes", str(tmp_path), "--out", str(tmp_path), "--jobs", "1"]
    assert polish.main(argv) == media.EXIT_ERROR
    assert set(tmp_path.iterdir()) == set(before)
    assert all(media.file_hash(f) == pin for f, pin in before.items())


def test_selected_preview_can_omit_unavailable_takes_and_sound(tmp_path, take):
    path = plan(
        tmp_path,
        pieces=[
            {"take": "missing.mp4", "frames": 1},
            {"take": take.name, "frames": 2, "from": 4},
        ],
        sound=[{"file": "missing.wav"}],
    )
    result = polish.polish(path, take.parent, tmp_path, jobs=1, only={2})
    assert result == {"seconds": 0.25, "pieces": 1, "size": SIZE}
    film = tmp_path / "film.mp4"
    assert not media.probe(film).has_audio
    assert_steps([f[16, 32, 0] for f in media.read_frames(film)], [4, 5])


def test_join_and_audio_have_private_scratch_files(tmp_path, take):
    source = tmp_path / take.name
    source.write_bytes(take.read_bytes())
    wav = tmp_path / "sound.wav"
    media.run([*media.FFMPEG, "-f", "lavfi", "-i", "sine=f=440:r=48000:d=1", str(wav)])
    listing, silent = tmp_path / "silent.txt", tmp_path / "silent.mp4"
    listing.write_bytes(b"unrelated")
    silent.write_bytes(b"another cut")
    path = plan(
        tmp_path,
        pieces=[
            {"take": source.name, "frames": 4, "from": 1, "speed": 2},
            {"take": source.name, "frames": 4, "speed": 0.5},
        ],
        sound=[{"file": wav.name}],
    )
    before = {p: media.file_hash(p) for p in (wav, source, listing, silent, path)}
    report = polish.polish(path, tmp_path, tmp_path, jobs=1)
    assert report["seconds"] == 1 and report["pieces"] == 2
    assert all(media.file_hash(p) == pin for p, pin in before.items())
    film = tmp_path / "film.mp4"
    assert media.probe(film).has_audio
    check_clock(film, 8, 8)
    raw = media.run(
        [
            *media.FFMPEG,
            "-i",
            str(film),
            "-map",
            "0:v:0",
            "-fps_mode",
            "passthrough",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ]
    ).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 32, 64, 3)
    assert_steps(frames[:, 16, 32, 0], [1, 3, 5, 7, 0, 0, 1, 2])


@pytest.mark.parametrize("delay", [0, 0.25])
def test_own_only_zero_db_writes_a_real_soundtrack(tmp_path, take, delay):
    movie = tmp_path / "with-sound.mov"
    media.run(
        [
            *media.FFMPEG,
            "-i",
            str(take),
            "-itsoffset",
            str(delay),
            "-f",
            "lavfi",
            "-i",
            f"sine=f=440:r=48000:d={1 - delay}",
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-c:v",
            "copy",
            "-c:a",
            "pcm_s16le",
            str(movie),
        ]
    )
    path = plan(tmp_path, pieces=[{"take": movie.name, "frames": 8, "own": 0}], sound=[])
    out = tmp_path / "out"
    report = polish.polish(path, tmp_path, out, jobs=1)
    assert [note["sound"] for note in report["layers"]] == [movie.name]
    audio = np.abs(polish.sound.read(out / "film.mp4"))
    assert np.max(audio[-7200:]) > 0.01
    if delay:
        assert np.max(audio[:9600]) < 0.001
        assert np.max(audio[12500:15000]) > 0.01
    assert_steps([f[16, 32, 0] for f in media.read_frames(out / "film.mp4")], range(8))
    preview = polish.polish(path, tmp_path, out, jobs=1, only={1})
    assert "sound" not in preview and not media.probe(out / "film.mp4").has_audio


@pytest.mark.parametrize("speed", [0.5, 1, 2, 3.5])
def test_own_sound_uses_trimmed_source_clock_with_lead_and_carry(tmp_path, monkeypatch, speed):
    rate = polish.sound.RATE
    raw = np.zeros((rate * 2, 2), np.float32)
    # Source starts half a second in. Mark its in-point and one output frame later.
    raw[rate // 2] = 1
    raw[rate // 2 + round(speed * rate / FPS)] = 0.5
    monkeypatch.setattr(polish, "_take_audio", lambda path: raw)
    settings = {"lead": 0.125, "carry": 0.125, "fade": [0, 0]}
    piece = polish.Piece(4, "a.mov", first=4, start=2, speed=speed, own=settings)
    (layer,) = polish.own_sounds([piece], FPS)
    assert layer["at"] == 0.125 and layer["until"] == 0.875
    audio = polish.layer(layer, tmp_path, tmp_path, rate)
    assert audio[rate // 4, 0] == pytest.approx(1)
    assert audio[3 * rate // 8, 0] == pytest.approx(0.5)
    assert np.argmax(audio[:, 0]) == rate // 4
    assert settings == {"lead": 0.125, "carry": 0.125, "fade": [0, 0]}


def test_explicit_own_layer_and_gain_changes_keep_the_picture_key(tmp_path, take, monkeypatch):
    path = make(take, tmp_path)
    own = {"gain": -6, "speed": 1, "from": 0.25, "at": 0.1, "until": 0.4}
    piece = polish.Piece(4, take.name, first=1, speed=2, own=own, look=polish.Look(grain=0))
    (layer,) = polish.own_sounds([piece], FPS)
    assert all(layer[k] == v for k, v in own.items())
    monkeypatch.setattr(polish, "pictures", lambda *a: pytest.fail("audio invalidated picture"))
    assert polish.make_piece(piece, [], take.parent, tmp_path, SIZE, FPS, 12) == path


@pytest.mark.parametrize("alias", ["file", "take", "font"])
def test_own_sources_and_title_fonts_are_protected_before_any_write(tmp_path, take, alias):
    movie = tmp_path / take.name
    movie.write_bytes(take.read_bytes())
    output = tmp_path / "film.mp4"
    output.write_bytes(b"protected source")
    source = tmp_path / "input"
    source.hardlink_to(output)
    if alias == "font":
        piece = {"title": "Test", "font": source.name, "frames": 2}
    else:
        piece = {"take": movie.name, "own": {alias: source.name}, "frames": 2}
    path = plan(tmp_path, pieces=[piece])
    with pytest.raises(media.ToolError, match="unsafe output"):
        polish.polish(path, tmp_path, tmp_path, jobs=1)
    assert output.read_bytes() == source.read_bytes() == b"protected source"
    assert not (tmp_path / "pieces").exists()


def test_title_cache_tracks_replaced_font_bytes(tmp_path, monkeypatch):
    font = tmp_path / "title.ttf"
    font.write_bytes(b"first")
    path = plan(
        tmp_path,
        pieces=[
            {
                "title": "Title",
                "note": "Note",
                "font": font.name,
                "weight": 350,
                "frames": 3,
            }
        ],
    )
    piece = polish.read_plan(path)[1][0]
    assert Path(piece.font) == font and piece.weight == 350
    calls = []

    def written(piece, text, size, *args):
        calls.append(text)
        active = Path(piece.font).read_bytes() == b"second"
        return np.full(size[::-1], float(active), np.float32)

    monkeypatch.setattr(polish, "_written", written)
    first = polish.make_piece(piece, [], tmp_path, tmp_path, SIZE, FPS, 12)
    font.write_bytes(b"second")
    second = polish.make_piece(piece, [], tmp_path, tmp_path, SIZE, FPS, 12)
    assert first != second and media.file_hash(first) != media.file_hash(second)
    assert calls == ["Title", "Note"] * 2


@pytest.mark.parametrize("key", ["take", "file"])
def test_standalone_piece_protects_own_input(tmp_path, take, key):
    source = tmp_path / take.name
    source.write_bytes(take.read_bytes())
    target = make(source, tmp_path)
    target.write_bytes(b"protected audio")
    own = {key: str(target.relative_to(tmp_path))}
    piece = polish.Piece(4, source.name, first=1, speed=2, own=own, look=polish.Look(grain=0))
    with pytest.raises(media.ToolError, match="unsafe output"):
        polish.make_piece(piece, [], tmp_path, tmp_path, SIZE, FPS, 12)
    assert target.read_bytes() == b"protected audio"


@pytest.mark.parametrize("damage", ["before", "short", "substitute"])
def test_late_cache_damage_preserves_previous_outputs(tmp_path, take, monkeypatch, damage):
    path = plan(tmp_path)
    film, report = tmp_path / "film.mp4", tmp_path / "report.json"
    film.write_bytes(take.read_bytes())
    report.write_bytes(b"prior report")
    original_hash, join = media.file_hash, polish.splice.join
    checks = 0

    def after_worker(source):
        nonlocal checks
        if source == take:
            checks += 1
            if checks == 2 and damage == "before":
                next((tmp_path / "pieces").glob("*.mp4")).write_bytes(b"truncated")
        return original_hash(source)

    def during_join(files, silent):
        assert damage != "before"
        video(files[0], [80] * (4 if damage == "short" else 8))
        join(files, silent)

    monkeypatch.setattr(media, "file_hash", after_worker)
    monkeypatch.setattr(polish.splice, "join", during_join)
    with pytest.raises(media.ToolError, match="cached piece|must be 8|finished pictures"):
        polish.polish(path, take.parent, tmp_path, jobs=1)
    assert film.read_bytes() == take.read_bytes()
    assert report.read_bytes() == b"prior report"


def test_requested_take_requires_audio_but_allows_a_wave_file(tmp_path, take):
    with pytest.raises(media.ToolError, match="no audio stream"):
        polish._take_audio(take)
    wav = tmp_path / "tone.wav"
    media.run([*media.FFMPEG, "-f", "lavfi", "-i", "sine=r=48000:d=0.125", str(wav)])
    assert np.max(np.abs(polish._take_audio(wav))) > 0.01


@pytest.mark.parametrize("change", [
    "setts=pts='PTS+500*eq(N,3)':dts='DTS+500*eq(N,3)'",
    "setts=pts='PTS+1000*eq(N,3)-1000*eq(N,4)':dts='DTS-1000'",
])
def test_retimed_piece_or_mux_never_passes_by_picture_hash(tmp_path, take, monkeypatch, change):
    path = plan(tmp_path)
    polished = tmp_path / "film.mp4"
    polish.polish(path, take.parent, tmp_path, jobs=1)
    before = polished.read_bytes()
    piece = next((tmp_path / "pieces").glob("*.mp4"))

    def retime(source):
        changed = tmp_path / "retimed.mp4"
        media.run([
            *media.FFMPEG, "-i", str(source), "-map", "0:v", "-c:v", "copy",
            "-bsf:v", change,
            "-video_track_timescale", "8000", str(changed),
        ])
        changed.replace(source)
        assert media.probe(source).fps == FPS

    retime(piece)
    piece.with_suffix(".sha256").write_bytes(polish._stamp(piece))
    with pytest.raises(media.ToolError, match="uneven frame times"):
        polish._check_video(piece, 8, SIZE, FPS)
    polish.polish(path, take.parent, tmp_path, jobs=1)
    assert polish._source_frames(piece, FPS, exact=True) == 8

    join = polish.splice.join

    def bad_clock(files, silent):
        join(files, silent)
        retime(silent)

    monkeypatch.setattr(polish.splice, "join", bad_clock)
    with pytest.raises(media.ToolError, match="uneven frame times"):
        polish.polish(path, take.parent, tmp_path, jobs=1)
    assert polished.read_bytes() == before
