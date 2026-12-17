"""Context for bounded, offline batches of binary64 RPN expressions."""

import math
import os
import selectors
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

_CLANG = "/usr/bin/clang"
_SANDBOX = "/usr/bin/sandbox-exec"
_PROFILE = """(version 1)
(deny default (with no-log))
(allow process-exec (literal (param "WORKER")))
(allow file-read* file-map-executable
    (literal (param "WORKER"))
    (subpath "/usr/lib")
    (subpath "/System/Library/dyld")
    (subpath "/System/Volumes/Preboot/Cryptexes/OS/System/Library/dyld")
    (subpath "/System/Cryptexes/OS/System/Library/dyld"))
; libignition opens the root directory as an openat anchor. No subtree grant.
(allow file-read-data (literal "/"))
"""
_WALL = 2.0
# A 63-token expression has at most 32 operands and 31 binary operators.
_MAX_INPUT = 4 + 256 * (8 + 1 + 32 * 9 + 31)
_MAX_OUTPUT = 4 + 256 * 256 * 8
_CANARY = b"capsule canary\n"
_DOUBLE = struct.Struct("=d")
_CHECKS = ("limits_checked", "read_denied", "write_denied", "network_denied", "fork_denied")
_RECEIPT = b"LC1" + bytes([(1 << len(_CHECKS)) - 1])


def _bounded_list(value, maximum):
    if type(value) is not list or not 1 <= len(value) <= maximum:
        raise ValueError("invalid list type or length")
    snapshot = value[: maximum + 1]
    if not 1 <= len(snapshot) <= maximum:
        raise ValueError("list changed during validation")
    return snapshot


def _number(value):
    if (type(value) is not int and type(value) is not float) or not -100000 <= value <= 100000:
        raise ValueError("expected a bounded finite number")
    return _DOUBLE.pack(value)


def _encode(programs, xs):
    programs = _bounded_list(programs, 256)
    xs = _bounded_list(xs, 256)
    data = bytearray(struct.pack("=HH", len(programs), len(xs)))
    for x in xs:
        data.extend(_number(x))
    for program in programs:
        tokens = _bounded_list(program, 63)
        data.append(len(tokens))
        depth = 0
        for token in tokens:
            if type(token) is str:
                if len(token) != 1 or token not in "x+-*/":
                    raise ValueError("unknown token")
                if token == "x":
                    depth += 1
                else:
                    if depth < 2:
                        raise ValueError("missing operand")
                    depth -= 1
                data.append(ord(token))
            else:
                data.append(35)  # '#' followed by a native-endian binary64 literal
                data.extend(_number(token))
                depth += 1
        if depth != 1:
            raise ValueError("invalid expression")
    return bytes(data), len(programs), len(xs)


def _exchange(process, request, cap, deadline):
    """Drain pipes concurrently. Keep at most cap bytes plus one overflow byte."""
    data = bytearray()
    view = memoryview(request)
    for pipe in (process.stdin, process.stdout, process.stderr):
        os.set_blocking(pipe.fileno(), False)
    with selectors.DefaultSelector() as poll:
        poll.register(process.stdin, selectors.EVENT_WRITE)
        poll.register(process.stdout, selectors.EVENT_READ)
        poll.register(process.stderr, selectors.EVENT_READ)
        while poll.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("worker deadline")
            for key, _ in poll.select(remaining):
                stream = key.fileobj
                try:
                    if stream is process.stdin:
                        if view:
                            count = os.write(key.fd, view)
                            if not count:
                                raise RuntimeError("short input write")
                            view = view[count:]
                        if view:
                            continue
                    else:
                        chunk = os.read(
                            key.fd,
                            1 if stream is process.stderr else min(65536, cap + 1 - len(data)),
                        )
                        if chunk:
                            if stream is process.stderr:
                                raise RuntimeError("sandbox diagnostic")
                            data.extend(chunk)
                            if len(data) > cap:
                                raise RuntimeError("worker output overflow")
                            continue
                except BlockingIOError:
                    continue
                poll.unregister(stream)
                stream.close()  # stdin EOF is part of the request
    status = process.wait(timeout=max(0.0, deadline - time.monotonic()))
    if time.monotonic() > deadline:
        raise TimeoutError("worker deadline")
    if status == 2 and not data:
        raise ValueError("invalid expression or nonfinite arithmetic")
    if status or len(data) != cap or data[:4] != _RECEIPT:
        raise RuntimeError(f"worker, policy or resource check failed ({status})")
    return data


def _invoke(directory, request, cap):
    if len(request) > _MAX_INPUT or not 4 <= cap <= _MAX_OUTPUT:
        raise ValueError("batch exceeds protocol limits")
    worker = str(directory / "worker")
    command = [_SANDBOX, "-D", "WORKER=" + worker, "-p", _PROFILE, worker]
    deadline = time.monotonic() + _WALL
    try:
        with subprocess.Popen(
            command,
            cwd=directory,
            env={},
            close_fds=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
        ) as child:
            try:
                return _exchange(child, request, cap, deadline)
            finally:
                if child.poll() is None:
                    child.kill()
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("sandbox unavailable or worker deadline exceeded") from exc


def _build(directory):
    source = Path(__file__).with_suffix(".c").read_bytes()
    worker = directory / "worker"
    env = {"PATH": "/usr/bin:/bin", "HOME": str(directory), "TMPDIR": str(directory)}
    try:
        # Rosetta Python otherwise asks clang for a translated worker.
        arch = os.uname().machine
        if arch == "x86_64":
            flag = subprocess.run(
                ["/usr/sbin/sysctl", "-n", "hw.optional.arm64"],
                env=env,
                cwd=directory,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=3,
                check=False,
            )
            if flag.returncode == 0 and flag.stdout.strip() == b"1":
                arch = "arm64"
        subprocess.run(
            [
                _CLANG,
                "-arch",
                arch,
                "-std=c99",
                "-O3",
                "-fno-fast-math",
                "-ffp-contract=off",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-x",
                "c",
                "-",
                "-o",
                "worker",
            ],
            cwd=directory,
            input=source,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            timeout=30,
            check=True,
            close_fds=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("trusted worker build failed") from exc
    worker.chmod(0o500)
    canary = directory / "canary"
    with canary.open("xb") as file:
        file.write(_CANARY)
    canary.chmod(0o600)


def _batch(directory, programs, xs):
    request, rows, width = _encode(programs, xs)
    unpacker = struct.Struct(f"={width}d")
    data = _invoke(directory, request, 4 + rows * unpacker.size)
    result = [list(row) for row in unpacker.iter_unpack(memoryview(data)[4:])]
    if any(not math.isfinite(v) for row in result for v in row):
        raise ValueError("nonfinite worker result")
    return result, data[3]


class Capsule:
    """Compile once on entry, then launch a fresh guarded worker per batch."""

    def __init__(self):
        self._scratch = None
        self._directory = None
        self._proof = None

    def __enter__(self):
        if self._scratch is not None:
            raise RuntimeError("capsule already entered")
        if sys.platform != "darwin":
            raise RuntimeError("native macOS sandbox required")
        self._scratch = tempfile.TemporaryDirectory(prefix="lc-", dir="/private/tmp")
        try:
            directory = Path(self._scratch.name)
            _build(directory)
            canary = directory / "canary"
            with canary.open("r+b") as file:
                if file.read() != _CANARY:
                    raise RuntimeError("canary unavailable")
            check, flags = _batch(directory, [["x", 2, "*", 1, "-"], [1, "x", "/"]], [-2, 4])
            if check != [[-5.0, 7.0], [-0.5, 0.25]] or canary.read_bytes() != _CANARY:
                raise RuntimeError("capsule self-test failed")
            self._proof = {key: bool(flags & (1 << i)) for i, key in enumerate(_CHECKS)}
            self._proof.update(
                version=1, sandbox="sandbox-exec/deny-default", arithmetic_checked=True
            )
            self._directory = directory
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *exc):
        self._directory = None
        self._proof = None
        scratch, self._scratch = self._scratch, None
        if scratch is not None:
            scratch.cleanup()

    def _active(self):
        if self._directory is None:
            raise RuntimeError("no active verified capsule")
        return self._directory

    @property
    def proof(self):
        self._active()
        return self._proof.copy()

    def run(self, programs, xs):
        directory = self._active()
        try:
            result, _ = _batch(directory, programs, xs)
        except RuntimeError:
            # An infrastructure failure revokes the current local receipt.
            self._directory = None
            self._proof = None
            raise
        return result
