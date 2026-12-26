import math
from dataclasses import replace
from sys import float_info

import pytest

from leonardo.coordination.selection import (
    Attempt,
    Competition,
    Estimate,
    Milestone,
    Outcome,
    Plan,
    Resource,
    efficacy,
    select,
)

A = Attempt("a", "trace", {"cpu": 2}, ("src/a.py",))
B = Attempt("b", "sample", {"gpu": 1}, ("src/b.py",))
PAIR = Competition("a", "b", 0.2)
JOB = Milestone(
    "light", "render", "hard", 100, (A, B), "judge", {"review": 1}, competitions=(PAIR,)
)
BUDGET = {"cpu": Resource(2), "gpu": Resource(1), "review": Resource(2)}
WIN = Outcome("1", "a", "render", "hard", True, True, "judge")


def test_only_comparable_independent_attempts_learn_including_rejections():
    history = [
        WIN,
        replace(WIN, attempt_id="2", accepted=False),
        replace(WIN, attempt_id="3", accepted=False),
        replace(WIN, attempt_id="4", comparable=False),
        replace(WIN, attempt_id="5", verified_by="a"),
        replace(WIN, attempt_id="6", verified_by=None),
        replace(WIN, attempt_id="7", capability="edit"),
        replace(WIN, attempt_id="8", difficulty="easy"),
        replace(WIN, attempt_id="9", worker="c"),
    ]
    estimates = efficacy(history)
    assert len(estimates) == 4
    known = estimates["a", "render", "hard"]
    assert known == Estimate(1, 2)
    assert known.mean == pytest.approx(0.4)
    assert known.uncertainty == pytest.approx(0.2)
    assert not known.cold_start
    assert Estimate().cold_start and Estimate().mean == 0.5
    assert Estimate().uncertainty == pytest.approx(math.sqrt(1 / 12))

    solo = replace(JOB, competitions=())
    assert select([solo], BUDGET, history).choices[0].lead == "b"
    assert select([solo], BUDGET, [WIN]).choices[0].probability == pytest.approx(2 / 3)


def test_competition_credits_only_explicit_gain_and_charges_both_reviews():
    budget = dict(BUDGET, gpu=Resource(1, 4), review=Resource(2, 1))
    plan = select([JOB], budget)
    (choice,) = plan.choices
    assert (choice.lead, choice.alternate, choice.reviewer) == ("a", "b", "judge")
    assert choice.lead_estimate.cold_start and choice.alternate_estimate.cold_start
    assert choice.probability == 0.7 and choice.marginal_gain == 0.2
    assert choice.expected_value == 70 and choice.opportunity_cost == 6
    assert plan.used == {"cpu": 2, "gpu": 1, "review": 2}
    assert plan.net_value == 64 and plan.optimal


@pytest.mark.parametrize("worker, accepted, probability", [("a", True, 1.0), ("b", False, 0.75)])
def test_gain_cannot_exceed_remaining_failure_or_alternate_success(worker, accepted, probability):
    history = [replace(WIN, worker=worker, accepted=accepted, attempt_id=str(i)) for i in range(2)]
    job = replace(JOB, competitions=(replace(PAIR, marginal_gain=1),))
    (choice,) = select([job], BUDGET, history).choices
    assert not (choice.lead_estimate.cold_start and choice.alternate_estimate.cold_start)
    assert choice.marginal_gain == 0.25
    assert choice.probability == probability


@pytest.mark.parametrize(
    "job",
    [
        replace(JOB, competitions=()),
        replace(JOB, competitions=(replace(PAIR, marginal_gain=0),)),
        replace(JOB, attempts=(A, replace(B, approach="TRACE"))),
        replace(JOB, attempts=(A, replace(B, files=("./SRC//a.py",)))),
        replace(JOB, attempts=(A, replace(B, files=("src",)))),
        replace(JOB, attempts=(replace(A, claims=("rig",)), replace(B, claims=("Rig",)))),
        replace(JOB, reviewer="b"),
    ],
)
def test_no_automatic_or_conflicting_competition(job):
    plan = select([job], BUDGET)
    (choice,) = plan.choices
    assert choice.lead == "a" and choice.alternate is None
    assert choice.marginal_gain == 0 and plan.net_value == 50


def test_capacity_is_separate_and_review_is_mandatory_even_for_a_single_lead():
    assert not select([JOB], dict(BUDGET, review=Resource(0))).choices
    assert not select([replace(JOB, attempts=(A,), competitions=(), reviewer="a")], BUDGET).choices
    plan = select([JOB], dict(BUDGET, cpu=Resource(1), gpu=Resource(99)))
    assert plan.used == {"gpu": 1, "review": 1}
    assert plan.choices[0].lead == "b"
    plan = select([JOB], dict(BUDGET, review=Resource(1)))
    assert plan.used == {"cpu": 2, "review": 1}
    job = replace(JOB, review_costs={"gpu": 1, "review": 1})
    assert select([job], BUDGET).used == {"cpu": 2, "gpu": 1, "review": 1}


def test_priority_and_displaced_work_change_whether_competition_pays():
    other = replace(JOB, name="edit", value=60, attempts=(replace(B, files=()),), competitions=())
    plan = select([JOB, other], BUDGET)
    assert [(c.milestone, c.lead) for c in plan.choices] == [("light", "a"), ("edit", "b")]
    assert plan.net_value == 80
    urgent = select([other, replace(JOB, priority=2)], BUDGET)
    assert urgent.net_value == 140 and urgent.choices[0].alternate == "b"
    assert len(urgent.choices) == 1


def test_opportunity_cost_can_remove_a_pair_or_all_work():
    # Equal net returns favor a solo. A zero-net solo yields to skipping.
    assert select([JOB], dict(BUDGET, gpu=Resource(1, 20))).choices[0].alternate is None
    expensive = dict(BUDGET, review=Resource(2, 50))
    assert select([JOB], expensive) == Plan((), {}, 0, True)


def test_select_beats_largest_first_and_honors_exclusive_claims_between_milestones():
    large = replace(JOB, attempts=(A,), competitions=())
    small = replace(A, costs={"cpu": 1}, claims=("rig",))
    left = replace(large, name="left", value=60, attempts=(small,))
    right = replace(left, name="right", attempts=(replace(small, files=("src/b.py",), claims=()),))
    plan = select([large, right, left], BUDGET)
    assert [c.milestone for c in plan.choices] == ["left", "right"]
    assert plan.net_value == 60
    for conflict in (replace(small, files=("other",)), replace(small, files=("src",), claims=())):
        blocked = replace(right, attempts=(conflict,))
        assert select([large, left, blocked], BUDGET).choices[0].milestone == "light"


def test_ties_are_stable_under_input_permutation():
    solo = replace(JOB, competitions=())
    other = replace(solo, name="alpha")
    budget = dict(BUDGET, review=Resource(1))
    original = select([solo, other], budget)
    reversed_inputs = [replace(m, attempts=(B, A)) for m in (other, solo)]
    assert original == select(reversed_inputs, dict(reversed(list(budget.items()))))
    assert [(c.milestone, c.lead) for c in original.choices] == [("alpha", "a")]


def test_disjoint_files_do_not_multiply_equivalent_states():
    jobs = [
        replace(JOB, name=str(i), attempts=(replace(A, files=(f"f{i}",)),), competitions=())
        for i in range(40)
    ]
    budget = dict(BUDGET, cpu=Resource(48), review=Resource(18))
    plan = select(jobs, budget)
    assert plan == select(jobs[::-1], budget)
    assert plan.optimal
    assert len(plan.choices) == 18 and plan.used == {"cpu": 36, "review": 18}


def test_large_week_trims_deterministically_and_still_obeys_capacities():
    workers = [f"w{i:02}" for i in range(40)]
    jobs = [
        replace(JOB, name=w, attempts=(Attempt(w, "code", {w: 1}),), competitions=())
        for w in workers
    ]
    budget = {w: Resource(1) for w in workers} | {"review": Resource(18)}
    plan = select(jobs, budget)
    assert plan == select(jobs[::-1], budget)
    assert not plan.optimal
    assert [c.lead for c in plan.choices] == workers[:18]
    assert plan.used == {w: 1 for w in workers[:18]} | {"review": 18}


def test_bounded_search_leaves_space_for_valuable_solos():
    attempts = (replace(A, files=()), replace(B, files=()))
    jobs = [
        replace(
            JOB, name=str(i), value=i, attempts=attempts, competitions=(Competition("a", "b", 0.1),)
        )
        for i in range(1, 101)
    ]
    budget = {"cpu": Resource(100), "gpu": Resource(50), "review": Resource(100)}
    plan = select(jobs, budget)
    # Every slot can buy a lead worth 0.5v or a follow-up worth 0.1v. The largest
    # 100 increments are jointly feasible by splitting the solo work evenly.
    gains = [job.value * p for job in jobs for p in (0.5, 0.1)]
    assert plan.net_value == pytest.approx(sum(sorted(gains, reverse=True)[:100]))
    assert sum(c.alternate is not None for c in plan.choices) == 16


@pytest.mark.parametrize("bad", [math.inf, -math.inf, math.nan, True, "1", -1, 10**400])
def test_invalid_numbers_cannot_enter_scores_or_budgets(bad):
    for field in ("value", "priority"):
        with pytest.raises(ValueError):
            select([replace(JOB, **{field: bad})], BUDGET)
    with pytest.raises(ValueError):
        select([JOB], dict(BUDGET, cpu=Resource(bad)))
    with pytest.raises(ValueError):
        select([JOB], dict(BUDGET, cpu=Resource(2, bad)))
    with pytest.raises(ValueError):
        select([replace(JOB, competitions=(replace(PAIR, marginal_gain=bad),))], BUDGET)
    with pytest.raises(ValueError):
        select([replace(JOB, attempts=(replace(A, costs={"cpu": bad}), B))], BUDGET)


def test_nonfinite_derived_scores_fail_closed():
    with pytest.raises(ValueError):
        select([replace(JOB, value=float_info.max, priority=2)], BUDGET)
    with pytest.raises(ValueError):
        select([JOB], dict(BUDGET, cpu=Resource(2, float_info.max)))
    huge = replace(JOB, value=float_info.max, attempts=(replace(B, files=()),), competitions=())
    with pytest.raises(ValueError):
        select(
            [replace(huge, name=str(i)) for i in range(3)],
            dict(BUDGET, gpu=Resource(3), review=Resource(3)),
        )


@pytest.mark.parametrize(
    "job",
    [
        replace(JOB, name=" "),
        replace(JOB, reviewer=""),
        replace(JOB, review_costs={}),
        replace(JOB, review_costs={"review": 0}),
        replace(JOB, review_costs={"unknown": 1}),
        replace(JOB, attempts=()),
        replace(JOB, attempts=(A, A)),
        replace(JOB, attempts=(A, replace(B, costs={}))),
        replace(JOB, attempts=(A, replace(B, costs={"gpu": 0.5}))),
        replace(JOB, attempts=(A, replace(B, files=("/abs",)))),
        replace(JOB, attempts=(A, replace(B, files=("src/../a.py",)))),
        replace(JOB, attempts=(A, replace(B, approach=" "))),
        replace(JOB, competitions=(Competition("a", "a", 0.1),)),
        replace(JOB, competitions=(Competition("a", "b", 1.1),)),
        replace(JOB, competitions=(Competition("a", "missing", 0.1),)),
        replace(JOB, competitions=(PAIR, PAIR)),
    ],
)
def test_invalid_or_ambiguous_proposals_fail_even_without_capacity(job):
    with pytest.raises(ValueError):
        select([job], dict(BUDGET, review=Resource(0)))


def test_no_double_counted_milestones_or_ambiguous_evidence():
    with pytest.raises(ValueError, match="duplicate milestone"):
        select([JOB, JOB], BUDGET)
    with pytest.raises(ValueError, match="duplicate attempt_id"):
        efficacy([WIN, replace(WIN, accepted=False)])
    for bad in (replace(WIN, accepted=1), replace(WIN, comparable="yes"), replace(WIN, worker="")):
        with pytest.raises(ValueError):
            efficacy([bad])
