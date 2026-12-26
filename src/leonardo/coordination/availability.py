"""Exchange short-lived usage readings between two trusted sessions on one Mac.

Run as python -m leonardo.coordination.availability. No network, model starts,
credential discovery, account identifiers or assignment permissions.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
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


def _known_key(key):
    return isinstance(key, str) and (
        key in ("weekly", "five_hour") or re.fullmatch(r"extra_[0-9a-f]{64}", key)
    )


def _read(fd: int, provider: str) -> tuple[int, Snapshot | None, dict[str, int], int]:
    try:
        source = os.open(provider, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    except FileNotFoundError:
        return -1, None, {}, 0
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
    require(isinstance(data, list) and len(data) == 7 and data[0] == provider, "wrong record")
    _, observed, policy, count, coverage, hold_until, pairs = data
    require(
        isinstance(coverage, dict)
        and all(_known_key(k) and type(r) is int and r > 0 for k, r in coverage.items()),
        "bad coverage",
    )
    require(type(hold_until) is int and hold_until >= 0, "bad hold")
    require(type(observed) is int and observed >= 0 and type(count) is int, "invalid record")
    require(isinstance(pairs, list) and len(pairs) == count, "invalid window count")
    if policy == "unknown":
        require(count == 0, "invalid marker")
        return observed, None, coverage, hold_until
    if policy == "weekly_only":
        require(provider == "codex" and count == 1, "invalid weekly policy")
    else:
        require(policy == "standard" and count >= 2, "invalid standard policy")
        require(provider == "claude" or count == 2, "invalid Codex count")
    windows = {}
    for pair in pairs:
        require(isinstance(pair, list) and len(pair) == 3, "invalid window")
        name, used, reset = pair
        require(_known_key(name) and name not in windows, "invalid identifier")
        windows[name] = Window(used, reset)
    snapshot = Snapshot(provider, observed, windows, weekly_only=policy == "weekly_only")
    require(_constraints(pairs) == (coverage, hold_until), "inconsistent coverage")
    return observed, snapshot, coverage, hold_until


def _pairs(snapshot: Snapshot, *, restored=False):
    # Stable identifiers distinguish simultaneous resets without retaining private names.
    rows = []
    for name, w in snapshot.windows.items():
        if not restored and name not in ("weekly", "five_hour"):
            name = "extra_" + hashlib.sha256(name.encode("ascii")).hexdigest()
        rows.append([name, w.used_percent, w.resets_at])
    return sorted(rows)


def _constraints(pairs):
    coverage = {key: reset for key, _, reset in pairs}
    hold_until = max((reset for _, percent, reset in pairs if percent >= 80), default=0)
    return coverage, hold_until


def _write(fd, provider, observed, policy, pairs, coverage, hold_until):
    body = json.dumps(
        [provider, observed, policy, len(pairs), coverage, hold_until, pairs]
    ).encode()
    require(len(body) <= MAX_SIZE, "oversized")
    temp = "." + secrets.token_hex(16)
    target = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
    try:
        with os.fdopen(target, "wb") as f:
            f.write(body)
        os.replace(temp, provider, src_dir_fd=fd, dst_dir_fd=fd)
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
        report["windows"] = {}
        extra = 0
        for name, w in sorted(snapshot.windows.items()):
            if name not in ("weekly", "five_hour"):
                extra += 1
                name = f"additional_{extra}"
            report["windows"][name] = {
                "remaining_percent": 100 - w.used_percent,
                "resets_at": w.resets_at,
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
                previous, old, coverage, hold_until = _read(fd, args.provider)
                observed = args.observed_at
                require(0 <= observed <= now and observed >= previous, "invalid order")
                try:
                    value = decode(raw.decode("utf-8"), MAX_SIZE)
                    if args.provider == "codex":
                        snap = parse_codex(value, args.observed_at, weekly_only=args.weekly_only)
                    else:
                        require(not args.weekly_only, "unsupported policy")
                        snap = parse_claude(value, args.observed_at)
                    pairs = _pairs(snap)
                    active = {k: r for k, r in coverage.items() if r > observed}
                    current, cap = _constraints(pairs)
                    # A short window may reset in transit. Keep the other constraints even
                    # when this reading cannot be displayed. Retain coincident resets too.
                    coverage = active.copy()
                    for key, reset in current.items():
                        coverage[key] = max(active.get(key, 0), reset)
                    hold_until = max(cap, hold_until if hold_until > observed else 0)
                    require(_status(snap, now, False)["status"] != "unknown", "expired")
                    require(cap == hold_until, "missing active cap")
                    require(coverage == current, "missing active window")
                    if observed == previous:
                        require(
                            old is not None and _pairs(old, restored=True) == pairs,
                            "conflicting reading",
                        )
                    policy = "weekly_only" if args.weekly_only and len(pairs) == 1 else "standard"
                    _write(fd, args.provider, observed, policy, pairs, coverage, hold_until)
                except (OSError, ValueError):
                    # An unusable refresh must not allow replay of an older green signal.
                    _write(fd, args.provider, observed, "unknown", [], coverage, hold_until)
                    raise
            result = {"authorized": False}
            for provider in AGENTS:
                result[provider] = _status(
                    _read(fd, provider)[1], now, getattr(args, "private", False)
                )
    except (OSError, ValueError):
        print("Reading unavailable. Hold work and check the private meter.", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
