"""Route checks and release advice. Inputs must come from a trusted supervisor."""

from __future__ import annotations

from dataclasses import dataclass

from .budget import Snapshot, check
from .packet import AGENTS, Packet, integer, label, require, sha


@dataclass(frozen=True)
class Route:
    """An inventory is evidence for one location, runtime and subscription only."""

    worker: str
    location: str
    runtime: str
    repository_access: bool
    included_only: bool
    can_stop: bool
    isolated: bool
    verified_receipts: bool
    observed_at: int

    def __post_init__(self):
        require(self.worker in AGENTS and self.location in ("mac", "hosted"), "unsupported route")
        label(self.runtime)
        integer(self.observed_at, 0)

    def holds(self, now: int) -> list[str]:
        integer(now, 0)
        failed = [
            field
            for field in (
                "repository_access",
                "included_only",
                "can_stop",
                "isolated",
                "verified_receipts",
            )
            if getattr(self, field) is not True
        ]
        if not 0 <= now - self.observed_at <= 300:
            failed.append("runtime observation expired")
        if self.location != "mac":
            failed.append("hosted dispatch disabled")
        return failed


def holds(packet: Packet, route: Route, snapshot: Snapshot | None, *, now, demand, reserved):
    """Reason codes contain no balances. A pass only admits a local simulation."""
    problems = route.holds(now)
    if route.worker != packet.worker:
        problems.append("wrong runtime")
    if type(snapshot) is not Snapshot or snapshot.provider != route.worker:
        problems.append("missing matching allowance")
    else:
        gate = check(snapshot, now=now, demand=demand, reserved=reserved)
        if not gate.allowed:
            problems.append(gate.reason)
    return problems


@dataclass(frozen=True)
class Review:
    revision: str
    reviewer: str
    run: str
    suite: str
    evidence: str
    accepted: bool


def release_holds(
    *,
    candidate: str,
    live_head: str,
    suite: str,
    contributors: tuple[str, ...],
    review: Review,
    ci_head: str,
    required: tuple[str, ...],
    checks: dict[str, str],
    branch_ok: bool,
    rollback: str,
) -> list[str]:
    """Call again on the current head immediately before integration. Cannot merge."""
    from .packet import paths

    sha(candidate)
    sha(rollback)
    label(suite)
    require(
        type(contributors) is tuple
        and contributors
        and type(required) is tuple
        and required
        and type(checks) is dict,
        "need authors and checks",
    )
    for name in (*contributors, *required, review.reviewer, review.run, review.suite):
        label(name)
    paths((review.evidence,))
    reasons = []
    if (
        candidate != sha(live_head)
        or candidate != sha(review.revision)
        or candidate != sha(ci_head)
    ):
        reasons.append("revision changed")
    if review.reviewer in contributors:
        reasons.append("author participated in review")
    if review.suite != suite or review.accepted is not True:
        reasons.append("acceptance evidence missing")
    if not checks.keys() >= set(required) or any(v != "success" for v in checks.values()):
        reasons.append("CI incomplete")
    if rollback == candidate:
        reasons.append("invalid rollback")
    if branch_ok is not True:
        reasons.append("repository restrictions outstanding")
    return reasons
