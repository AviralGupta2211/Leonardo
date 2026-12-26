"""Pure eligibility checks for private, account-wide quota snapshots.

Times are integer Unix seconds. All amounts are percentage points of each
window's full allowance. Callers supply the observation time, the current
time and complete estimates including execution, review and safety margins.
Parsing raises ValueError for unusable meters. Decisions carry no account
values. This module performs no I/O and never reads the system clock.
"""

from collections.abc import Mapping
from dataclasses import InitVar, dataclass, field
from fractions import Fraction
from types import MappingProxyType

_REQUIRED = {"five_hour", "weekly"}
_CODEX_DURATIONS = {300: "five_hour", 10080: "weekly"}
_CODEX_METADATA = {
    "limitId",
    "limitName",
    "normalModelSlug",
    "credits",
    "individualLimit",
    "spendControlReached",
    "planType",
    "rateLimitReachedType",
}


def _timestamp(value: object) -> bool:
    return type(value) is int and value >= 0


def _percentage(value: object) -> bool:
    # The bounds reject infinities and NaN without converting arbitrarily large ints.
    return type(value) in (int, float) and 0 <= value <= 100


@dataclass(frozen=True, slots=True)
class Window:
    used_percent: float
    resets_at: int

    def __post_init__(self) -> None:
        if not _percentage(self.used_percent) or not _timestamp(self.resets_at):
            raise ValueError("invalid usage or reset time")


@dataclass(frozen=True, slots=True)
class Snapshot:
    """An immutable copy of every active window.

    Restoring a single weekly window requires the same explicit Codex policy
    as parsing it. The policy is an input, never inferred from stored windows.
    """

    provider: str
    observed_at: int
    windows: Mapping[str, Window]
    weekly_only: InitVar[bool] = field(default=False, kw_only=True)

    def __post_init__(self, weekly_only: bool) -> None:
        if type(self.provider) is not str or self.provider not in ("codex", "claude"):
            raise ValueError("invalid provider")
        if type(weekly_only) is not bool or (weekly_only and self.provider != "codex"):
            raise ValueError("invalid weekly-only policy")
        if not _timestamp(self.observed_at) or not isinstance(self.windows, Mapping):
            raise ValueError("invalid observation")
        windows = dict(self.windows)
        if not _REQUIRED.issubset(windows) and not (weekly_only and windows.keys() == {"weekly"}):
            raise ValueError("missing required window")
        for name, window in windows.items():
            if type(name) is not str or not name.isascii() or not name.isidentifier():
                raise ValueError("invalid window name")
            if type(window) is not Window or window.resets_at <= self.observed_at:
                raise ValueError("invalid or already reset window")
        object.__setattr__(self, "windows", MappingProxyType(windows))


@dataclass(frozen=True, slots=True)
class Decision:
    allowed: bool
    reason: str

    def __bool__(self) -> bool:
        return self.allowed


def _object(value: object) -> dict:
    if type(value) is not dict:
        raise ValueError("missing or malformed meter object")
    return value


def parse_codex(payload: dict, observed_at: int, *, weekly_only: bool = False) -> Snapshot:
    """Read the account/rateLimits/read result without a legacy rateLimits fallback.

    Require 300- and 10080-minute windows in either order. Only a confirmed
    weekly-only account may opt into a weekly primary with an explicit null
    secondary. A reported secondary is always parsed and enforced.
    """
    limits = _object(_object(payload).get("rateLimitsByLimitId"))
    if limits.keys() != {"codex"}:
        raise ValueError("missing or unsupported Codex limit ID")
    meter = _object(limits["codex"])
    if meter.get("limitId") not in (None, "codex") or meter.get("rateLimitReachedType") is not None:
        raise ValueError("conflicting or exhausted Codex meter")
    spend_control = meter.get("spendControlReached")
    if meter.get("individualLimit") is not None or (
        spend_control is not None and spend_control is not False
    ):
        raise ValueError("unsupported Codex individual limit or spend control")
    if meter.keys() - _CODEX_METADATA != {"primary", "secondary"}:
        raise ValueError("missing or unsupported Codex window")

    windows = {}
    for slot in ("primary", "secondary"):
        if weekly_only is True and slot == "secondary" and meter[slot] is None:
            continue
        raw = _object(meter[slot])
        if raw.keys() != {"windowDurationMins", "usedPercent", "resetsAt"}:
            raise ValueError("invalid Codex window fields")
        minutes = raw["windowDurationMins"]
        if type(minutes) is not int or minutes not in _CODEX_DURATIONS:
            raise ValueError("unsupported Codex window duration")
        name = _CODEX_DURATIONS[minutes]
        if name in windows:
            raise ValueError("duplicate Codex window")
        windows[name] = Window(raw["usedPercent"], raw["resetsAt"])
    return Snapshot("codex", observed_at, windows, weekly_only=weekly_only)


def parse_claude(payload: dict, observed_at: int) -> Snapshot:
    """Read statusLine rate_limits.five_hour and seven_day, renaming seven_day to weekly.

    Every entry must supply used_percentage and resets_at. Additional windows
    retain their native names and become mandatory in both accounting maps.
    """
    limits = _object(_object(payload).get("rate_limits"))
    if not {"five_hour", "seven_day"}.issubset(limits) or "weekly" in limits:
        raise ValueError("missing or ambiguous Claude window")
    windows = {}
    for key, value in limits.items():
        raw = _object(value)
        if raw.keys() != {"used_percentage", "resets_at"}:
            raise ValueError("invalid Claude window fields")
        name = "weekly" if key == "seven_day" else key
        windows[name] = Window(raw["used_percentage"], raw["resets_at"])
    return Snapshot("claude", observed_at, windows)


def check(
    snapshot: Snapshot,
    *,
    now: int,
    demand: dict[str, float],
    reserved: dict[str, float],
    max_age: int = 300,
) -> Decision:
    """Require a fresh observation and a projected total strictly below 80% in every window.

    Both maps must cover exactly the reported windows. Demand must be positive
    and include review and safety. Reserved may explicitly be zero.
    A snapshot is usable through max_age seconds, but never at or after a reset.
    """
    if type(snapshot) is not Snapshot:
        return Decision(False, "invalid snapshot")
    if not _timestamp(now) or type(max_age) is not int or max_age <= 0:
        return Decision(False, "invalid time or max_age")
    if now < snapshot.observed_at:
        return Decision(False, "future observation")
    if now - snapshot.observed_at > max_age:
        return Decision(False, "stale observation")

    for label, amounts in (("demand", demand), ("reserved", reserved)):
        if type(amounts) is not dict or amounts.keys() != snapshot.windows.keys():
            return Decision(False, f"incorrect {label} windows")
        if not all(_percentage(value) for value in amounts.values()):
            return Decision(False, f"invalid {label}")

    for name, window in snapshot.windows.items():
        if demand[name] <= 0:
            return Decision(False, "invalid demand")
        if now >= window.resets_at:
            return Decision(False, "window reset")
        # Compare the supplied decimal values exactly, even at a fractional boundary.
        amounts = window.used_percent, demand[name], reserved[name]
        if sum(Fraction(str(value)) for value in amounts) >= 80:
            return Decision(False, "quota threshold reached")
    return Decision(True, "eligible")
