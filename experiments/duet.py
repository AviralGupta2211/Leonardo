"""Duet (#104) — concurrent verification for local Forge stream movies.

Use encode like stream_sink.encode or call duet.render with stream_relay.render's
arguments. Both take an optional tuning=Threads(...). No module patching, even
during a callback. Drop the wrapper to roll back. Benchmark independently with
python -m experiments.duet_bench (see its module docstring).

Two separate software decodes are intentional. ffprobe must actually decode
every presentation timestamp, including durations. The RGB path must produce
exactly 96 packed frames and reach clean EOF. Do not substitute packet PTS,
skip non-reference frames, switch colorspace or compare perceptual hashes.
The movie digest overlaps both processes, with a final identity check after
all readers finish. Memory for raw frames is bounded at two frames plus pipes.

POSIX, local regular files and directly launched FFmpeg tools. A single deadline
covers waits for hash workers, pipe stalls and exit after EOF. OS calls such
as stat, process launch and termination can take additional time. No timer is
applied to the renderer. Use the same software build and machine for both arms.
"""

import hashlib
import json
import os
import select
import stat
import subprocess
import tempfile
from concurrent.futures import Future
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from queue import SimpleQueue
from threading import Event, Thread
from time import perf_counter
from types import FunctionType, SimpleNamespace

from . import cards_movie, stream_sink
from .take_metrics import _COUNT


@dataclass(frozen=True)
class Threads:
    """FFmpeg thread budgets. Zero selects automatic sizing.

    Probe and decoder use independent H.264 frame threading. Filters control
    planar GBR to packed RGB conversion. A single rawvideo output thread avoids
    another automatic frame queue for a pure pack/write. Tune on real shots.
    """

    probe: int = 0
    decode: int = 0
    filters: int = 0
    raw: int = 1

    def __post_init__(self):
        if any(type(n) is not int or not 0 <= n <= 64 for n in vars(self).values()):
            raise ValueError("Expected thread counts in 0..64")


DEFAULT = Threads()


def _probe_command(path, tuning):
    # Keep in sync with cards_movie._probe. Tests compare actual argv.
    fields = (
        "format=format_name:format_tags:stream_tags:"
        "stream=codec_type,codec_name,width,height,pix_fmt,color_range,color_space,"
        "avg_frame_rate,r_frame_rate,nb_frames,nb_read_frames,start_pts,duration_ts,time_base:"
        "frame=pts,duration,pkt_duration"
    )
    return [
        "ffprobe",
        "-v",
        "error",
        "-threads",
        str(tuning.probe),
        "-count_frames",
        "-show_frames",
        "-show_entries",
        fields,
        "-of",
        "json",
        path,
    ]


def _decode_command(path, tuning):
    return [
        *cards_movie._FFMPEG,
        "-threads:v",
        str(tuning.decode),
        "-filter_threads",
        str(tuning.filters),
        "-i",
        path,
        "-map",
        "0:v:0",
        "-fps_mode",
        "passthrough",
        "-pix_fmt",
        "rgb24",
        "-threads:v",
        str(tuning.raw),
        "-f",
        "rawvideo",
        "pipe:1",
    ]


@contextmanager
def _tool(command, output):
    # Diagnostics cannot block a pipe. No Popen context manager with its
    # unbounded wait on exit. Reap even when launching the second tool fails.
    with tempfile.TemporaryFile() as errors:
        child = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=output, stderr=errors, bufsize=0
        )
        try:
            yield child, errors
        finally:
            if child.stdout is not None:
                child.stdout.close()
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)


def _remaining(deadline):
    left = deadline - perf_counter()
    if left <= 0:
        raise TimeoutError("Movie verification timed out")
    return left


def _finish(name, child, errors, deadline):
    status = child.wait(timeout=_remaining(deadline))
    if status or errors.tell():
        errors.seek(0)
        detail = errors.read(1024).decode(errors="replace").strip()
        raise ValueError(f"{name} verification failed (exit {status}): {detail}")


def _digest(frame):
    return hashlib.sha256(frame).hexdigest()


@contextmanager
def _hashers(deadline):
    """Only the caller publishes. Late hashes cannot authorize a failed movie.

    Two private daemon workers avoid the interpreter's unbounded executor
    exit join. A device read already inside the OS cannot be preempted by
    Python. Abandon that read on timeout and stop before taking any more work.
    """
    queue = SimpleQueue()
    stop = Event()

    def worker():
        while (item := queue.get()) is not None:
            future, fn, args = item
            if stop.is_set():
                future.cancel()
                continue
            try:
                _remaining(deadline)
                value = fn(*args)
                _remaining(deadline)
            except (ValueError, OSError, RuntimeError) as exc:
                future.set_exception(exc)
            else:
                future.set_result(value)

    def submit(fn, *args):
        _remaining(deadline)
        future = Future()
        queue.put((future, fn, args))
        return future

    workers = []
    try:
        for _ in range(2):
            t = Thread(target=worker, daemon=True)
            t.start()
            workers.append(t)
        yield submit
    finally:
        stop.set()
        for _ in workers:
            queue.put(None)
        for t in workers:
            t.join(timeout=max(0, min(0.1, deadline - perf_counter())))


def _read_hashes(pipe, stride, expected, submit, check, deadline):
    """Drain short reads directly into alternating buffers. Never queue a take."""
    os.set_blocking(pipe.fileno(), False)
    ready = select.poll()
    ready.register(pipe, select.POLLIN)

    def read(view):
        while (n := pipe.readinto(view)) is None:
            check()
            ready.poll(50)  # ms, also notices a failed peer or inherited writer
        return n

    buffers = [memoryview(bytearray(stride)) for _ in range(2)]
    decoded = []

    def collect(job):
        actual = job.result(timeout=_remaining(deadline))
        if actual != expected[len(decoded)]:
            raise ValueError(f"RGB24 mismatch at frame {len(decoded) + 1}")
        decoded.append(actual)

    pending = None
    for index in range(_COUNT):
        check()
        frame = buffers[index % 2]
        offset = 0
        while offset < stride:
            n = read(frame[offset:])
            if not n:
                raise ValueError(f"Short RGB24 decode at frame {index + 1}")
            offset += n
        # Retire the previous buffer before it can be reused.
        if pending is not None:
            collect(pending)
        pending = submit(_digest, frame)
    collect(pending)
    if read(bytearray(1)):
        raise ValueError("Extra decoded RGB24 bytes")
    return decoded


def verify(path: Path, size, expected, *, tuning=DEFAULT, timeout=60.0):
    """Return exactly stream_sink._verify's four receipt fields or raise."""
    if not 0 < timeout < float("inf"):
        raise ValueError("Expected a finite positive timeout")
    deadline = perf_counter() + timeout
    path = path.absolute()
    identity = cards_movie._identity(path)
    if not stat.S_ISREG(path.lstat().st_mode) or not identity[2]:
        raise ValueError("Expected a nonempty regular MP4")
    expected = tuple(expected)
    if len(expected) != _COUNT:
        raise ValueError(f"Expected exactly {_COUNT} source hashes")

    # Unwind both subprocess contexts before stopping the hash workers.
    with (
        _hashers(deadline) as submit,
        tempfile.TemporaryFile() as report,
        _tool(_probe_command(path, tuning), report) as (probe, probe_err),
        _tool(_decode_command(path, tuning), subprocess.PIPE) as (decoder, decode_err),
    ):
        movie = submit(cards_movie._sha, path, identity)
        metadata = None

        def check(*, final=False):
            nonlocal metadata
            _remaining(deadline)
            if movie.done():
                movie.result()
            if metadata is None and (final or probe.poll() is not None):
                _finish("ffprobe", probe, probe_err, deadline)
                report.seek(0)
                metadata = cards_movie._validate_probe(json.load(report), size)

        decoded = _read_hashes(
            decoder.stdout, size[0] * size[1] * 3, expected, submit, check, deadline
        )
        _finish("ffmpeg", decoder, decode_err, deadline)
        check(final=True)
        digest = movie.result(timeout=_remaining(deadline))

    _remaining(deadline)
    if cards_movie._identity(path) != identity:
        raise ValueError("Movie changed during verification")
    return {
        "probe": metadata,
        "decoded_rgb_sha256": decoded,
        "movie_bytes": identity[2],
        "movie_sha256": digest,
    }


def _bind(function, **bindings):
    """Reuse the original function body with private, call-local dependencies.

    The experiment cannot edit the two upstream call sites. Fail loudly if
    their dependency names change. Replace with normal keyword injection if
    promoted upstream.
    """
    if not bindings.keys() <= set(function.__code__.co_names):
        raise RuntimeError("Upstream dependency changed")
    bound = FunctionType(
        function.__code__,
        {**function.__globals__, **bindings},
        function.__name__,
        function.__defaults__,
        function.__closure__,
    )
    bound.__kwdefaults__ = function.__kwdefaults__
    return bound


def encode(frames, movie, size, *, validate=None, tuning=DEFAULT):
    """Keep stream_sink's validation, encoder, staging, timing and atomic link."""

    def checked(path, size, hashes):
        return verify(path, size, hashes, tuning=tuning)

    return _bind(stream_sink.encode, _verify=checked)(frames, movie, size, validate=validate)


def render(*args, tuning=DEFAULT, **kwargs):
    """Render a real Relay shot with Duet inside the original delivery clock.

    Example: render(root, "original", finish, shader, fresh_dest,
                    samples=2, mode=1, iterations=4)
    """
    from . import stream_relay

    def sink(*args, **kwargs):
        return encode(*args, **kwargs, tuning=tuning)

    return _bind(stream_relay.render, stream_sink=SimpleNamespace(encode=sink))(*args, **kwargs)
