import io
import json
import time
from dataclasses import replace
from pathlib import Path

import pytest

from leonardo.cli import parser
from leonardo.coordination.inbox import inbox
from leonardo.coordination.packet import REPO, Packet

PATH = Path(__file__).resolve().parents[1] / "evidence/156-handoff/request.json"
REQUEST = Packet.read(PATH.read_text())


def comment(number, packet=REQUEST):
    return {
        "id": number,
        "user": {"login": REPO.split("/")[0]},
        "body": f"HANDOFF v1\r\n{packet.encode()}",
        "issue_url": f"https://api.github.com/repos/{REPO}/issues/{packet.issue}",
    }


def test_handoff_demotes_late_and_foreign_comments():
    latest = replace(REQUEST, sequence=2, worker="codex")
    foreign = dict(comment(22, replace(REQUEST, sequence=3)), user={"login": "anyone"})
    pages = [
        [comment(20, latest)],
        [comment(18), comment(20, latest), comment(21, latest), foreign],
    ]
    result = inbox(pages, REQUEST.issue, "codex")
    assert result["current"]["comment"] == 20
    assert result["ignored_senders"] == 1 and result["authorized"] is False
    assert inbox(pages, REQUEST.issue, "claude")["current"] is None


def test_inbox_rejects_ambiguity():
    a = comment(3)
    for b in (
        dict(a, body="edited"),
        dict(a, issue_url="somewhere else"),
        comment(6, replace(REQUEST, suite="other")),
        dict(comment(4), body="HANDOFF v1\n{}"),
    ):
        with pytest.raises(ValueError):
            inbox([[a, b]], REQUEST.issue)


def cli(monkeypatch, capsys, *args, payload=None, expected=0):
    if payload is not None:
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
    opts = parser().parse_args(["coordinate", *args])
    assert opts.func(opts) == expected
    return json.loads(capsys.readouterr().out)


def test_cli_inspect_replay_and_inbox(monkeypatch, capsys):
    assert not cli(monkeypatch, capsys, "inspect", str(PATH))["authorized"]
    assert cli(monkeypatch, capsys, "replay", str(PATH))["model_launches"] == 0
    result = cli(monkeypatch, capsys, "inbox", str(REQUEST.issue), payload=[[comment(8)]])
    assert result["current"]["request"]["revision"] == REQUEST.revision
    assert not result["authorized"]


def test_head_mismatch_is_nonzero(monkeypatch, capsys):
    ref = {"repo": {"full_name": REPO}, "sha": REQUEST.revision}
    pr = {
        "number": 153,
        "merged": True,
        "draft": False,
        "state": "closed",
        "base": ref,
        "head": ref,
    }
    result = cli(monkeypatch, capsys, "head", "153", "6" * 40, payload=pr, expected=1)
    assert not result["authorized"] and not result["matches"]


def test_meter_redacts_account_and_only_reads_stdin(monkeypatch, capsys):
    now = int(time.time())
    window = {"used_percentage": 24, "resets_at": now + 900}
    status = {
        "rate_limits": {"five_hour": window, "seven_day": window},
        "session_id": "never echoed",
        "cwd": "/private/local",
    }
    result = cli(monkeypatch, capsys, "meter", "claude", "--observed-at", str(now), payload=status)
    assert result == {
        "provider": "claude",
        "windows": 2,
        "meter": "recognized",
        "authorized": False,
    }
    for t in (now + 500, now - 500):
        with pytest.raises(ValueError, match="hold worker"):
            cli(monkeypatch, capsys, "meter", "claude", "--observed-at", str(t), payload=status)
    window["used_percentage"] = 80
    with pytest.raises(ValueError, match="hold worker"):
        cli(monkeypatch, capsys, "meter", "claude", "--observed-at", str(now), payload=status)


def test_inbox_never_chooses_sender_based_on_page_order():
    one = comment(1)
    other = dict(one, user={"login": "untrusted"})
    for a, b in [(one, other), (other, one)]:
        with pytest.raises(ValueError, match="inconsistent"):
            inbox([[a], [b]], REQUEST.issue)
