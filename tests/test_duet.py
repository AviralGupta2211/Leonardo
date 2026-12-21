"""Tiny real pipes and synthetic ffprobe reports. Never launch codecs or a renderer."""

import hashlib
import json
import os
import subprocess
from threading import Event
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from experiments import cards_movie, duet, stream_relay, stream_sink

RGB = [bytes((i, i, 255 - i)) for i in range(96)]
HASHES = [hashlib.sha256(frame).hexdigest() for frame in RGB]


def report():
    return {
        "format": {"format_name": "mov,mp4"},
        "streams": [
            {
                "codec_type": "video",
                "codec_name": "h264",
                "width": 1,
                "height": 1,
                "pix_fmt": "gbrp",
                "color_range": "pc",
                "color_space": "gbr",
                "avg_frame_rate": "24/1",
                "r_frame_rate": "24/1",
                "nb_frames": "96",
                "nb_read_frames": "96",
                "start_pts": 0,
                "time_base": "1/48",
                "duration_ts": 192,
            }
        ],
        "frames": [{"pts": 2 * n, "duration": 2} for n in range(96)],
    }


def test_commands_match_archive_except_thread_budgets(tmp_path, monkeypatch):
    movie = tmp_path / "- odd % movie.mp4"
    commands = []

    def run(command, stdout):
        commands.append(command)
        if command[0] == "ffprobe":
            stdout.write(json.dumps(report()).encode())

    monkeypatch.setattr(cards_movie, "_run", run)
    cards_movie._probe(movie, (1, 1), threads=4)
    cards_movie._decode(movie, None)
    budget = duet.Threads(4, 6, 2, 1)
    assert duet._probe_command(movie, budget) == commands[0]
    argv = duet._decode_command(movie, budget)
    for key, value in (("-threads:v", "6"), ("-filter_threads", "2"), ("-threads:v", "1")):
        index = argv.index(key)
        assert argv[index + 1] == value
        assert (index < argv.index("-i")) == (value != "1")
        del argv[index : index + 2]
    assert argv == commands[1]
    with pytest.raises(ValueError):
        duet.Threads(decode=-1)


@pytest.fixture
def tools(tmp_path, monkeypatch):
    movie = tmp_path / "movie.mp4"
    movie.write_bytes(b"fixture")
    state = SimpleNamespace(
        movie=movie,
        report=report(),
        rgb=b"".join(RGB),
        noisy=None,
        failed=None,
        stalled=False,
        late=False,
        children={},
        held=None,
    )

    def launch(command, *, stdin, stdout, stderr, bufsize):
        name = command[0]
        assert stdin == subprocess.DEVNULL and bufsize == 0
        if name == state.noisy:
            stderr.write(b"bad decode")
        child = Mock(stdout=None)
        state.children[name] = child
        if name == "ffprobe":
            stdout.write(json.dumps(state.report).encode())
        else:
            assert stdout == subprocess.PIPE
            # Both children must have started before any blocking wait.
            state.children["ffprobe"].wait.assert_not_called()
            if state.failed == "launch":
                del state.children[name]
                raise OSError("missing decoder")
            read, write = os.pipe()
            child.stdout = os.fdopen(read, "rb", buffering=0)
            if state.stalled:
                state.held = os.fdopen(write, "wb", buffering=0)
            else:
                with os.fdopen(write, "wb", buffering=0) as out:
                    out.write(state.rgb)
        child.poll.return_value = None if state.late or state.stalled else int(state.failed == name)

        def wait(timeout):
            assert timeout > 0
            child.poll.return_value = int(state.failed == name)
            return child.poll.return_value

        child.wait.side_effect = wait
        if state.failed == "timeout" and name == "ffmpeg":
            child.wait.side_effect = [subprocess.TimeoutExpired(name, 1), -9]
        return child

    monkeypatch.setattr(subprocess, "Popen", launch)
    try:
        yield state
    finally:
        if state.held:
            state.held.close()


def test_exact_receipt_and_bounded_buffers(tools, monkeypatch):
    seen = set()
    original = duet._digest

    def record(frame):
        seen.add(id(frame.obj))
        return original(frame)

    monkeypatch.setattr(duet, "_digest", record)
    tools.late = True
    actual = duet.verify(tools.movie, (1, 1), HASHES)
    assert len(seen) == 2
    assert actual == {
        "movie_sha256": hashlib.sha256(b"fixture").hexdigest(),
        "movie_bytes": 7,
        "probe": cards_movie._validate_probe(report(), (1, 1)),
        "decoded_rgb_sha256": HASHES,
    }
    assert tools.children["ffmpeg"].stdout.closed
    for child in tools.children.values():
        child.kill.assert_not_called()


@pytest.mark.parametrize("movie", [True, False])
def test_stalled_hash_cannot_extend_verification(tools, monkeypatch, movie):
    release, entered, done = Event(), Event(), Event()

    def stalled(*args):
        entered.set()
        release.wait(timeout=4)
        done.set()
        return "unused"

    monkeypatch.setattr(cards_movie if movie else duet, "_sha" if movie else "_digest", stalled)
    start = perf_counter()
    try:
        with pytest.raises(TimeoutError):
            duet.verify(tools.movie, (1, 1), HASHES, timeout=0.25)
        assert entered.is_set() and not done.is_set()
        assert perf_counter() - start < 2
        assert tools.children["ffmpeg"].stdout.closed
    finally:
        release.set()
    assert done.wait(timeout=2)


def test_short_nonblocking_reads_are_reassembled(tools, monkeypatch):
    original = duet._read_hashes

    def fragments(pipe, *args):
        # Alternate partial transfers with EAGAIN on a readable pipe.
        raw = pipe.readinto
        blocked = False

        def readinto(buf):
            nonlocal blocked
            blocked = not blocked
            return None if blocked else raw(memoryview(buf)[:2])

        return original(SimpleNamespace(fileno=pipe.fileno, readinto=readinto), *args)

    monkeypatch.setattr(duet, "_read_hashes", fragments)
    assert duet.verify(tools.movie, (1, 1), HASHES)["decoded_rgb_sha256"] == HASHES


def test_probe_failure_interrupts_stalled_decode(tools):
    tools.stalled = True
    tools.report["frames"][-1]["duration"] = 0
    # Only the decoder stalls. Make the probe exit on its second poll.
    launch = subprocess.Popen

    def start(*args, **kwargs):
        child = launch(*args, **kwargs)
        if child is tools.children["ffprobe"]:
            child.poll.side_effect = [None, 0, 0]
        return child

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(subprocess, "Popen", start)
        with pytest.raises(ValueError, match="Invalid PTS"):
            duet.verify(tools.movie, (1, 1), HASHES, timeout=1)
    tools.children["ffmpeg"].kill.assert_called_once()
    tools.children["ffmpeg"].wait.assert_called_once_with(timeout=5)


@pytest.mark.parametrize(
    "problem,match",
    [
        ("pts", "Invalid PTS"),
        ("tags", "Unexpected MP4"),
        ("short", "Short RGB24"),
        ("long", "Extra decoded"),
        ("reorder", "mismatch at frame 2"),
        ("stderr-ffprobe", "bad decode"),
        ("stderr-ffmpeg", "bad decode"),
        ("ffmpeg", "exit 1"),
        ("ffprobe", "exit 1"),
        ("changed", "changed"),
    ],
)
def test_fail_closed(tools, problem, match, monkeypatch):
    if problem == "pts":
        tools.report["frames"][91]["pts"] -= 1
    elif problem == "tags":
        tools.report["format"]["tags"] = {"author": "sensitive"}
    elif problem == "short":
        tools.rgb = tools.rgb[:-1]
    elif problem == "long":
        tools.rgb += b"x"
    elif problem == "reorder":
        tools.rgb = b"".join([RGB[0], RGB[2], RGB[1], *RGB[3:]])
    elif problem.startswith("stderr-"):
        tools.noisy = problem.split("-")[1]
    elif problem == "changed":
        original = cards_movie._sha

        def changed(path, before):
            digest = original(path, before)
            path.write_bytes(b"replacement")
            return digest

        monkeypatch.setattr(cards_movie, "_sha", changed)
    else:
        tools.failed = problem
    with pytest.raises(ValueError, match=match):
        duet.verify(tools.movie, (1, 1), HASHES)
    assert tools.children["ffmpeg"].stdout.closed


@pytest.mark.parametrize(
    "problem,error",
    [
        ("launch", OSError),
        ("timeout", subprocess.TimeoutExpired),
        ("stall", TimeoutError),
        ("mismatch", ValueError),
    ],
)
def test_abort_kills_and_reaps_live_peers(tools, problem, error):
    tools.failed = problem
    tools.late = True
    tools.stalled = problem == "stall"
    hashes = HASHES[::-1] if problem == "mismatch" else HASHES
    with pytest.raises(error):
        duet.verify(tools.movie, (1, 1), hashes, timeout=0.02 if tools.stalled else 2)
    for child in tools.children.values():
        child.kill.assert_called_once()
        child.wait.assert_called_with(timeout=5)


def test_reject_nonregular_and_wrong_hash_count_before_launch(tools):
    link = tools.movie.with_suffix(".link")
    link.symlink_to(tools.movie)
    with pytest.raises(ValueError, match="regular"):
        duet.verify(link, (1, 1), HASHES)
    with pytest.raises(ValueError, match="exactly"):
        duet.verify(tools.movie, (1, 1), HASHES[:-1])
    assert not tools.children


@pytest.mark.parametrize("problem", ["ok", "race", "verify", "stale", "exists"])
def test_relay_integration_and_isolation(tmp_path, monkeypatch, problem):
    dest = tmp_path / "new"
    movie = dest / "movie.mp4"
    scene = {"frames": [{"camera": [0, 0, 0, 36 / 118]}], "project": "p", "triangles": "t"}
    run = stream_relay.relay_run
    original = stream_sink._verify
    tuning = duet.Threads(decode=3)
    monkeypatch.setattr(run, "inputs", lambda *args: (scene, {}))
    monkeypatch.setattr(run, "pack", lambda *args: None)
    monkeypatch.setattr(run, "append_lut", lambda *args: None)

    def produce(command, inp, log, size, worker):
        worker["rows"] = []
        yield b"test"

    def stream(frames, staged, size):
        staged.write_bytes(next(frames))
        return HASHES

    def verify(staged, size, expected, **kwargs):
        assert not movie.exists() and expected == HASHES
        assert stream_relay.stream_sink is stream_sink and stream_sink._verify is original
        assert kwargs["tuning"] is tuning
        if problem == "verify":
            raise ValueError("bad probe")
        if problem == "race":
            movie.write_bytes(b"theirs")
        if problem == "stale":
            monkeypatch.setattr(run, "inputs", lambda *args: (scene, {"changed": True}))
        return {"decoded_rgb_sha256": expected}

    monkeypatch.setattr(stream_relay, "produce", produce)
    monkeypatch.setattr(stream_sink, "_stream", stream)
    monkeypatch.setattr(duet, "verify", verify)

    def render():
        return duet.render(
            tmp_path,
            "original",
            tmp_path,
            tmp_path / "shader",
            dest,
            samples=2,
            mode=1,
            iterations=4,
            tuning=tuning,
        )

    if problem == "ok":
        result = render()
        assert result["sink"]["decoded_rgb_sha256"] == HASHES
        assert movie.read_bytes() == b"test"
        assert (dest / "result.json").exists()
    elif problem == "exists":
        dest.mkdir()
        movie.symlink_to(tmp_path / "missing")
        with pytest.raises(FileExistsError):
            duet.encode(iter(()), movie, (640, 360))
        assert movie.is_symlink()
    else:
        with pytest.raises(FileExistsError if problem == "race" else ValueError):
            render()
        assert not (dest / "result.json").exists()
        if problem == "race":
            assert movie.read_bytes() == b"theirs"
        else:
            assert not movie.exists()
    assert stream_sink._verify is original
    assert not list(dest.glob(".stream_sink-*"))
