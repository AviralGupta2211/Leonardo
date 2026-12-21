"""Synthetic RGB only. One real round trip, with small controlled failure cases."""

import hashlib
import json
import shutil
import subprocess
from contextlib import nullcontext
from itertools import repeat
from threading import Event
from unittest.mock import Mock

import pytest

from experiments import cards_movie
from experiments import stream_sink as sink

SIZE = (640, 360)
FRAME = bytes(640 * 360 * 3)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def test_lossless_360p_round_trip(tmp_path):
    if not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe")):
        pytest.skip("FFmpeg tools unavailable")
    if b"libx264rgb" not in subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"]):
        pytest.skip("FFmpeg lacks libx264rgb")
    movie = tmp_path / "-private % take.mp4"
    expected = []

    def frames():
        for i in range(96):
            assert not movie.exists()
            background = bytes((i, 255 - i, 17 * i % 256))
            x = i * 6
            row = background * x + b"\xff\x00\x01" * 16 + background * (624 - x)
            rgb = background * (640 * i) + row * 32 + background * (640 * (328 - i))
            expected.append(sha(rgb))
            yield rgb

    result = sink.encode(frames(), movie, SIZE)
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert list(tmp_path.iterdir()) == [movie]
    encoded = movie.read_bytes()
    assert result["movie_sha256"] == sha(encoded)
    assert result["movie_bytes"] == len(encoded)
    assert b"private" not in encoded and b"x264 - core" not in encoded
    assert len(set(expected)) == 96
    assert expected == result["rgb_sha256"] == result["decoded_rgb_sha256"]
    probe = result["probe"]
    assert (probe["width"], probe["height"]) == SIZE
    assert probe["avg_frame_rate"] == "24/1"
    assert probe["pts"] == [i * probe["ticks_per_frame"] for i in range(96)]
    assert result["encode_s"] > 0 and result["verify_s"] > 0
    assert result["wall_s"] >= result["encode_s"] + result["verify_s"]


def test_hd_command_matches_archive_settings(tmp_path, monkeypatch):
    path = tmp_path / "movie.mp4"
    size = (1920, 1080)
    monkeypatch.setattr(cards_movie, "_run", lambda command, stdin: command)
    assert sink._command(path, size) == cards_movie._encode(None, path, size)


def test_reject_invalid_requests_before_iteration(tmp_path):
    def unused():
        pytest.fail("advanced the renderer")
        yield

    movie = tmp_path / "take.mp4"
    for bad in [(1280, 720), (640.0, 360), (360, 640), [640, 360], None]:
        with pytest.raises(ValueError, match="size"):
            sink.encode(unused(), movie, bad)
    for bad in [str(movie), movie.with_suffix(".mov")]:
        with pytest.raises(ValueError, match="mp4"):
            sink.encode(unused(), bad, SIZE)
    assert not list(tmp_path.iterdir())
    movie.symlink_to(tmp_path / "missing")
    with pytest.raises(FileExistsError):
        sink.encode(unused(), movie, SIZE)
    assert movie.is_symlink()
    existing = tmp_path / "existing.mp4"
    existing.write_bytes(b"original")
    with pytest.raises(FileExistsError):
        sink.encode(unused(), existing, SIZE)
    assert existing.read_bytes() == b"original"


@pytest.fixture
def encoder(monkeypatch):
    """Stand in for the encoder, with a partial artifact from the moment it starts."""
    child = Mock()
    child.stdin.write.side_effect = len
    child.wait.return_value = 0

    def launch(command, *, stderr, **kwargs):
        command[-1].write_bytes(b"staged")
        child.errors = stderr
        return nullcontext(child)

    monkeypatch.setattr(subprocess, "Popen", launch)
    monkeypatch.setattr(sink, "_COUNT", 3)
    return child


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param([], id="empty"),
        pytest.param([FRAME] * 2, id="missing"),
        pytest.param([FRAME] * 4, id="extra"),
        pytest.param([FRAME, FRAME[:-1]], id="short"),
        pytest.param([FRAME + b"x"], id="long"),
        pytest.param([bytearray(FRAME)], id="mutable"),
        pytest.param([memoryview(FRAME)], id="view"),
    ],
)
def test_invalid_input_is_never_published(tmp_path, encoder, bad):
    with pytest.raises(ValueError, match="exactly|RGB24"):
        sink.encode(iter(bad), tmp_path / "take.mp4", SIZE)
    encoder.kill.assert_called_once()
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("failure", ["source", "stalled"])
def test_abort_releases_blocked_writer_and_bounds_iteration(
    tmp_path, encoder, monkeypatch, failure
):
    writing, killed = Event(), Event()
    released = []

    def blocked_write(data):
        writing.set()
        released.append(killed.wait(3))
        raise BrokenPipeError

    def frames():
        yield FRAME
        assert writing.wait(3), "writer did not start during iteration"
        if failure == "source":
            raise RuntimeError("renderer failed")
        yield FRAME
        pytest.fail("pulled a third frame with two writes outstanding")

    encoder.stdin.write.side_effect = blocked_write
    encoder.kill.side_effect = killed.set
    monkeypatch.setattr(sink, "_TIMEOUT_S", 0.05)
    error = RuntimeError if failure == "source" else TimeoutError
    with pytest.raises(error):
        sink.encode(frames(), tmp_path / "take.mp4", SIZE)
    assert released and all(released)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("failure", ["pipe", "zero", "status", "diagnostic", "wait"])
def test_encoder_errors_leave_no_movie(tmp_path, encoder, failure):
    error = ValueError
    if failure == "pipe":
        encoder.stdin.write.side_effect = BrokenPipeError
        error = BrokenPipeError
    elif failure == "zero":
        encoder.stdin.write.side_effect = lambda data: 0
        error = BrokenPipeError
    elif failure == "status":
        encoder.wait.return_value = 1
    elif failure == "diagnostic":

        def noisy(timeout):
            encoder.errors.write(b"encode error")
            return 0

        encoder.wait.side_effect = noisy
    else:
        error = subprocess.TimeoutExpired
        encoder.wait.side_effect = error("ffmpeg", 60)

    with pytest.raises(error):
        sink.encode(repeat(FRAME, 3), tmp_path / "take.mp4", SIZE)
    if failure in ("pipe", "zero", "wait"):
        encoder.kill.assert_called_once()
    assert not list(tmp_path.iterdir())


def test_partial_writes_hash_the_complete_source():
    output = bytearray()

    def short_write(data):
        output.extend(data[:2])
        return min(2, len(data))

    rgb = b"abcdefg"
    pipe = Mock()
    pipe.write.side_effect = short_write
    assert sink._write_frame(pipe, rgb) == sha(rgb)
    assert output == rgb


@pytest.mark.parametrize(
    "failure, match",
    [
        ("probe", "Invalid PTS"),
        ("decode", "decoder failed"),
        ("order", "mismatch at frame 2"),
        ("short", "Short RGB24"),
        ("extra", "Extra decoded"),
        ("changed", "changed"),
        ("race", None),
    ],
)
def test_verification_and_publish_fail_closed(tmp_path, encoder, monkeypatch, failure, match):
    movie = tmp_path / "take.mp4"
    frames = [FRAME, b"\xff" + FRAME[1:], FRAME]

    def probe(path, size, *, threads):
        assert threads == 0
        assert size == SIZE and not movie.exists()
        if failure == "probe":
            raise ValueError("Invalid PTS")
        return {}, {}

    def decode(path, output):
        assert not movie.exists()
        if failure == "decode":
            raise ValueError("decoder failed")
        output.write(frames[0])
        output.write(frames[2] if failure == "order" else frames[1])
        output.write(frames[2][:-1] if failure == "short" else frames[2])
        if failure == "extra":
            output.write(b"x")
        if failure == "changed":
            path.write_bytes(b"replacement")
        if failure == "race":
            movie.write_bytes(b"other writer")

    monkeypatch.setattr(cards_movie, "_probe", probe)
    monkeypatch.setattr(cards_movie, "_decode", decode)
    with pytest.raises(FileExistsError if failure == "race" else ValueError, match=match):
        sink.encode(iter(frames), movie, SIZE)
    if failure == "race":
        assert list(tmp_path.iterdir()) == [movie]
        assert movie.read_bytes() == b"other writer"
    else:
        assert not list(tmp_path.iterdir())
