"""Synthetic, ordered RGB24 frames and isolated failures for issue #120."""

import hashlib
import logging
import os
import shutil
import subprocess
from threading import Event, current_thread
from unittest.mock import MagicMock, Mock

import pytest

from experiments import shard

SIZE = (640, 360)
STRIDE = 640 * 360 * 3


@pytest.mark.parametrize("parts", [2, 4])
def test_real_shards(tmp_path, parts):
    if not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe")):
        pytest.skip("FFmpeg tools unavailable")
    if b"libx264rgb" not in subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"]):
        pytest.skip("FFmpeg lacks libx264rgb")
    folder = tmp_path / "inputs ' %"
    folder.mkdir()
    paths, expected = [], []
    for i in range(96):
        path = folder / f"-{95 - i} 'private\nfile fake.mp4"
        pixels = bytes((i, 255 - i, i * 17 % 256)) * (STRIDE // 3)
        path.write_bytes(pixels)
        paths.append(path)
        expected.append(hashlib.sha256(pixels).hexdigest())

    movie = tmp_path / "-private % movie.mp4"
    result = shard.encode(paths, movie, SIZE, parts=parts)
    assert set(result) == {
        "rgb_sha256",
        "decoded_rgb_sha256",
        "probe",
        "movie_bytes",
        "movie_sha256",
        "encode_s",
        "verify_s",
        "wall_s",
    }
    assert result["rgb_sha256"] == result["decoded_rgb_sha256"] == expected
    probe = result["probe"]
    assert probe["pts"] == [i * probe["ticks_per_frame"] for i in range(96)]
    assert (probe["color_space"], probe["color_range"], probe["pix_fmt"]) == ("gbr", "pc", "gbrp")
    assert probe["avg_frame_rate"] == "24/1"
    data = movie.read_bytes()
    assert result["movie_sha256"] == hashlib.sha256(data).hexdigest()
    assert result["movie_bytes"] == len(data)
    assert b"private" not in data and b"x264 - core" not in data
    assert result["wall_s"] >= result["encode_s"] + result["verify_s"]
    assert min(result["encode_s"], result["verify_s"]) > 0
    assert set(tmp_path.iterdir()) == {folder, movie}
    assert [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths] == expected
    logging.getLogger(__name__).info(
        "parts=%d encode_s=%.4f verify_s=%.4f wall_s=%.4f movie_sha256=%s",
        parts,
        result["encode_s"],
        result["verify_s"],
        result["wall_s"],
        result["movie_sha256"],
    )


@pytest.fixture
def paths(tmp_path):
    folder = tmp_path / "inputs"
    folder.mkdir()
    files = [folder / str(i) for i in range(96)]
    for path in files:
        with path.open("xb") as frame:
            frame.truncate(STRIDE)
    return files


def test_request_contract(tmp_path):
    movie = tmp_path / "take.mp4"
    paths = [tmp_path / "missing"] * 96
    for bad in (paths[:-1], paths + paths[:1], iter(paths), tuple(paths), [None] * 96):
        with pytest.raises(ValueError, match="96"):
            shard.encode(bad, movie, SIZE)
    for bad in (True, 2.0, 1, 3, 8):
        with pytest.raises(ValueError, match="parts"):
            shard.encode(paths, movie, SIZE, parts=bad)
    for bad in ([640, 360], (640.0, 360), (1280, 720)):
        with pytest.raises(ValueError, match="size"):
            shard.encode(paths, movie, bad)
    for bad in (str(movie), movie.with_suffix(".mov")):
        with pytest.raises(ValueError, match="mp4"):
            shard.encode(paths, bad, SIZE)
    assert not list(tmp_path.iterdir())
    movie.symlink_to(tmp_path / "missing")
    with pytest.raises(FileExistsError):
        shard.encode(paths, movie, SIZE)
    assert movie.is_symlink()


def test_same_size_replacement_after_snapshot(paths):
    frame = shard._snapshot(paths[0], STRIDE)
    paths[1].replace(paths[0])
    with pytest.raises(ValueError, match="changed"):
        shard._read(*frame)


@pytest.mark.parametrize("bad", ["short", "long", "link", "fifo", "missing"])
def test_preflight(paths, tmp_path, monkeypatch, bad):
    monkeypatch.setattr(shard, "_parallel", lambda *args: pytest.fail("started encoder"))
    last = paths[-1]
    last.unlink()
    if bad in ("short", "long"):
        with last.open("xb") as frame:
            frame.truncate(STRIDE + (1 if bad == "long" else -1))
    elif bad == "link":
        last.symlink_to(paths[0])
    elif bad == "fifo":
        os.mkfifo(last)
    with pytest.raises(FileNotFoundError if bad == "missing" else ValueError):
        shard.encode(paths, tmp_path / "take.mp4", SIZE)
    assert list(tmp_path.iterdir()) == [last.parent]


@pytest.mark.parametrize("failure", ["launch", "writer", "timeout"])
def test_aborts_blocked_peer(paths, tmp_path, monkeypatch, failure):
    writing, killed = Event(), Event()
    released = []

    def blocked(data):
        writing.set()
        released.append(killed.wait(3))
        raise BrokenPipeError

    children = []

    def launch(command, **kwargs):
        child = Mock()
        child.stdin = MagicMock()
        pipe = child.stdin.__enter__.return_value
        if not children:
            pipe.write.side_effect = blocked
            child.kill.side_effect = killed.set
        else:
            assert writing.wait(2)
            if failure == "launch":
                raise OSError("second ffmpeg")
            pipe.write.side_effect = BrokenPipeError if failure == "writer" else len
            child.wait.return_value = 0
        command[-1].write_bytes(b"partial")
        children.append(child)
        return child

    monkeypatch.setattr(subprocess, "Popen", launch)
    if failure == "timeout":
        monkeypatch.setattr(shard.stream_sink, "_TIMEOUT_S", 0.1)
    with pytest.raises(
        {"launch": OSError, "writer": BrokenPipeError, "timeout": TimeoutError}[failure]
    ):
        shard.encode(paths, tmp_path / "take.mp4", SIZE)
    assert released == [True]
    for child in children:
        child.kill.assert_called_once()
    assert list(tmp_path.iterdir()) == [paths[0].parent]


@pytest.mark.parametrize("stall", ["read", "write"])
def test_kill_cannot_release_operation(paths, tmp_path, monkeypatch, stall):
    started, release = Event(), Event()
    stuck, children = [], []

    def block():
        stuck.append(current_thread())
        started.set()
        release.wait(4)  # A kill deliberately has no effect.

    def blocked_write(data):
        block()
        return len(data)

    def read(path, identity):
        if path == paths[0]:
            if stall == "read":
                block()
        else:
            assert started.wait(2)
            raise ValueError("peer failed")
        return b"test"

    def launch(command, **kwargs):
        child = Mock()
        child.stdin = MagicMock()
        if stall == "write":
            child.stdin.__enter__.return_value.write.side_effect = blocked_write
        command[-1].write_bytes(b"partial")
        children.append(child)
        return child

    monkeypatch.setattr(shard, "_read", read)
    monkeypatch.setattr(subprocess, "Popen", launch)
    try:
        with pytest.raises(ValueError, match="peer failed"):
            shard.encode(paths, tmp_path / "take.mp4", SIZE)
        assert stuck[0].daemon and stuck[0].is_alive()
        assert list(tmp_path.iterdir()) == [paths[0].parent]
        for child in children:
            child.kill.assert_called_once()
            assert 0 <= child.wait.call_args.kwargs["timeout"] <= 2
            child.stdin.close.assert_called_once()
    finally:
        release.set()
        for worker in stuck:
            worker.join(timeout=1)
            assert not worker.is_alive()
    if stall == "read":
        children[0].stdin.__enter__.return_value.write.assert_not_called()


@pytest.mark.parametrize("failure", ["join", "diagnostic", "verify", "changed", "race"])
def test_no_publish_on_failure(paths, tmp_path, monkeypatch, failure):
    movie = tmp_path / "take.mp4"
    hashes = ["0" * 64] * 96

    def parallel(frames, outputs, size):
        assert len(outputs) == 2
        for path in outputs:
            path.write_bytes(b"part")
        return hashes

    def join(command, *, stderr, **kwargs):
        assert "shell" not in kwargs
        manifest = command[command.index("-i") + 1]
        assert manifest.read_text() == "file part0.mp4\nfile part1.mp4\n"
        command[-1].write_bytes(b"staged")
        if failure == "diagnostic":
            stderr.write(b"mux error")
        return subprocess.CompletedProcess(command, int(failure == "join"))

    def verify(path, size, expected):
        assert failure not in ("join", "diagnostic")
        assert not movie.exists() and path.read_bytes() == b"staged"
        assert size == SIZE and expected == hashes
        if failure == "verify":
            raise ValueError("Invalid PTS")
        if failure == "changed":
            paths[0].write_bytes(b"new input")
        if failure == "race":
            movie.write_bytes(b"winner")
        return {}

    monkeypatch.setattr(shard, "_parallel", parallel)
    monkeypatch.setattr(subprocess, "run", join)
    monkeypatch.setattr(shard.duet, "verify", verify)
    with pytest.raises(FileExistsError if failure == "race" else ValueError):
        shard.encode(paths, movie, SIZE)
    remaining = {paths[0].parent}
    if failure == "race":
        assert movie.read_bytes() == b"winner"
        remaining.add(movie)
    assert set(tmp_path.iterdir()) == remaining
