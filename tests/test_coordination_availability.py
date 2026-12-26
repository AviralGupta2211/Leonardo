"""Local exchange on synthetic readings. No real account data or model calls."""

import io
import json
import stat
from types import SimpleNamespace

import pytest

from leonardo.coordination import availability as app

NOW = 1700000000
CODEX = {
    "rateLimitsByLimitId": {
        "codex": {
            "primary": {"windowDurationMins": 10080, "usedPercent": 33, "resetsAt": NOW + 900},
            "secondary": None,
            "planType": "private-plan",
        }
    }
}
CLAUDE = {
    "rate_limits": {
        "five_hour": {"used_percentage": 29, "resets_at": NOW + 60},
        "seven_day": {"used_percentage": 40, "resets_at": NOW + 700},
        "private_model": {"used_percentage": 80, "resets_at": NOW + 90},
    },
    "transcript_path": "private-path",
}
C = ["record", "codex", "--observed-at", str(NOW), "--weekly-only"]
A = ["record", "claude", "--observed-at", str(NOW)]


@pytest.fixture
def exchange(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(app.time, "time", lambda: NOW)

    def run(*args, value=None, fail=False):
        raw = value if isinstance(value, bytes) else json.dumps(value).encode()
        monkeypatch.setattr(app.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(raw)))
        assert app.main(args) == (2 if fail else 0)
        out, err = capsys.readouterr()
        assert "private" not in (out + err).lower().replace("private meter", "")
        if fail:
            assert not out and "Hold work" in err
            return
        result = json.loads(out)
        assert not err and result["authorized"] is False
        if "--private" not in args:
            for key in ("codex", "claude"):
                assert set(result[key]) == {"status"}
        return result

    return tmp_path / ".leonardo-availability", run


def test_private_readings_are_minimal_and_additional_limits_hold(exchange):
    root, run = exchange
    assert run("show")["claude"] == {"status": "unknown"}
    assert run(*C, value=CODEX)["codex"] == {"status": "reported"}
    assert run(*A, value=CLAUDE)["claude"] == {"status": "hold"}
    report = run("show", "--private")
    assert report["codex"]["windows"]["weekly"]["remaining_percent"] == 67
    assert report["claude"]["windows"]["five_hour"]["remaining_percent"] == 71
    assert report["claude"]["windows"]["weekly"]["resets_at"] == NOW + 700
    assert report["claude"]["windows"]["additional_1"]["remaining_percent"] == 20
    assert stat.S_IMODE(root.stat().st_mode) == 0o700
    assert {p.name for p in root.iterdir()} == {"codex", "claude"}
    for path in root.iterdir():
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert "private" not in path.read_text()


def test_expired_or_reset_readings_have_no_numbers(exchange, monkeypatch):
    _, run = exchange
    run(*C, value=CODEX)
    run(*A, value=CLAUDE)
    monkeypatch.setattr(app.time, "time", lambda: NOW + 60)
    assert run("show", "--private")["claude"] == {"status": "unknown"}
    monkeypatch.setattr(app.time, "time", lambda: NOW + 301)
    assert run("show", "--private")["codex"] == {"status": "unknown"}


def test_require_real_windows_and_drop_unusable_refresh(exchange):
    _, run = exchange
    run(*C[:-1], value=CODEX, fail=True)
    (exchange[0] / "codex").unlink()
    run(*A, "--weekly-only", value=CLAUDE, fail=True)
    (exchange[0] / "claude").unlink()
    run(*A[:-1], str(NOW + 1), value=CLAUDE, fail=True)
    run(*A[:-1], str(NOW - 301), value=CLAUDE, fail=True)
    run(*C, value=CODEX)
    run(*A, value=CLAUDE)
    run(*A[:-1], str(NOW - 1), value=CLAUDE, fail=True)
    assert run("show")["claude"]["status"] == "hold"
    run(*A, value=b'{"private-token":true,"private-token":false}', fail=True)
    assert run("show")["claude"]["status"] == "unknown"
    assert run("show")["codex"]["status"] == "reported"
    run(*C, value=b" " * (app.MAX_SIZE + 1), fail=True)


def test_refuse_exposed_directories_and_files(exchange):
    root, run = exchange
    run(*C, value=CODEX)
    root.chmod(0o755)
    run("show", fail=True)
    root.chmod(0o700)
    target = root / "codex"
    target.chmod(0o644)
    run("show", fail=True)
    target.chmod(0o600)
    target.write_text('["claude",0,[[100,500]]]')
    run("show", fail=True)


def test_do_not_follow_links(exchange):
    root, run = exchange
    other = root.parent / "sibling"
    other.mkdir(mode=0o700)
    root.symlink_to(other, target_is_directory=True)
    run(*C, value=CODEX, fail=True)
    assert not list(other.iterdir())
    root.unlink()
    root.mkdir(mode=0o700)
    sentinel = other / "sentinel"
    sentinel.write_text("untouched")
    (root / "codex").symlink_to(sentinel)
    run(*C, value=CODEX, fail=True)
    assert sentinel.read_text() == "untouched"


def test_conflicting_equal_time_and_replay_after_refusal(exchange, monkeypatch):
    _, run = exchange
    capped = json.loads(json.dumps(CODEX))
    meter = capped["rateLimitsByLimitId"]["codex"]
    meter["primary"]["usedPercent"] = 80
    meter["primary"]["resetsAt"] = NOW + 1
    for _ in range(2):
        assert run(*C, value=capped)["codex"]["status"] == "hold"
    run(*C, value=CODEX, fail=True)
    assert run("show")["codex"] == {"status": "unknown"}
    run(*C, value=CODEX, fail=True)
    monkeypatch.setattr(app.time, "time", lambda: NOW + 3)
    assert run(*C[:3], str(NOW + 1), C[-1], value=CODEX)["codex"]["status"] == "reported"
    meter["spendControlReached"] = True
    run(*C[:3], str(NOW + 2), C[-1], value=capped, fail=True)
    run(*C[:3], str(NOW + 1), C[-1], value=CODEX, fail=True)
    assert run("show")["codex"] == {"status": "unknown"}
    assert run(*C[:3], str(NOW + 3), C[-1], value=CODEX)["codex"]["status"] == "reported"


def test_explicit_codex_policy_survives_storage(exchange):
    root, run = exchange
    full = json.loads(json.dumps(CODEX))
    full["rateLimitsByLimitId"]["codex"]["secondary"] = {
        "windowDurationMins": 300,
        "usedPercent": 93,
        "resetsAt": NOW + 80,
    }
    assert run(*C[:-1], value=full)["codex"]["status"] == "hold"
    path = root / "codex"
    record = json.loads(path.read_text())
    assert record[2:4] == ["standard", 2]
    record[-1].pop()
    path.write_text(json.dumps(record))
    run("show", fail=True)
    record[3] = 1
    path.write_text(json.dumps(record))
    run("show", fail=True)


@pytest.mark.parametrize("extra_percent", [10, 80])
def test_unexpired_window_remains_required_after_unknown_refresh(
    exchange, monkeypatch, extra_percent
):
    _, run = exchange
    full = json.loads(json.dumps(CLAUDE))
    full["rate_limits"]["private_model"]["used_percentage"] = extra_percent
    run(*A, value=full)
    partial = json.loads(json.dumps(full))
    del partial["rate_limits"]["private_model"]
    for delta in (1, 2):
        monkeypatch.setattr(app.time, "time", lambda d=delta: NOW + d)
        run(*A[:-1], str(NOW + delta), value=partial, fail=True)
        assert run("show", "--private")["claude"] == {"status": "unknown"}
    monkeypatch.setattr(app.time, "time", lambda: NOW + 3)
    status = run(*A[:-1], str(NOW + 3), value=full)["claude"]["status"]
    assert status == ("hold" if extra_percent >= 80 else "reported")
    monkeypatch.setattr(app.time, "time", lambda: NOW + 90)
    partial["rate_limits"]["five_hour"]["resets_at"] = NOW + 200
    assert run(*A[:-1], str(NOW + 90), value=partial)["claude"]["status"] == "reported"


def test_conflicting_later_arrival_cannot_erase_a_cap(exchange, monkeypatch):
    _, run = exchange
    low = json.loads(json.dumps(CLAUDE))
    low["rate_limits"]["private_model"]["used_percentage"] = 10
    run(*A, value=low)
    run(*A, value=CLAUDE, fail=True)
    monkeypatch.setattr(app.time, "time", lambda: NOW + 1)
    run(*A[:-1], str(NOW + 1), value=low, fail=True)
    assert run("show")["claude"] == {"status": "unknown"}


def test_in_transit_reset_does_not_erase_longer_cap(exchange, monkeypatch):
    _, run = exchange
    expired = json.loads(json.dumps(CLAUDE))
    expired["rate_limits"]["private_model"] = {"used_percentage": 95, "resets_at": NOW + 600}
    monkeypatch.setattr(app.time, "time", lambda: NOW + 60)
    run(*A, value=expired, fail=True)
    fresh = json.loads(json.dumps(expired))
    fresh["rate_limits"]["five_hour"]["resets_at"] = NOW + 800
    extra = fresh["rate_limits"].pop("private_model")
    run(*A[:-1], str(NOW + 60), value=fresh, fail=True)
    assert run("show")["claude"] == {"status": "unknown"}
    fresh["rate_limits"]["private_model"] = extra
    monkeypatch.setattr(app.time, "time", lambda: NOW + 61)
    assert run(*A[:-1], str(NOW + 61), value=fresh)["claude"]["status"] == "hold"
    fresh["rate_limits"].pop("private_model")
    monkeypatch.setattr(app.time, "time", lambda: NOW + 599)
    run(*A[:-1], str(NOW + 599), value=fresh, fail=True)
    monkeypatch.setattr(app.time, "time", lambda: NOW + 600)
    assert run(*A[:-1], str(NOW + 600), value=fresh)["claude"]["status"] == "reported"


@pytest.mark.parametrize("expiry", [90, 290])
def test_alternating_incomplete_observations_keep_both_constraints(exchange, monkeypatch, expiry):
    _, run = exchange
    first = json.loads(json.dumps(CLAUDE))
    first["rate_limits"]["private_model"]["used_percentage"] = 15
    second = json.loads(json.dumps(first))
    second["rate_limits"].pop("private_model")
    second["rate_limits"]["other_model"] = {"used_percentage": 20, "resets_at": NOW + expiry}
    run(*A, value=first)
    for delta, sample in enumerate([second, first, second], 1):
        monkeypatch.setattr(app.time, "time", lambda d=delta: NOW + d)
        run(*A[:-1], str(NOW + delta), value=sample, fail=True)
        assert run("show")["claude"] == {"status": "unknown"}
    first["rate_limits"].update(second["rate_limits"])
    monkeypatch.setattr(app.time, "time", lambda: NOW + 4)
    assert run(*A[:-1], str(NOW + 4), value=first)["claude"]["status"] == "reported"


def test_names_remain_private_and_equal_expiry_cannot_mask_a_swap(exchange, monkeypatch):
    root, run = exchange
    first = json.loads(json.dumps(CLAUDE))
    first["rate_limits"]["private_model"]["used_percentage"] = 79
    first["rate_limits"]["example_b"] = {"used_percentage": 1, "resets_at": NOW + 90}
    run(*A, value=first)
    replay = {"rate_limits": dict(reversed(list(first["rate_limits"].items())))}
    run(*A, value=replay)
    replacement = json.loads(json.dumps(first))
    replacement["rate_limits"]["example_c"] = replacement["rate_limits"].pop("private_model")
    monkeypatch.setattr(app.time, "time", lambda: NOW + 1)
    run(*A[:-1], str(NOW + 1), value=replacement, fail=True)
    assert run("show", "--private")["claude"] == {"status": "unknown"}
    persisted = (root / "claude").read_text()
    assert all(key not in persisted for key in ("private_model", "example_b", "example_c"))
