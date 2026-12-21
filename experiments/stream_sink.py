"""Stream one Forge take to a fresh lossless MP4 and verify it before publication."""

import hashlib
import os
import stat
import subprocess
import tempfile
from collections import deque
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter

from . import cards_movie
from .take_metrics import _COUNT

_IN_FLIGHT = 2  # Includes the frame being written.
_TIMEOUT_S = 60  # Per pending write or final encoder exit. Never time the renderer out.


def _command(path, size):
    # Match cards_movie._encode, retaining our own child handle for cancellation.
    return [
        *cards_movie._FFMPEG,
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgb24",
        "-video_size",
        f"{size[0]}x{size[1]}",
        "-framerate",
        str(cards_movie._FPS),
        "-i",
        "pipe:0",
        "-map_metadata",
        "-1",
        "-map_metadata:s:v",
        "-1",
        "-map_chapters",
        "-1",
        "-c:v",
        "libx264rgb",
        "-crf",
        "0",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "+rgb24",
        "-fps_mode",
        "passthrough",
        "-fflags",
        "+bitexact",
        "-metadata:s:v",
        "encoder=",
        "-empty_hdlr_name",
        "1",
        "-bsf:v",
        "filter_units=remove_types=6",
        path,
    ]


def _write_frame(pipe, pixels):
    # stdin is unbuffered so an abort never has a pending flush. Handle short writes.
    remaining = memoryview(pixels)
    while remaining:
        written = pipe.write(remaining)
        if not written:
            raise BrokenPipeError("ffmpeg stopped accepting RGB24")
        remaining = remaining[written:]
    return hashlib.sha256(pixels).hexdigest()


def _feed(frames, stride, writer, pipe):
    pending = deque()
    hashes = []
    for number, pixels in enumerate(frames, 1):
        if number > _COUNT:
            raise ValueError(f"Expected exactly {_COUNT} frames, got extra input")
        if type(pixels) is not bytes or len(pixels) != stride:
            raise ValueError(f"Expected {stride} packed RGB24 bytes at frame {number}")
        pending.append(writer.submit(_write_frame, pipe, pixels))
        # Apply backpressure before requesting another frame, including the EOF check.
        if len(pending) == _IN_FLIGHT:
            hashes.append(pending.popleft().result(timeout=_TIMEOUT_S))
    if len(hashes) + len(pending) != _COUNT:
        raise ValueError(f"Expected exactly {_COUNT} frames, got {len(hashes) + len(pending)}")
    hashes.extend(job.result(timeout=_TIMEOUT_S) for job in pending)
    return hashes


def _stream(frames, path, size):
    # A file drains diagnostics even if the child fails before reading any input.
    with (
        tempfile.TemporaryFile() as errors,
        subprocess.Popen(
            _command(path, size),
            stdin=subprocess.PIPE,
            bufsize=0,
            stdout=subprocess.DEVNULL,
            stderr=errors,
        ) as child,
        ThreadPoolExecutor(max_workers=1) as writer,
    ):
        try:
            hashes = _feed(frames, size[0] * size[1] * 3, writer, child.stdin)
            child.stdin.close()
            status = child.wait(timeout=_TIMEOUT_S)
        except BaseException:
            # Unblock a full pipe *before* joining the writer on any producer failure.
            child.kill()
            raise
        if status or errors.tell():
            errors.seek(0)
            detail = errors.read(1024).decode(errors="replace").strip()
            raise ValueError(f"ffmpeg encode failed (exit {status}): {detail}")
    return hashes


def _read_hashes(reader, stride):
    # Closing on error also releases a decoder blocked on a full pipe.
    with reader:
        pixels = bytearray(stride)
        hashes = []
        for number in range(1, _COUNT + 1):
            if reader.readinto(pixels) != stride:
                raise ValueError(f"Short RGB24 decode at frame {number}")
            hashes.append(hashlib.sha256(pixels).hexdigest())
        if reader.read(1):
            raise ValueError("Extra decoded RGB24 bytes")
        return hashes


def _verify(path, size, expected):
    identity = cards_movie._identity(path)
    if not stat.S_ISREG(path.lstat().st_mode) or not identity[2]:
        raise ValueError("Expected a nonempty regular MP4")
    probe, _ = cards_movie._probe(path, size, threads=0)
    # Keep the archive decoder and its strict diagnostics. Drain concurrently
    # into one reusable frame buffer instead of staging an entire raw take.
    with ThreadPoolExecutor(max_workers=1) as pool:
        read_fd, write_fd = os.pipe()
        with os.fdopen(read_fd, "rb") as reader:
            with os.fdopen(write_fd, "wb") as writer:
                job = pool.submit(_read_hashes, reader, size[0] * size[1] * 3)
                cards_movie._decode(path, writer)
            decoded = job.result()
    for number, (source, actual) in enumerate(zip(expected, decoded, strict=True), 1):
        if source != actual:
            raise ValueError(f"RGB24 mismatch at frame {number}")
    return {
        "probe": probe,
        "decoded_rgb_sha256": decoded,
        "movie_bytes": identity[2],
        "movie_sha256": cards_movie._sha(path, identity),
    }


def encode(frames: Iterable[bytes], movie: Path, size: tuple[int, int], *, validate=None) -> dict:
    """Consume 96 ordered RGB24 frames at 24 fps. The parent directory must exist.

    encode_s spans source iteration, overlapped hashing/writes and encoder exit.
    verify_s covers the probe, full RGB decode and movie hash. Both are in wall_s.
    The optional validate() hook must raise on stale inputs before publication.
    """
    start = perf_counter()
    if (
        type(size) is not tuple
        or size not in ((640, 360), (1920, 1080))
        or any(type(n) is not int for n in size)
    ):
        raise ValueError("Expected size (640, 360) or (1920, 1080)")
    if not isinstance(movie, Path) or movie.suffix != ".mp4":
        raise ValueError("Expected a fresh .mp4 Path")
    movie = movie.absolute()
    if os.path.lexists(movie):
        raise FileExistsError(movie)

    with tempfile.TemporaryDirectory(dir=movie.parent, prefix=".stream_sink-") as work:
        staged = Path(work) / "movie.mp4"
        begin = perf_counter()
        rgb = _stream(frames, staged, size)
        encoded = perf_counter()
        verified = _verify(staged, size, rgb)
        checked = perf_counter()
        if validate is not None:
            validate()
        # Same filesystem. Atomic create, even if a competing writer won the race.
        os.link(staged, movie)

    return {
        **verified,
        "rgb_sha256": rgb,
        "encode_s": encoded - begin,
        "verify_s": checked - encoded,
        "wall_s": perf_counter() - start,
    }
