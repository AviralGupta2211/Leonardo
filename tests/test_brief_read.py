"""Offline board reads. Only the gh process is replaced, including for transport errors."""

import json
import os
import subprocess
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from leonardo.coordination import brief_read
from leonardo.coordination.inbox import inbox
from leonardo.coordination.packet import REPO

HEAD, OLD, LIVE = "a" * 40, "b" * 40, "c" * 40
SOURCE = "agent/codex/176-brief.v2"
EMPTY = {"check_runs": [], "total_count": 0}
PRIVATE = "untrusted-private-marker"


def snapshot():
    def side(name, revision):
        return {"ref": name, "sha": revision, "repo": {"full_name": REPO}}

    def ref(name, revision):
        return {"ref": f"refs/heads/{name}", "object": {"type": "commit", "sha": revision}}

    pull = {
        "number": 177,
        "draft": False,
        "merged": False,
        "state": "open",
        "head": side(SOURCE, HEAD),
        "base": side("main", OLD),
        "body": PRIVATE,
        "comments_url": "https://invalid.example/ignore",
    }
    return [pull, ref(SOURCE, HEAD), ref("main", LIVE)]


def batch(count, *ids):
    rows = [{"head_sha": HEAD, "id": n, "name": PRIVATE, "status": "queued"} for n in ids]
    return {"total_count": count, "check_runs": rows}


@pytest.fixture(autouse=True)
def gh(monkeypatch):
    """A short pipe per response exercises the byte limit without running any command."""
    client = SimpleNamespace(replies=[], calls=[], status=0, kill=Mock())

    @contextmanager
    def popen(argv, *, stdin, stdout, stderr, env, shell):
        assert argv[:-1] == ["gh", "api", "--hostname", "github.com", "--method", "GET"]
        assert argv[-1].startswith(f"repos/{REPO}/")
        assert stdin == stderr == subprocess.DEVNULL and stdout == subprocess.PIPE
        assert shell is False and env["GH_PROMPT_DISABLED"] == "1"
        client.calls.append(argv[-1].removeprefix(f"repos/{REPO}/"))
        reply = client.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        raw = reply if isinstance(reply, bytes) else json.dumps(reply).encode()
        assert len(raw) <= 4096
        reader, writer = os.pipe()
        with os.fdopen(reader, "rb") as stream:
            with os.fdopen(writer, "wb") as output:
                output.write(raw)
            process = Mock(stdout=stream, kill=client.kill)
            process.poll.return_value = None

            def wait(timeout):
                assert 0 < timeout <= brief_read._SECONDS
                process.poll.return_value = client.status
                return client.status

            process.wait = wait
            yield process

    monkeypatch.setattr(brief_read.subprocess, "Popen", popen)
    return client


def test_read_all_pages_between_live_refs(gh, monkeypatch, capsys):
    monkeypatch.setattr(brief_read, "_PAGE", 2)
    first, last = snapshot(), snapshot()
    last[0]["title"] = "edited during read"
    checks = [batch(3, 1, 2), batch(3, 3)]
    rows = [
        {
            "id": n,
            "issue_url": f"https://api.github.com/repos/{REPO}/issues/176",
            "body": PRIVATE,
            "user": {"login": "someone"},
            "extra": {"url": "https://invalid.example/ignore"},
        }
        for n in (1, 2, 3)
    ]
    pages = [rows[:2], rows[2:]]
    gh.replies = [*first, *checks, *pages, *last]
    result = brief_read.observe(177, 176)
    assert result == {
        "pull": last[0],
        "live_base": LIVE,
        "checks": checks[0]["check_runs"] + checks[1]["check_runs"],
        "comments": pages,
    }
    assert inbox(result["comments"], 176)["current"] is None
    refs = ["pulls/177", f"git/ref/heads/{SOURCE}", "git/ref/heads/main"]
    assert gh.calls == [
        *refs,
        f"commits/{HEAD}/check-runs?filter=all&per_page=2&page=1",
        f"commits/{HEAD}/check-runs?filter=all&per_page=2&page=2",
        "issues/176/comments?per_page=2&page=1",
        "issues/176/comments?per_page=2&page=2",
        *refs,
    ]
    gh.kill.assert_not_called()
    assert capsys.readouterr() == ("", "")


def test_no_issue_makes_no_comment_request(gh):
    gh.replies = [*snapshot(), EMPTY, *snapshot()]
    assert brief_read.observe(177, None) == {
        "pull": snapshot()[0],
        "live_base": LIVE,
        "checks": [],
        "comments": [],
    }
    assert len(gh.calls) == 7 and not any("issues/" in path for path in gh.calls)


def test_unmodified_comment_provenance_is_checked_by_inbox(gh):
    row = {"issue_url": "https://invalid.example/", "id": 1, "body": PRIVATE}
    gh.replies = [*snapshot(), EMPTY, [row], *snapshot()]
    pages = brief_read.observe(177, 176)["comments"]
    assert pages == [[row]]
    with pytest.raises(ValueError, match="provenance"):
        inbox(pages, 176)


@pytest.mark.parametrize("bad", [0, -1, True, 1.5, 2**63, "https://invalid.example/"])
def test_validate_both_numbers_before_any_request(gh, bad):
    for args in [(bad, None), (177, bad)]:
        with pytest.raises(ValueError):
            brief_read.observe(*args)
    assert not gh.calls


@pytest.mark.parametrize("side", ["head", "base"])
@pytest.mark.parametrize(
    "name",
    [
        None,
        "",
        "-x",
        ".git",
        "a/../b",
        "a//b",
        "a/",
        "a.lock",
        "a%2fb",
        "a#b",
        "a?b",
        "a\\b",
        "a\nb",
        "{owner}",
        "x" * 256,
    ],
)
def test_validate_both_branches_before_ref_requests(gh, side, name):
    pull = snapshot()[0]
    pull[side]["ref"] = name
    gh.replies = [pull]
    with pytest.raises(ValueError, match="branch"):
        brief_read.observe(177, None)
    assert gh.calls == ["pulls/177"]


@pytest.mark.parametrize("side", ["head", "base"])
@pytest.mark.parametrize("late", [False, True])
def test_foreign_repository_before_or_after_is_rejected(gh, side, late):
    pull = snapshot()[0]
    pull[side]["repo"]["full_name"] = PRIVATE
    gh.replies = [*snapshot(), EMPTY, pull] if late else [pull]
    with pytest.raises(ValueError, match="repository mismatch"):
        brief_read.observe(177, None)


@pytest.mark.parametrize("field", ["number", "sha", "type", "ref"])
def test_bad_pull_or_git_object(gh, field):
    gh.replies = snapshot()
    if field == "number":
        gh.replies[0]["number"] += 1
    elif field == "ref":
        gh.replies[2]["ref"] = "refs/tags/main"
    else:
        gh.replies[2]["object"][field] = "tag"
    with pytest.raises(ValueError):
        brief_read.observe(177, None)


@pytest.mark.parametrize(
    "case", ["initial mismatch", "late mismatch", "new head", "live base", "head", "base", "draft"]
)
def test_drift_requires_retry_even_if_sha_or_pr_looks_stable(gh, case):
    before, after = snapshot(), snapshot()
    if case == "initial mismatch":
        before[1]["object"]["sha"] = OLD
    elif case == "late mismatch":
        after[1]["object"]["sha"] = OLD
    elif case == "new head":
        after[0]["head"]["sha"] = after[1]["object"]["sha"] = OLD
    elif case == "live base":
        after[2]["object"]["sha"] = OLD
    elif case == "draft":
        after[0]["draft"] = True
    else:
        after[0][case]["ref"] = "renamed"
        after[1 if case == "head" else 2]["ref"] = "refs/heads/renamed"
    gh.replies = [*before, EMPTY, *after]
    with pytest.raises(ValueError, match="retry"):
        brief_read.observe(177, None)


@pytest.mark.parametrize(
    "replies",
    [
        [{}],
        [batch(True, 1)],
        [batch(0, 1)],
        [batch(2, 1)],
        [batch(3, 1, 2), batch(3)],
        [batch(3, 1, 2), batch(4, 3, 4)],
        [batch(3, 1, 2), batch(3, 1)],
        [batch(5, 1, 2)],
        [{"total_count": 1, "check_runs": [{"id": 1, "head_sha": OLD}]}],
    ],
)
def test_cannot_silently_drop_checks_or_mix_heads(gh, monkeypatch, replies):
    monkeypatch.setattr(brief_read, "_PAGE", 2)
    monkeypatch.setattr(brief_read, "_MAX_PAGES", 2)
    gh.replies = [*snapshot(), *replies]
    with pytest.raises(ValueError):
        brief_read.observe(177, None)


def test_exact_page_of_checks_has_count_but_comments_need_an_end(gh, monkeypatch):
    monkeypatch.setattr(brief_read, "_PAGE", 2)
    monkeypatch.setattr(brief_read, "_MAX_PAGES", 2)
    full = [{"id": 1}, {"id": 2}]
    gh.replies = [*snapshot(), batch(4, 1, 2), batch(4, 3, 4), full, [], *snapshot()]
    result = brief_read.observe(177, 176)
    assert len(result["checks"]) == 4 and result["comments"] == [full]
    gh.replies = [*snapshot(), EMPTY, full, full]
    with pytest.raises(ValueError, match="truncated"):
        brief_read.observe(177, 176)


@pytest.mark.parametrize("bad", [None, {"message": PRIVATE}, [PRIVATE], [None]])
def test_comments_require_an_array_of_objects(gh, bad):
    gh.replies = [*snapshot(), EMPTY, bad]
    with pytest.raises(ValueError, match="comments"):
        brief_read.observe(177, 176)


@pytest.mark.parametrize(
    "bad", [b'"number": 177', b'"n": NaN', b'"n": 1e999', b'"n": "\xff"', b'"n": ']
)
def test_bad_json_even_in_unused_fields(gh, bad, capsys):
    gh.replies = [json.dumps(snapshot()[0]).encode()[:-1] + b"," + bad + b"}"]
    with pytest.raises(ValueError, match="JSON") as exc:
        brief_read.observe(177, None)
    assert PRIVATE not in str(exc.value)
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize(
    "failure",
    [
        OSError(PRIVATE),
        subprocess.TimeoutExpired(PRIVATE, 60, output=PRIVATE),
        subprocess.CalledProcessError(1, PRIVATE, stderr=PRIVATE),
        PRIVATE.encode(),
    ],
)
def test_transport_failures_never_expose_details(gh, failure, capsys):
    gh.status = 1
    gh.replies = [failure]
    with pytest.raises(ValueError, match="retry") as exc:
        brief_read.observe(177, None)
    assert PRIVATE not in str(exc.value)
    assert capsys.readouterr() == ("", "")


def test_byte_budget_is_shared_and_interrupts_a_read(gh, monkeypatch):
    gh.replies = snapshot()
    monkeypatch.setattr(brief_read, "_MAX_BYTES", len(json.dumps(gh.replies[0]).encode()) + 1)
    with pytest.raises(ValueError, match="too large"):
        brief_read.observe(177, None)
    assert len(gh.calls) == 2
    gh.kill.assert_called_once_with()


def test_deadline_interrupts_a_stalled_pipe(gh, monkeypatch):
    gh.replies = snapshot()
    selector = Mock()
    selector.select.return_value = []
    monkeypatch.setattr(brief_read.selectors, "DefaultSelector", lambda: nullcontext(selector))
    with pytest.raises(ValueError, match="timed out"):
        brief_read.observe(177, None)
    gh.kill.assert_called_once_with()
