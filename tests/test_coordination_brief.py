"""Public branch status must not imply review, launch authority or fresh CI."""

import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest

from leonardo.cli import parser
from leonardo.coordination import branch_diff, brief_read
from leonardo.coordination.brief import summarize
from leonardo.coordination.packet import REPO, Packet

REQUEST = Packet.read(
    (Path(__file__).resolve().parents[1] / "evidence/156-handoff/request.json").read_text()
)
HEAD = REQUEST.revision
BASE = "b" * 40
OLD = "d" * 40
CHANGE = {"ancestor": BASE, "files": ["a/one", "b"], "upstream": []}
USER = REPO.split("/")[0]


def comment(n, body, login=USER):
    return {
        "user": {"login": login},
        "body": body,
        "id": n,
        "issue_url": f"https://api.github.com/repos/{REPO}/issues/157",
    }


def fixture():
    def ref(name, h):
        return {"ref": name, "repo": {"full_name": REPO}, "sha": h}

    return {
        "pull": {
            "number": 155,
            "head": ref("feature", HEAD),
            "base": ref("main", BASE),
            "merged": False,
            "draft": False,
            "state": "open",
            "body": "private text not for display",
        },
        "live_base": BASE,
        "checks": [
            {
                "id": 9,
                "name": "untrusted job",
                "status": "completed",
                "conclusion": "success",
                "head_sha": HEAD,
            }
        ],
        "comments": [[comment(22, "HANDOFF v1\n" + REQUEST.encode())]],
    }


def view(data, change=CHANGE, **args):
    return summarize(155, 157, data, change, **args)


def test_status_is_advisory_and_repeated_read_is_small():
    data = fixture()
    first = view(data, reviewed=HEAD, review_base=BASE)
    assert first["prior_pins_match"] is True and first["authorized"] is False
    assert first["attention"] == [] and first["observed_checks"] == {"success": 1}
    assert first["task"]["handoff"]["revision"] == HEAD
    assert first["task"]["handoff"]["matches_head"] is True
    saved = deepcopy(data)
    data["checks"] *= 2
    data["comments"] *= 2
    data["comments"][1].append(comment(42, "HANDOFF v1\nmalformed", "visitor"))
    assert view(data, reviewed=HEAD, review_base=BASE, seen=first["snapshot"]) == {
        "pr": 155,
        "authorized": False,
        "unchanged": True,
    }
    assert view(saved, reviewed=HEAD, review_base=BASE) == first
    assert not any(s in json.dumps(first) for s in ("untrusted job", "private text", REQUEST.goal))


def test_target_drift_does_not_disappear_behind_a_successful_check():
    data = fixture()
    data["live_base"] = OLD
    change = {
        "ancestor": BASE,
        "files": ["RÉSUMÉ/file", "a", "b", "private line/ok"],
        "upstream": ["A/x", "B", "re\u0301sume\u0301"],
    }
    result = view(data, change, reviewed=HEAD, review_base=BASE)
    assert result["shared"] == {"count": 3, "examples": ["a", "b"]}
    assert not result["prior_pins_match"]
    assert "inspect shared files" in result["attention"]
    assert "reported base differs from live target" in result["attention"]
    assert "test with current target" in result["attention"]
    assert not result["authorized"]


def test_latest_request_old_result_and_edits():
    data = fixture()
    data["comments"].append(
        [
            comment(24, f"RESULT\nagent: claude\ncommit: {OLD}\nundisclosed"),
            comment(23, "HANDOFF v1\n" + replace(REQUEST, sequence=2, revision=OLD).encode()),
        ]
    )
    result = view(data)
    assert result["prior_pins_match"] is None
    assert result["task"]["handoff"]["sequence"] == 2
    assert result["task"]["result_note"]["comment"] == 24
    assert result["task"]["result_note"]["matches_head"] is False
    assert len(result["attention"]) == 2
    assert "undisclosed" not in json.dumps(result)
    data["comments"].reverse()
    assert view(data, seen=result["snapshot"])["unchanged"]
    data["comments"][0][0]["body"] += " changed description"
    assert view(data, seen=result["snapshot"])["snapshot"] != result["snapshot"]
    data["comments"].append([comment(25, f"RESULT\nagent: codex\ncommit: {HEAD}")])
    latest = view(data)
    assert latest["task"]["result_note"]["matches_head"]
    assert not latest["authorized"]


def test_head_change_never_inherits_old_review_or_ci():
    data = fixture()
    before = view(data)
    data["pull"]["head"]["sha"] = OLD
    with pytest.raises(ValueError):
        view(data)
    data["checks"] = []
    now = view(data, reviewed=HEAD, review_base=BASE, seen=before["snapshot"])
    assert now["prior_pins_match"] is False
    assert len(now["attention"]) == 3


@pytest.mark.parametrize(
    "status", ["failure", "skipped", "neutral", "timed_out", "cancelled", None]
)
def test_changed_check_remains_visible(status):
    data = fixture()
    seen = view(data)["snapshot"]
    check = data["checks"][0]
    check.update(conclusion=status, status="in_progress" if status is None else "completed")
    report = view(data, seen=seen)
    assert report["attention"] and not report["authorized"]
    data["checks"].append(dict(check, conclusion="success", status="completed"))
    with pytest.raises(ValueError):
        view(data)


@pytest.mark.parametrize("args", [{"reviewed": HEAD}, {"review_base": BASE}, {"seen": "stale"}])
def test_missing_or_malformed_review_context(args):
    with pytest.raises(ValueError):
        view(fixture(), **args)


@pytest.mark.parametrize("path", ["/tmp", "a//b", "..", "a\nb", None, ""])
def test_incomplete_file_inventory_fails(path):
    with pytest.raises(ValueError):
        view(fixture(), dict(CHANGE, files=[path]))


def test_cli_uses_immutable_tips_and_optional_task(monkeypatch, capsys):
    data = fixture()
    data["comments"] = []
    data["live_base"] = OLD

    def observe(pr, issue):
        assert pr == 155 and issue is None
        return data

    def compare(root, head, base):
        assert root == Path(".") and head == HEAD and base == OLD
        return CHANGE

    monkeypatch.setattr(brief_read, "observe", observe)
    monkeypatch.setattr(branch_diff, "compare", compare)
    args = parser().parse_args(["coordinate", "brief", "155"])
    assert args.func(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["task"] is None and not result["authorized"] and result["attention"]


@pytest.mark.parametrize(
    "suffix", ["^", "~1", ".." + OLD, "junk", "F", " x", " · #166", "\rX", "\ncommit: " + OLD]
)
def test_invalid_result_revision_never_clears_stale_note(suffix):
    data = fixture()
    data["comments"][0] += [
        comment(23, f"RESULT\nagent: claude\ncommit: {OLD}\ntests: prior"),
        comment(24, f"RESULT\nagent: codex\ncommit: {HEAD}{suffix}\ntests: unrelated"),
    ]
    result = view(data)
    assert result["task"]["latest_owner_comment"] == 24
    assert result["task"]["result_note"]["comment"] == 23
    assert "result for different revision" in result["attention"]


@pytest.mark.parametrize("ending", ["", "\n", "\r\n", "\r\ntests: 1", "\ntests: 1"])
def test_result_requires_a_literal_commit_line(ending):
    data = fixture()
    data["comments"][0].append(comment(24, f"RESULT\r\nagent: codex\r\ncommit: {HEAD}{ending}"))
    assert view(data)["task"]["result_note"]["matches_head"]


@pytest.mark.parametrize(
    "bad",
    [
        ["--reviewed", HEAD],
        ["--review-base", HEAD],
        ["--seen", "short"],
        ["--reviewed", HEAD + "^", "--review-base", BASE],
        ["--reviewed", HEAD, "--review-base", "abc"],
    ],
)
def test_invalid_cli_flags_spend_no_requests(monkeypatch, bad):
    from leonardo.coordination.brief import run

    def forbidden(*args):
        pytest.fail("invalid flags made a GitHub request")

    monkeypatch.setattr(brief_read, "observe", forbidden)
    args = parser().parse_args(["coordinate", "brief", "155", *bad])
    with pytest.raises(ValueError):
        run(args)
