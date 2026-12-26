"""Exchange short-lived usage readings between two trusted sessions on one Mac.

Run as python -m leonardo.coordination.availability. No network, model starts,
credential discovery, account identifiers or assignment permissions.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import secrets
import stat
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from .budget import Snapshot, Window, parse_claude, parse_codex
from .packet import AGENTS, decode, require

MAX_AGE = 300
MAX_SIZE = 65536


@contextmanager
def _private_dir():
    path = Path.home() / ".leonardo-availability"
    path.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        require(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700, "unsafe dir")
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield fd
    finally:
        os.close(fd)


def _read(fd: int, provider: str) -> Snapshot | None:
    try:
        source = os.open(provider, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    except FileNotFoundError:
        return None
    with os.fdopen(source, "rb") as f:
        info = os.fstat(f.fileno())
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_nlink == 1
            and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o600,
            "unsafe file",
        )
        data = decode(f.read(MAX_SIZE + 1).decode("utf-8"), MAX_SIZE)
    require(isinstance(data, list) and len(data) == 3 and data[0] == provider, "wrong record")
    _, observed, pairs = data
    require(isinstance(pairs, list) and len(pairs) > 0, "invalid windows")
    # The first pair is always weekly. A weekly-only record is Codex-specific.
    names = ["weekly", "five_hour"] + [f"additional_{i}" for i in range(1, len(pairs) - 1)]
    windows = {}
    for name, pair in zip(names, pairs):
        require(isinstance(pair, list) and len(pair) == 2, "invalid pair")
        windows[name] = Window(*pair)
    return Snapshot(
        provider, observed, windows, weekly_only=provider == "codex" and len(pairs) == 1
    )


def _write(fd: int, snapshot: Snapshot) -> None:
    # Retain only numbers and a fixed provider label, never arbitrary status-line fields.
    windows = snapshot.windows
    names = ["weekly"]
    if "five_hour" in windows:
        names.append("five_hour")
    names.extend(sorted(set(windows) - set(names)))
    pairs = [[windows[name].used_percent, windows[name].resets_at] for name in names]
    body = json.dumps([snapshot.provider, snapshot.observed_at, pairs]).encode()
    require(len(body) <= MAX_SIZE, "oversized")
    temp = "." + secrets.token_hex(16)
    target = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
    try:
        with os.fdopen(target, "wb") as f:
            f.write(body)
        os.replace(temp, snapshot.provider, src_dir_fd=fd, dst_dir_fd=fd)
    finally:
        try:
            os.unlink(temp, dir_fd=fd)
        except FileNotFoundError:
            pass


def _status(snapshot: Snapshot | None, now: int, private: bool) -> dict:
    if snapshot is None or not 0 <= now - snapshot.observed_at <= MAX_AGE:
        return {"status": "unknown"}
    if any(now >= w.resets_at for w in snapshot.windows.values()):
        return {"status": "unknown"}
    # A reading below the pilot hold threshold is still not a spend decision.
    held = any(w.used_percent >= 80 for w in snapshot.windows.values())
    report = {"status": "hold" if held else "reported"}
    if private:
        report["observed_at"] = snapshot.observed_at
        report["windows"] = {
            name: {"remaining_percent": 100 - w.used_percent, "resets_at": w.resets_at}
            for name, w in snapshot.windows.items()
        }
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    show = modes.add_parser("show", help="Display redacted scheduling signals")
    show.add_argument("--private", action="store_true", help="Also show fresh local numbers")
    record = modes.add_parser("record", help="Reduce an approved reading on stdin")
    record.add_argument("provider", choices=AGENTS)
    record.add_argument("--observed-at", type=int, required=True)
    record.add_argument("--weekly-only", action="store_true", help="Confirmed Codex policy")
    args = parser.parse_args(argv)
    try:
        if args.mode == "record":
            raw = sys.stdin.buffer.read(MAX_SIZE + 1)
        with _private_dir() as fd:
            now = int(time.time())
            if args.mode == "record":
                old = _read(fd, args.provider)
                require(old is None or args.observed_at >= old.observed_at, "older record")
                try:
                    value = decode(raw.decode("utf-8"), MAX_SIZE)
                    if args.provider == "codex":
                        snap = parse_codex(value, args.observed_at, weekly_only=args.weekly_only)
                    else:
                        require(not args.weekly_only, "unsupported policy")
                        snap = parse_claude(value, args.observed_at)
                    require(_status(snap, now, False)["status"] != "unknown", "expired")
                    _write(fd, snap)
                except (OSError, ValueError):
                    if old is not None:
                        os.unlink(args.provider, dir_fd=fd)
                    raise
            result = {"authorized": False}
            for provider in AGENTS:
                result[provider] = _status(
                    _read(fd, provider), now, getattr(args, "private", False)
                )
    except (OSError, ValueError):
        print("Reading unavailable. Hold work and check the private meter.", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
