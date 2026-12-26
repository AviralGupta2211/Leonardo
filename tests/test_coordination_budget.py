"""Synthetic meters only. No provider, clock, credentials or local accounting files."""

from dataclasses import FrozenInstanceError, asdict, replace

import pytest

from leonardo.coordination.budget import Snapshot, Window, check, parse_claude, parse_codex

OBSERVED = 1_000
DEMAND = {"five_hour": 2.5, "weekly": 1.0}
ZERO = {"five_hour": 0, "weekly": 0}
BAD_PERCENTAGES = [
    None,
    False,
    True,
    "10",
    -0.01,
    100.01,
    10**400,
    float("nan"),
    float("inf"),
    float("-inf"),
    [],
    {},
]
BAD_TIMES = [None, False, True, "1000", 1000.0, -1, float("nan"), float("inf")]


def codex():
    return {
        "rateLimitsByLimitId": {
            "codex": {
                "limitId": "codex",
                "primary": {"usedPercent": 10, "windowDurationMins": 300, "resetsAt": 12_000},
                "secondary": {"usedPercent": 20, "windowDurationMins": 10080, "resetsAt": 500_000},
            }
        }
    }


def weekly_codex():
    """Native account/rateLimits/read field names with entirely synthetic values."""
    return {
        "rateLimitsByLimitId": {
            "codex": {
                "limitId": "codex",
                "limitName": "example",
                "normalModelSlug": "example-model",
                "primary": {"usedPercent": 20, "windowDurationMins": 10080, "resetsAt": 500_000},
                "secondary": None,
                "credits": None,
                "individualLimit": None,
                "spendControlReached": False,
                "planType": "example",
                "rateLimitReachedType": None,
            }
        }
    }


def claude():
    return {
        "rate_limits": {
            "five_hour": {"used_percentage": 10, "resets_at": 12_000},
            "seven_day": {"used_percentage": 20, "resets_at": 500_000},
        }
    }


def test_native_meters_have_the_same_units_and_window_names():
    payload = codex()
    meter = payload["rateLimitsByLimitId"]["codex"]
    meter.update(limitName=None, planType="example", credits=None, rateLimitReachedType=None)
    meter["primary"], meter["secondary"] = meter["secondary"], meter["primary"]
    payload["rateLimits"] = {"primary": None}
    first = parse_codex(payload, OBSERVED)
    second = parse_claude({**claude(), "other_status_data": "discard"}, OBSERVED)

    assert first.provider == "codex"
    assert second.provider == "claude"
    assert first.observed_at == second.observed_at == OBSERVED
    expected = {"five_hour": Window(10, 12_000), "weekly": Window(20, 500_000)}
    assert first.windows == second.windows == expected
    for snapshot in (first, second):
        decision = check(snapshot, now=OBSERVED, demand=DEMAND, reserved=ZERO)
        assert decision.allowed is True
        assert decision.reason == "eligible"


def test_snapshot_is_frozen_and_independent_of_input():
    payload = claude()
    snapshot = parse_claude(payload, OBSERVED)
    payload["rate_limits"]["five_hour"]["used_percentage"] = 90
    copy = dict(snapshot.windows)
    rebuilt = Snapshot("claude", OBSERVED, copy)
    copy.clear()
    assert rebuilt.windows["five_hour"].used_percent == 10
    with pytest.raises(FrozenInstanceError):
        snapshot.provider = "codex"
    with pytest.raises(TypeError):
        snapshot.windows["weekly"] = Window(0, 500_000)
    with pytest.raises(FrozenInstanceError):
        snapshot.windows["weekly"].used_percent = 0


def test_normalized_windows_round_trip_without_the_provider_payload():
    snapshot = parse_codex(codex(), OBSERVED)
    records = {key: asdict(window) for key, window in snapshot.windows.items()}
    restored = {key: Window(**record) for key, record in records.items()}
    assert Snapshot(snapshot.provider, snapshot.observed_at, restored) == snapshot


@pytest.mark.parametrize("spend_control", [False, None])
def test_weekly_codex_needs_explicit_policy_on_parse_and_restore(spend_control):
    payload = weekly_codex()
    payload["rateLimitsByLimitId"]["codex"]["spendControlReached"] = spend_control
    with pytest.raises(ValueError):
        parse_codex(payload, OBSERVED)
    snapshot = parse_codex(payload, OBSERVED, weekly_only=True)
    assert snapshot.windows == {"weekly": Window(20, 500_000)}
    with pytest.raises(ValueError):
        Snapshot("codex", OBSERVED, snapshot.windows)
    restored = Snapshot("codex", OBSERVED, snapshot.windows, weekly_only=True)
    assert restored == snapshot
    with pytest.raises(ValueError):
        Snapshot("claude", OBSERVED, snapshot.windows, weekly_only=True)

    reserved = {"weekly": 0}
    assert check(restored, now=OBSERVED, demand={"weekly": 59.99}, reserved=reserved).allowed
    assert not check(restored, now=OBSERVED, demand={"weekly": 60}, reserved=reserved).allowed
    assert not check(restored, now=OBSERVED, demand={"weekly": 0}, reserved=reserved).allowed
    assert not check(restored, now=OBSERVED, demand=DEMAND, reserved=ZERO).allowed


@pytest.mark.parametrize("flag", [None, 0, 1, "true", [], {}])
@pytest.mark.parametrize("make_payload", [weekly_codex, codex])
def test_weekly_policy_only_accepts_booleans(flag, make_payload):
    with pytest.raises(ValueError):
        parse_codex(make_payload(), OBSERVED, weekly_only=flag)


@pytest.mark.parametrize(
    "edit",
    [
        lambda m: m.pop("secondary"),
        lambda m: m.update(secondary=False),
        lambda m: m.update(secondary={}),
        lambda m: m.update(secondary=m["primary"]),
        lambda m: m.update(primary=None),
        lambda m: m["primary"].update(windowDurationMins=300),
        lambda m: m["primary"].update(usedPercent=True),
        lambda m: m["primary"].update(resetsAt=OBSERVED),
    ],
)
def test_weekly_opt_in_never_weakens_native_window_validation(edit):
    payload = weekly_codex()
    edit(payload["rateLimitsByLimitId"]["codex"])
    with pytest.raises(ValueError):
        parse_codex(payload, OBSERVED, weekly_only=True)


@pytest.mark.parametrize("weekly_first", [False, True])
def test_weekly_opt_in_keeps_a_reported_five_hour_window(weekly_first):
    payload = codex()
    meter = payload["rateLimitsByLimitId"]["codex"]
    if weekly_first:
        meter["primary"], meter["secondary"] = meter["secondary"], meter["primary"]
    snapshot = parse_codex(payload, OBSERVED, weekly_only=True)
    assert snapshot == parse_codex(payload, OBSERVED)
    assert check(snapshot, now=OBSERVED, demand=DEMAND, reserved=ZERO).allowed
    assert not check(snapshot, now=OBSERVED, demand={"weekly": 1}, reserved={"weekly": 0}).allowed
    demand = dict(DEMAND, five_hour=70)
    assert not check(snapshot, now=OBSERVED, demand=demand, reserved=ZERO).allowed


@pytest.mark.parametrize("make_payload, flag", [(weekly_codex, True), (codex, False)])
@pytest.mark.parametrize(
    "control",
    [
        {"individualLimit": {}},
        {"individualLimit": False},
        {"individualLimit": 0},
        {"spendControlReached": True},
        {"spendControlReached": 0},
        {"spendControlReached": 0.0},
        {"spendControlReached": "false"},
    ],
)
def test_unusable_codex_controls_block_both_account_shapes(make_payload, flag, control):
    payload = make_payload()
    payload["rateLimitsByLimitId"]["codex"].update(control)
    with pytest.raises(ValueError):
        parse_codex(payload, OBSERVED, weekly_only=flag)


@pytest.mark.parametrize("parse", [parse_codex, parse_claude])
@pytest.mark.parametrize("payload", [None, False, [], {}, {"rateLimits": {"primary": {}}}])
def test_missing_native_meter_has_no_fallback(parse, payload):
    with pytest.raises(ValueError):
        parse(payload, OBSERVED)


def test_no_other_codex_limit_id_can_substitute_for_or_hide_behind_codex():
    payload = codex()
    limits = payload["rateLimitsByLimitId"]
    limits["other"] = {"primary": {"usedPercent": 100}}
    with pytest.raises(ValueError):
        parse_codex(payload, OBSERVED)
    payload["rateLimits"] = limits.pop("codex")
    with pytest.raises(ValueError):
        parse_codex(payload, OBSERVED)


@pytest.mark.parametrize(
    "edit",
    [
        lambda m: m.pop("primary"),
        lambda m: m.pop("secondary"),
        lambda m: m.update(primary=None),
        lambda m: m.update(secondary=None),
        lambda m: m.update(secondary=[]),
        lambda m: m.update(tertiary=m["primary"]),
        lambda m: m.update(limitId="other"),
        lambda m: m.update(rateLimitReachedType="exhausted"),
        lambda m: m["primary"].pop("usedPercent"),
        lambda m: m["secondary"].pop("resetsAt"),
        lambda m: m["primary"].pop("windowDurationMins"),
        lambda m: m["secondary"].update(windowDurationMins=300),
        lambda m: m["primary"].update(windowDurationMins=300.0),
        lambda m: m["primary"].update(windowDurationMins=True),
        lambda m: m["secondary"].update(windowDurationMins=1440),
    ],
)
def test_codex_rejects_partial_ambiguous_and_unsupported_limits(edit):
    payload = codex()
    edit(payload["rateLimitsByLimitId"]["codex"])
    with pytest.raises(ValueError):
        parse_codex(payload, OBSERVED)


@pytest.mark.parametrize(
    "edit",
    [
        lambda m: m.pop("five_hour"),
        lambda m: m.pop("seven_day"),
        lambda m: m.update(seven_day=None),
        lambda m: m.update(weekly=m["seven_day"]),
        lambda m: m["five_hour"].pop("used_percentage"),
        lambda m: m["seven_day"].pop("resets_at"),
        lambda m: m.update(daily=None),
        lambda m: m.update(daily={"used_percentage": 0}),
        lambda m: m.update({"": m["seven_day"]}),
        lambda m: m.update({True: m["seven_day"]}),
    ],
)
def test_claude_rejects_partial_and_ambiguous_limits(edit):
    payload = claude()
    edit(payload["rate_limits"])
    with pytest.raises(ValueError):
        parse_claude(payload, OBSERVED)


def test_extra_claude_window_is_mandatory_and_enforced():
    payload = claude()
    payload["rate_limits"]["seven_day_opus"] = {"used_percentage": 77, "resets_at": 1_200}
    snapshot = parse_claude(payload, OBSERVED)
    demand = dict(DEMAND, seven_day_opus=2)
    reserved = dict(ZERO, seven_day_opus=0)
    assert not check(snapshot, now=OBSERVED, demand=DEMAND, reserved=ZERO).allowed
    assert check(snapshot, now=OBSERVED, demand=demand, reserved=reserved).allowed
    zero_extra = dict(demand, seven_day_opus=0)
    assert not check(snapshot, now=OBSERVED, demand=zero_extra, reserved=reserved).allowed
    assert not check(snapshot, now=1_200, demand=demand, reserved=reserved).allowed
    reserved["seven_day_opus"] = 1
    assert not check(snapshot, now=OBSERVED, demand=demand, reserved=reserved).allowed


@pytest.mark.parametrize("bad", BAD_PERCENTAGES)
def test_invalid_usage_rejected_by_both_parsers(bad):
    first, second = codex(), claude()
    first["rateLimitsByLimitId"]["codex"]["secondary"]["usedPercent"] = bad
    second["rate_limits"]["five_hour"]["used_percentage"] = bad
    with pytest.raises(ValueError):
        parse_codex(first, OBSERVED)
    with pytest.raises(ValueError):
        parse_claude(second, OBSERVED)


@pytest.mark.parametrize("bad", BAD_TIMES + [OBSERVED - 1, OBSERVED])
def test_invalid_or_elapsed_reset_rejected_by_both_parsers(bad):
    first, second = codex(), claude()
    first["rateLimitsByLimitId"]["codex"]["primary"]["resetsAt"] = bad
    second["rate_limits"]["seven_day"]["resets_at"] = bad
    with pytest.raises(ValueError):
        parse_codex(first, OBSERVED)
    with pytest.raises(ValueError):
        parse_claude(second, OBSERVED)


@pytest.mark.parametrize("bad", BAD_TIMES)
def test_invalid_observation_clock_and_age(bad):
    with pytest.raises(ValueError):
        parse_codex(codex(), bad)
    with pytest.raises(ValueError):
        parse_claude(claude(), bad)
    snapshot = parse_codex(codex(), OBSERVED)
    assert not check(snapshot, now=bad, demand=DEMAND, reserved=ZERO).allowed
    assert not check(snapshot, now=OBSERVED, demand=DEMAND, reserved=ZERO, max_age=bad).allowed


def test_freshness_and_reset_boundaries():
    payload = claude()
    payload["rate_limits"]["seven_day"]["resets_at"] = 1_302
    snapshot = parse_claude(payload, OBSERVED)
    assert check(snapshot, now=1_300, demand=DEMAND, reserved=ZERO).allowed
    assert check(snapshot, now=1_301, demand=DEMAND, reserved=ZERO, max_age=301).allowed
    for now, reason in [(999, "future"), (1_301, "stale"), (1_302, "reset"), (1_303, "reset")]:
        age = 300 if now < 1_302 else 400
        decision = check(snapshot, now=now, demand=DEMAND, reserved=ZERO, max_age=age)
        assert decision.allowed is False
        assert reason in decision.reason
    assert not check(snapshot, now=OBSERVED, demand=DEMAND, reserved=ZERO, max_age=0).allowed


@pytest.mark.parametrize("name", ["weekly", "five_hour"])
@pytest.mark.parametrize(
    "used, demand, reserved, expected",
    [
        (0, 0.01, 0, True),
        (100, 1, 0, False),
        (80, 1, 0, False),
        (79.99, 0.01, 0, False),
        (70.1, 0.1, 9.8, False),  # Naive binary addition yields 79.99999999999999.
        (70.1, 0.1, 9.799, True),
        (70, 6, 5, False),
    ],
)
def test_strict_projected_cap_applies_independently(name, used, demand, reserved, expected):
    snapshot = parse_codex(codex(), OBSERVED)
    windows = {**snapshot.windows, name: Window(used, 12_000)}
    decision = check(
        replace(snapshot, windows=windows),
        now=OBSERVED,
        demand={**DEMAND, name: demand},
        reserved={**ZERO, name: reserved},
    )
    assert decision.allowed is expected
    assert bool(decision) is expected
    assert decision.reason == ("eligible" if expected else "quota threshold reached")


@pytest.mark.parametrize("name", ["weekly", "five_hour"])
@pytest.mark.parametrize("zero", [0, 0.0, -0.0])
def test_every_active_window_needs_positive_demand(name, zero):
    for snapshot in (parse_codex(codex(), OBSERVED), parse_claude(claude(), OBSERVED)):
        decision = check(snapshot, now=OBSERVED, demand={**DEMAND, name: zero}, reserved=ZERO)
        assert decision.allowed is False
        assert decision.reason == "invalid demand"


@pytest.mark.parametrize("label", ["demand", "reserved"])
@pytest.mark.parametrize(
    "bad",
    [None, [], False, {}, {"weekly": 0}, {**ZERO, "other": 1}]
    + [{**ZERO, "weekly": value} for value in BAD_PERCENTAGES],
)
def test_estimates_must_be_explicit_complete_and_finite(label, bad):
    snapshot = parse_claude(claude(), OBSERVED)
    args = {"demand": DEMAND, "reserved": ZERO, label: bad}
    decision = check(snapshot, now=OBSERVED, **args)
    assert decision.allowed is False
    assert label in decision.reason


def test_invalid_snapshot_cannot_authorize_work():
    for missing in (None, {}, claude(), False):
        assert not check(missing, now=OBSERVED, demand=DEMAND, reserved=ZERO).allowed
    snapshot = parse_claude(claude(), OBSERVED)
    with pytest.raises(ValueError):
        replace(snapshot, provider="other")
    with pytest.raises(ValueError):
        replace(snapshot, windows={"weekly": snapshot.windows["weekly"]})
    with pytest.raises(ValueError):
        replace(snapshot, windows={**snapshot.windows, "weekly": {}})
