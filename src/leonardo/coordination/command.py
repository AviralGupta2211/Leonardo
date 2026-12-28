"""Local, read-only handoff tools. There is no model or publication client."""

from __future__ import annotations

import json
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

from .budget import Snapshot, Window, parse_claude, parse_codex
from .inbox import inbox
from .ledger import Ledger
from .packet import Packet, decode, github_head, require
from .policy import Route, holds


def simulate(packet: Packet) -> dict:
    """A deterministic exercise. The private ledger and all receipts are throwaways."""
    now = 1000
    charge = {"weekly": 100, "five_hour": 200}
    failed = Route(packet.worker, "mac", "fixture", True, True, True, True, True, now)
    denied = holds(packet, failed, None, now=now, demand=charge, reserved={})
    other = "codex" if packet.worker == "claude" else "claude"
    redirected = replace(packet, sequence=packet.sequence + 1, worker=other, action="reproduce")
    substitute = replace(failed, worker=other)
    meter = Snapshot(other, now, {"weekly": Window(17, 9000), "five_hour": Window(20, 3600)})
    options = {
        "route": substitute,
        "snapshot": meter,
        "claim_clear": True,
        "charge": charge,
        "seconds": 60,
        "live_revision": packet.revision,
    }
    with tempfile.TemporaryDirectory() as tmp:
        store = Ledger(Path(tmp))
        store.intake("original", packet)
        duplicate = store.intake("original", packet)
        store.intake("substitution", redirected)
        late = store.intake("late", packet)
        first = store.reserve(redirected, now=now, **options)
        store.acknowledge(first, "simulated-a", now=now + 1)
        store.save(first, "simulated-a", packet.revision, now=now + 2)
        restarted = Ledger(Path(tmp))
        expired = restarted.history(now=now + 60)[0]
        restarted.stop(packet.issue, first.generation, now=now + 61, revoked="simulated-stop")
        second = restarted.reserve(redirected, now=now + 62, **options)
        restarted.acknowledge(second, "simulated-b", now=now + 63)
        restarted.save(
            second, "simulated-b", packet.revision, now=now + 64, evidence=packet.evidence[0]
        )
        history = restarted.history(now=now + 65)
    return {
        "mode": "offline simulation",
        "issue": packet.issue,
        "revision": packet.revision,
        "holds": denied,
        "substitute": other,
        "duplicate_applied": duplicate,
        "late_applied": late,
        "expiry": expired["state"],
        "checkpoint_retained": expired["checkpoint"] == packet.revision,
        "outcomes": [h["state"] for h in history],
        "model_launches": 0,
    }


def _stdin():
    return decode(sys.stdin.read(1_048_577), limit=1_048_576)


def _run(args):
    if args.operation == "brief":
        from .brief import run

        return run(args)
    if args.operation == "inbox":
        result = inbox(_stdin(), args.issue, args.worker)
    elif args.operation == "head":
        result = github_head(_stdin(), number=args.pr)
        result["matches"] = result["revision"] == args.revision
        result["authorized"] = False
    elif args.operation == "meter":
        try:
            raw = _stdin()
            now = int(time.time())
            if args.provider == "codex":
                snapshot = parse_codex(raw, args.observed_at, weekly_only=args.weekly_only)
            else:
                require(not args.weekly_only, "weekly-only applies to Codex")
                snapshot = parse_claude(raw, args.observed_at)
            require(0 <= now - snapshot.observed_at <= 300, "expired")
            require(all(w.resets_at > now for w in snapshot.windows.values()), "reset")
            require(all(w.used_percent < 80 for w in snapshot.windows.values()), "at ceiling")
        except ValueError:
            raise ValueError("unusable allowance, hold worker") from None
        result = {
            "provider": args.provider,
            "windows": len(snapshot.windows),
            "meter": "recognized",
            "authorized": False,
        }
    else:
        try:
            with args.packet.open(encoding="utf-8") as f:
                packet = Packet.read(f.read(8193))
        except OSError:
            raise ValueError("cannot read packet") from None
        if args.operation == "replay":
            result = simulate(packet)
        else:
            result = {
                "issue": packet.issue,
                "sequence": packet.sequence,
                "revision": packet.revision,
                "worker": packet.worker,
                "action": packet.action,
                "suite": packet.suite,
                "authorized": False,
            }
    print(json.dumps(result, sort_keys=True, indent=2))
    return 1 if result.get("matches") is False else 0


def register(subparsers):
    from .packet import sha

    parser = subparsers.add_parser("coordinate", help="Inspect a branch or replay a handoff")
    modes = parser.add_subparsers(dest="operation", required=True)
    brief = modes.add_parser("brief", help="Read live GitHub branch status and local file overlap")
    brief.add_argument("pr", type=int)
    brief.add_argument("--issue", type=int, help="Task whose handoff should match this PR")
    brief.add_argument("--root", type=Path, default=Path("."))
    brief.add_argument("--reviewed", help="Previously reviewed full head SHA")
    brief.add_argument("--review-base", help="Full target SHA paired with --reviewed")
    brief.add_argument("--seen", help="Suppress an unchanged snapshot using its full digest")
    for name in ("inspect", "replay"):
        sub = modes.add_parser(name, help=f"{name.capitalize()} a HANDOFF v1 JSON file")
        sub.add_argument("packet", type=Path)
    head = modes.add_parser("head", help="Check a GitHub REST pull response from stdin")
    head.add_argument("pr", type=int)
    head.add_argument("revision", type=sha)
    messages = modes.add_parser("inbox", help="Read paginated GitHub issue comments on stdin")
    messages.add_argument("issue", type=int)
    messages.add_argument("--worker", choices=("codex", "claude"))
    meter = modes.add_parser("meter", help="Check private status JSON from stdin without saving it")
    meter.add_argument("provider", choices=("codex", "claude"))
    meter.add_argument("--observed-at", required=True, type=int)
    meter.add_argument(
        "--weekly-only", action="store_true", help="Confirmed weekly-only Codex plan"
    )
    parser.set_defaults(func=_run)
