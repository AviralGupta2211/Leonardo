"""Issue #120: parallel lossless encoding of a staged 96-frame RGB24 take.

Each encoder starts a new GOP. Compare the probe and both ordered RGB lists
with duet.encode. Compressed bytes may differ. encode_s includes input checks,
parallel reading, hashing and encoding, and the stream-copy join.
"""

import os
import stat
import subprocess
import tempfile
from concurrent.futures import FIRST_EXCEPTION, Future, wait
from contextlib import ExitStack, suppress
from pathlib import Path
from threading import Event, Thread
from time import perf_counter

from . import cards_movie, duet, stream_sink
from .take_metrics import _COUNT


def _identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _snapshot(path, stride):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size != stride:
        raise ValueError(f"Expected a regular file containing {stride} packed RGB24 bytes")
    return path, _identity(info)


def _read(path, identity):
    # Fail closed on replacement between lstat and open, including FIFOs.
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as src:
        info = os.fstat(src.fileno())
        if not stat.S_ISREG(info.st_mode) or _identity(info) != identity:
            raise ValueError("RGB24 input changed before read")
        pixels = src.read(info.st_size + 1)
        if len(pixels) != info.st_size or _identity(os.fstat(src.fileno())) != identity:
            raise ValueError("RGB24 input changed during read")
        return pixels


def _check(status, errors):
    if status or errors.tell():
        errors.seek(0)
        detail = errors.read(1024).decode(errors="replace").strip()
        raise ValueError(f"ffmpeg failed (exit {status}): {detail}")


def _feed(child, errors, frames, stop, job):
    try:
        hashes = []
        with child.stdin as pipe:
            for frame in frames:
                if stop.is_set():
                    return
                pixels = _read(*frame)
                if stop.is_set():
                    return
                hashes.append(stream_sink._write_frame(pipe, pixels))
        if not stop.is_set():
            _check(child.wait(timeout=stream_sink._TIMEOUT_S), errors)
            job.set_result(hashes)
    except BaseException as exc:  # noqa: BLE001 - propagate thread failures via job.result()
        job.set_exception(exc)


def _parallel(frames, outputs, size):
    count = _COUNT // len(outputs)
    children, jobs, workers = [], [], []
    stop = Event()
    # No executor exit hook or Popen.__exit__: both can wait indefinitely.
    with ExitStack() as stack:
        try:
            for i, path in enumerate(outputs):
                errors = stack.enter_context(tempfile.TemporaryFile())
                child = subprocess.Popen(
                    stream_sink._command(path, size),
                    stdin=subprocess.PIPE,
                    bufsize=0,
                    stdout=subprocess.DEVNULL,
                    stderr=errors,
                )
                children.append(child)
                stack.callback(child.stdin.close)
                group = frames[i * count : (i + 1) * count]
                job = Future()
                jobs.append(job)
                worker = Thread(target=_feed, args=(child, errors, group, stop, job), daemon=True)
                worker.start()
                workers.append(worker)

            # Observe a failed peer even if an earlier shard is blocked on stdin.
            done, pending = wait(jobs, timeout=stream_sink._TIMEOUT_S, return_when=FIRST_EXCEPTION)
            for job in done:
                job.result()
            if pending:
                raise TimeoutError("Parallel encoding timed out")
            return [digest for job in jobs for digest in job.result()]
        except BaseException:
            stop.set()
            for child in children:
                with suppress(ProcessLookupError):
                    child.kill()
            deadline = perf_counter() + 2
            for child in children:
                with suppress(subprocess.TimeoutExpired):
                    child.wait(timeout=max(0, deadline - perf_counter()))
            raise
        finally:
            # A kernel read or a write to an inherited pipe may outlive FFmpeg.
            # Only the caller can join the files, verify, or publish.
            deadline = perf_counter() + 0.2
            for worker in workers:
                worker.join(timeout=max(0, deadline - perf_counter()))


def _join(outputs, staged):
    # Only generated relative names enter the concat grammar. Each part has
    # identical AVC parameters and exactly one or two seconds of 24 fps video.
    manifest = staged.with_name("parts.ffconcat")
    manifest.write_text("".join(f"file {p.name}\n" for p in outputs), encoding="ascii")
    command = [
        *cards_movie._FFMPEG,
        "-protocol_whitelist",
        "file",
        "-f",
        "concat",
        "-safe",
        "1",
        "-auto_convert",
        "0",
        "-i",
        manifest,
        "-map",
        "0:v:0",
        "-map_metadata",
        "-1",
        "-map_metadata:s:v",
        "-1",
        "-map_chapters",
        "-1",
        "-c:v",
        "copy",
        "-fflags",
        "+bitexact",
        "-metadata:s:v",
        "encoder=",
        "-empty_hdlr_name",
        "1",
        staged,
    ]
    with tempfile.TemporaryFile() as errors:
        result = subprocess.run(
            command,
            check=False,  # _check also rejects diagnostics on a successful exit.
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=errors,
            timeout=stream_sink._TIMEOUT_S,
        )
        _check(result.returncode, errors)


def encode(paths: list[Path | str], movie: Path, size: tuple[int, int], *, parts: int = 2) -> dict:
    """Encode 96 ordered local files in 2 or 4 parts, returning duet's sink receipt.

    Supply a fresh .mp4 Path in an existing directory. Inputs must remain
    stable through verification. Symlinks to frame files are rejected.
    """
    start = perf_counter()
    if type(parts) is not int or parts not in (2, 4):
        raise ValueError("Expected parts=2 or 4")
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
    if type(paths) is not list:
        raise ValueError(f"Expected a list of exactly {_COUNT} frame paths")
    paths = paths.copy()
    if len(paths) != _COUNT or not all(isinstance(path, (Path, str)) for path in paths):
        raise ValueError(f"Expected exactly {_COUNT} local frame paths")
    sources = [Path(path).absolute() for path in paths]

    with tempfile.TemporaryDirectory(dir=movie.parent, prefix=".shard-") as work:
        staged = Path(work) / "movie.mp4"
        outputs = [Path(work) / f"part{i}.mp4" for i in range(parts)]
        begin = perf_counter()
        frames = [_snapshot(path, size[0] * size[1] * 3) for path in sources]
        rgb = _parallel(frames, outputs, size)
        _join(outputs, staged)
        encoded = perf_counter()
        verified = duet.verify(staged, size, rgb)
        checked = perf_counter()
        if any(cards_movie._identity(path) != identity for path, identity in frames):
            raise ValueError("RGB24 input changed before publication")
        os.link(staged, movie)

    return {
        **verified,
        "rgb_sha256": rgb,
        "encode_s": encoded - begin,
        "verify_s": checked - encoded,
        "wall_s": perf_counter() - start,
    }
