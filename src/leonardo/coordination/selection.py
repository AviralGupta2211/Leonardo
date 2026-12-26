"""Offline weekly advice for trusted inputs. No discovery, account access or dispatch.

Supply remaining budgets after existing commitments. IDs are stable and case-sensitive.
Workers identify independent people or agents, approaches identify distinct methods, and
the caller attests comparability and verification. Nothing here authenticates evidence.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from sys import float_info
from unicodedata import normalize


@dataclass(frozen=True)
class Resource:
    """Available integer units this week and foregone milestone value per unit."""

    available: int
    opportunity_cost: float = 0.0


@dataclass(frozen=True)
class Outcome:
    """One unique attempt, including rejected work (accepted=False).

    Mark comparable only for the same evaluation standard and task family.
    Set verified_by only for a completed verdict. Self-reviews are ignored.
    """

    attempt_id: str
    worker: str
    capability: str
    difficulty: str
    accepted: bool
    comparable: bool
    verified_by: str | None = None


@dataclass(frozen=True)
class Estimate:
    """Beta(1, 1) prior updated with comparable acceptances and rejections."""

    accepted: int = 0
    rejected: int = 0

    @property
    def cold_start(self) -> bool:
        return self.accepted + self.rejected == 0

    @property
    def mean(self) -> float:
        return (self.accepted + 1) / (self.accepted + self.rejected + 2)

    @property
    def uncertainty(self) -> float:
        """Posterior standard deviation, including uncertainty at cold start."""
        return math.sqrt(self.mean * (1 - self.mean) / (self.accepted + self.rejected + 3))


@dataclass(frozen=True)
class Attempt:
    """One possible lead. Costs map budgets to positive integer units.

    Files are repository-relative POSIX paths or subtrees. Claims name exclusive
    resources such as a timing rig. Both are case-insensitive and exclusive for the week.
    """

    worker: str
    approach: str
    costs: Mapping[str, int]
    files: tuple[str, ...] = ()
    claims: tuple[str, ...] = ()


@dataclass(frozen=True)
class Competition:
    """Explicit proposal for a second, independently produced attempt.

    marginal_gain is an absolute additional probability of verified success
    (alternate succeeds where lead fails), never inferred from independent failures.
    It is capped at both the alternate mean and the lead's remaining failure mass.
    """

    lead: str
    alternate: str
    marginal_gain: float


@dataclass(frozen=True)
class Milestone:
    """One deliverable, one candidate per worker. The name uniquely identifies the value.

    The reviewer cannot implement this milestone. Reserve review_costs per attempt.
    All candidates may lead alone. Each competition names two of those workers.
    """

    name: str
    capability: str
    difficulty: str
    value: float
    attempts: tuple[Attempt, ...]
    reviewer: str
    review_costs: Mapping[str, int]
    priority: float = 1.0
    competitions: tuple[Competition, ...] = ()


@dataclass(frozen=True)
class Choice:
    """One milestone credited once. Expected value includes priority, before costs."""

    milestone: str
    lead: str
    alternate: str | None
    reviewer: str
    probability: float
    marginal_gain: float
    expected_value: float
    opportunity_cost: float
    lead_estimate: Estimate
    alternate_estimate: Estimate | None


@dataclass(frozen=True)
class Plan:
    """Advisory totals include review. optimal is false if the search was trimmed."""

    choices: tuple[Choice, ...]
    used: dict[str, int]
    net_value: float
    optimal: bool


def _labels(*values: str) -> None:
    for v in values:
        if not isinstance(v, str) or not v or v != v.strip() or not v.isprintable():
            raise ValueError("expected nonempty, trimmed, printable labels")


def _number(value: float) -> float:
    if type(value) not in (int, float) or not 0 <= value <= float_info.max:
        raise ValueError("expected a finite nonnegative number")
    return float(value)


def _units(value: int, minimum: int) -> None:
    if type(value) is not int or not minimum <= value <= float_info.max:
        raise ValueError(f"expected integer units >= {minimum}")


def efficacy(outcomes: Sequence[Outcome]) -> dict[tuple[str, str, str], Estimate]:
    """Group by (worker, capability, difficulty). Missing groups use Estimate()."""
    seen = set()
    groups = {}
    for o in outcomes:
        _labels(o.attempt_id, o.worker, o.capability, o.difficulty)
        if o.attempt_id in seen:
            raise ValueError("duplicate attempt_id")
        seen.add(o.attempt_id)
        if type(o.accepted) is not bool or type(o.comparable) is not bool:
            raise ValueError("accepted and comparable must be booleans")
        if o.verified_by is None:
            continue
        _labels(o.verified_by)
        if not o.comparable or o.verified_by == o.worker:
            continue
        key = o.worker, o.capability, o.difficulty
        old = groups.get(key, Estimate())
        groups[key] = Estimate(old.accepted + o.accepted, old.rejected + (not o.accepted))
    return groups


@dataclass(frozen=True)
class _Load:
    """Hashable reservations let equivalent partial plans share one search state."""

    units: tuple[tuple[str, int], ...] = ()
    targets: frozenset[str] = frozenset()
    with_parents: frozenset[str] = frozenset()

    def plus(self, other: _Load, resources: Mapping[str, Resource]) -> _Load | None:
        if self.targets & other.with_parents or other.targets & self.with_parents:
            return None
        used = dict(self.units)
        for key, amount in other.units:
            used[key] = used.get(key, 0) + amount
            if used[key] > resources[key].available:
                return None
        return _Load(
            tuple(sorted(used.items())),
            self.targets | other.targets,
            self.with_parents | other.with_parents,
        )


def _costs(costs: Mapping[str, int], resources: Mapping[str, Resource]) -> Counter[str]:
    if not isinstance(costs, Mapping) or not costs:
        raise ValueError("each attempt and review needs a nonempty cost mapping")
    for key, units in costs.items():
        _labels(key)
        if key not in resources:
            raise ValueError(f"unknown resource {key}")
        _units(units, 1)
    return Counter(costs)


def _load(attempt: Attempt, review: Counter[str], resources: Mapping[str, Resource]) -> _Load:
    _labels(attempt.worker, attempt.approach)
    if not isinstance(attempt.files, tuple) or not isinstance(attempt.claims, tuple):
        raise TypeError("files and claims must be tuples")
    _labels(*attempt.files, *attempt.claims)
    targets = {"claim:" + c.casefold() for c in attempt.claims}
    parents = set()
    for name in attempt.files:
        path = PurePosixPath(normalize("NFC", name.casefold()))
        if not path.parts or path.is_absolute() or ".." in path.parts or "\\" in name:
            raise ValueError("expected a relative POSIX file or subtree")
        targets.add("file:" + str(path))
        parents.update("file:" + str(p) for p in path.parents)
    units = _costs(attempt.costs, resources) + review
    return _Load(tuple(sorted(units.items())), frozenset(targets), frozenset(targets | parents))


def _options(
    m: Milestone,
    resources: Mapping[str, Resource],
    estimates: Mapping[tuple[str, str, str], Estimate],
) -> list[tuple[Choice, _Load]]:
    _labels(m.name, m.capability, m.difficulty, m.reviewer)
    weight = _number(_number(m.value) * _number(m.priority))
    review = _costs(m.review_costs, resources)
    loads = {}
    rates = {}
    methods = {}
    options = []

    def offer(lead: str, alternate: str | None, gain: float, load: _Load) -> None:
        probability = rates[lead].mean + gain
        cost = _number(sum(float(resources[k].opportunity_cost) * n for k, n in load.units))
        value = probability * weight
        if value > cost:
            choice = Choice(
                m.name,
                lead,
                alternate,
                m.reviewer,
                probability,
                gain,
                value,
                cost,
                rates[lead],
                rates.get(alternate),
            )
            options.append((choice, load))

    if not m.attempts:
        raise ValueError("expected at least one candidate")
    for a in m.attempts:
        load = _load(a, review, resources)
        if a.worker in methods:
            raise ValueError("duplicate worker for milestone")
        methods[a.worker] = a.approach.casefold()
        if a.worker == m.reviewer or _Load().plus(load, resources) is None:
            continue
        loads[a.worker] = load
        rates[a.worker] = estimates.get((a.worker, m.capability, m.difficulty), Estimate())
        offer(a.worker, None, 0.0, load)

    seen = set()
    for pair in m.competitions:
        lead, alt = pair.lead, pair.alternate
        _labels(lead, alt)
        gain = _number(pair.marginal_gain)
        if gain > 1 or lead == alt or lead not in methods or alt not in methods:
            raise ValueError("expected two different candidates and marginal_gain in [0, 1]")
        if (lead, alt) in seen:
            raise ValueError("duplicate competition")
        seen.add((lead, alt))
        if not gain or methods[lead] == methods[alt] or lead not in loads or alt not in loads:
            continue
        load = loads[lead].plus(loads[alt], resources)
        if load is not None:
            offer(lead, alt, min(gain, rates[alt].mean, 1 - rates[lead].mean), load)
    return options


@dataclass(frozen=True)
class _Score:
    net: float = 0.0
    choices: tuple[Choice, ...] = ()
    alternates: int = 0
    ids: tuple[tuple[str, str, str], ...] = ()

    def plus(self, choice: Choice) -> _Score:
        gain = choice.expected_value - choice.opportunity_cost
        key = choice.milestone, choice.lead, choice.alternate or ""
        return _Score(
            _number(self.net + gain),
            self.choices + (choice,),
            self.alternates + (choice.alternate is not None),
            self.ids + (key,),
        )

    def rank(self) -> tuple:
        return -self.net, self.alternates, self.ids


_WIDTH = 256


def select(
    milestones: Sequence[Milestone],
    resources: Mapping[str, Resource],
    outcomes: Sequence[Outcome] = (),
) -> Plan:
    """Recommend zero or one solo/pair per milestone, never dispatch work.

    Maximize sum(value * priority * success probability - opportunity cost).
    Use posterior means for solos, including 0.5 at cold start. Uncertainty is
    reported separately. Only declared competitions can add probability.
    Visit milestones by descending best net value then name. Break equal totals by
    fewer alternates, then lexicographic IDs in visit order. Unknown budgets are errors.

    Keep at most 256 distinct loads between milestones, expanding each against only
    the listed candidates and pairs plus skipping. When trimming, prefer the best plan
    at each attempt count, then fill by rank. This keeps room for later milestones but
    may miss the global optimum. No Cartesian product of weekly plans is built.
    """
    for key, resource in resources.items():
        _labels(key)
        _units(resource.available, 0)
        _number(resource.opportunity_cost)
    estimates = efficacy(outcomes)
    groups = {}
    claim_counts = Counter()
    for m in milestones:
        options = _options(m, resources, estimates)
        if m.name in groups:
            raise ValueError("duplicate milestone")
        groups[m.name] = options
        claim_counts.update({k for _, load in options for k in load.with_parents})

    # Intra-pair conflicts were checked above. Only targets that can conflict
    # across milestones need to distinguish otherwise equivalent reservations.
    shared = {
        k
        for options in groups.values()
        for _, load in options
        for k in load.targets
        if claim_counts[k] > 1
    }

    def order(name: str) -> tuple[float, str]:
        nets = (c.expected_value - c.opportunity_cost for c, _ in groups[name])
        return -max(nets, default=0.0), name

    states = {_Load(): _Score()}
    optimal = True
    for name in sorted(groups, key=order):
        options = [
            (c, _Load(load.units, load.targets & shared, load.with_parents & shared))
            for c, load in groups[name]
        ]
        expanded = states.copy()  # Skipping is always feasible.
        for prior, score in states.items():
            for choice, load in options:
                combined = prior.plus(load, resources)
                if combined is None:
                    continue
                candidate = score.plus(choice)
                if combined not in expanded or candidate.rank() < expanded[combined].rank():
                    expanded[combined] = candidate
        if len(expanded) > _WIDTH:
            optimal = False
            ranked = sorted(expanded, key=lambda k: expanded[k].rank())
            leaders = {}
            for load in ranked:
                score = expanded[load]
                leaders.setdefault(len(score.choices) + score.alternates, load)
            kept = list(dict.fromkeys([*leaders.values(), *ranked]))[:_WIDTH]
            expanded = {k: expanded[k] for k in kept}
        states = expanded
    load = min(states, key=lambda k: states[k].rank())
    best = states[load]
    return Plan(best.choices, dict(load.units), best.net, optimal)
