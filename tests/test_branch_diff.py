"""Local histories built with plumbing in disposable repositories, without checking out."""

import os
import subprocess
from functools import cache

import pytest

from leonardo.coordination import branch_diff
from leonardo.coordination.branch_diff import compare


@pytest.fixture
def repo(tmp_path):
    env = {
        "PATH": os.defpath,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_ALLOW_PROTOCOL": "",
        "GIT_AUTHOR_NAME": "Fixture",
        "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
        "GIT_COMMITTER_NAME": "Fixture",
        "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    }

    def git(*args, data=b""):
        result = subprocess.run(
            ["git", "-c", f"core.hooksPath={os.devnull}", *args],
            cwd=tmp_path,
            env=env,
            input=data,
            capture_output=True,
            check=True,
            timeout=10,
        )
        return result.stdout.decode("ascii").strip()

    git("init", "--quiet", "--template=", "--object-format=sha1")

    @cache
    def blob(text):
        return git("hash-object", "-w", "--stdin", data=text.encode())

    def commit(files, *parents):
        git("read-tree", "--empty")
        entries = b"".join(
            f"100644 {blob(text)}\t".encode() + os.fsencode(path) + b"\0"
            for path, text in files.items()
        )
        git("update-index", "-z", "--index-info", data=entries)
        args = [arg for parent in parents for arg in ("-p", parent)]
        return git("commit-tree", git("write-tree"), *args, "-m", "fixture")

    return git, commit


def test_two_sided_changes_include_rename_endpoints_and_preserve_names(repo, tmp_path, monkeypatch):
    git, commit = repo
    old = {"docs/old name": "same", "both": "old", ".keep": "unmodified"}
    common = commit(old)
    head = commit(
        {
            "docs/new name": "same",
            "both": "left",
            ".keep": "unmodified",
            ".github/.checks/β test": "a",
            " leading and trailing ": "b",
            "-x": "c",
        },
        common,
    )
    base = commit({**old, "both": "right", "upstream": "added"}, common)
    # Leave an unrelated index, worktree, replacement and legacy graft behind.
    commit({"staged": "other"})
    (tmp_path / "both").write_text("dirty")
    git("update-ref", f"refs/replace/{head}", base)
    (tmp_path / ".git/info").mkdir(exist_ok=True)
    (tmp_path / ".git/info/grafts").write_text(head + "\n")
    git("config", "diff.renames", "true")
    git("config", "diff.external", "must-not-run")
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "absent"))
    monkeypatch.setenv("GIT_TRACE", str(tmp_path / "trace"))
    monkeypatch.setenv("PATH", str(tmp_path))
    before = {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*")}
    files = [
        " leading and trailing ",
        "-x",
        ".github/.checks/β test",
        "both",
        "docs/new name",
        "docs/old name",
    ]
    assert compare(tmp_path, head, base) == {
        "ancestor": common,
        "files": files,
        "upstream": ["both", "upstream"],
    }
    assert compare(tmp_path, common, head) == {"ancestor": common, "files": [], "upstream": files}
    assert compare(tmp_path, head, head) == {"ancestor": head, "files": [], "upstream": []}
    assert {p: p.stat().st_mtime_ns for p in tmp_path.rglob("*")} == before


def test_directory_replaces_a_file_without_opening_either_blob(repo, tmp_path):
    git, commit = repo
    base = commit({"tool": "old"})
    head = commit({"tool/.entry": "new"}, base)
    # Both trees and the complete history are present. Name-only diffs need no file data.
    for text in (b"old", b"new"):
        oid = git("hash-object", "--stdin", data=text)
        (tmp_path / ".git/objects" / oid[:2] / oid[2:]).rename(tmp_path / oid)
    assert compare(tmp_path, head, base) == {
        "ancestor": base,
        "files": ["tool", "tool/.entry"],
        "upstream": [],
    }


def test_no_arbitrary_choice_for_disjoint_or_crisscross_histories(repo, tmp_path):
    _, commit = repo
    root = commit({})
    with pytest.raises(ValueError, match="unrelated"):
        compare(tmp_path, root, commit({"other": "detached"}))
    left = commit({"left": "a"}, root)
    right = commit({"right": "b"}, root)
    with pytest.raises(ValueError, match="multiple"):
        compare(tmp_path, commit({}, left, right), commit({}, right, left))


def test_shallow_partial_and_missing_history_fail_even_with_a_visible_merge_base(repo, tmp_path):
    git, commit = repo
    oldest = commit({})
    base = commit({"base": "a"}, oldest)
    head = commit({"head": "b"}, base)
    shallow = tmp_path / ".git/shallow"
    shallow.write_text(base + "\n")
    with pytest.raises(ValueError, match="shallow"):
        compare(tmp_path, head, base)
    shallow.rename(tmp_path / "saved-shallow")
    git("config", "remote.fixture.promisor", "true")
    with pytest.raises(ValueError, match="partial"):
        compare(tmp_path, head, base)
    git("config", "--unset", "remote.fixture.promisor")
    (tmp_path / ".git/objects" / oldest[:2] / oldest[2:]).rename(tmp_path / "missing")
    with pytest.raises(ValueError, match="history"):
        compare(tmp_path, head, base)


def test_bad_endpoints_and_errors_never_echo_private_input(repo, tmp_path):
    git, commit = repo
    tip = commit({"private": "secret"})
    for bad in ("HEAD", tip[:7], "0" * 40, "-c" + "1" * 38, "F" * 40, None):
        for pair in ((tip, bad), (bad, tip)):
            with pytest.raises(ValueError, match="full revision"):
                compare(tmp_path, *pair)
    nested = tmp_path / "nested"
    nested.mkdir()
    for root, oid in [
        (tmp_path, "a" * 40),
        (tmp_path, git("write-tree")),
        (tmp_path / "private", tip),
        (nested, tip),
    ]:
        with pytest.raises(ValueError, match="unavailable") as exc:
            compare(root, tip, oid)
        assert str(tmp_path) not in str(exc.value) and oid not in str(exc.value)


def test_unsafe_or_malformed_paths_fail_closed(repo, tmp_path):
    _, commit = repo
    root = commit({})
    for path in (b"line\nbreak", b"tab\tname", b"invalid-\xff", "bad\u202ename"):
        with pytest.raises(ValueError, match="unsafe|UTF-8"):
            compare(tmp_path, commit({path: "a"}, root), root)
    for path in ("../file", "a/../b", "a/./b", "/abs", "a//b", "a\\..\\b", "C:/file", ""):
        with pytest.raises(ValueError, match="unsafe"):
            branch_diff._paths(path + "\0")
    with pytest.raises(ValueError, match="incomplete"):
        branch_diff._paths("truncated")
    for path in ("a/" * branch_diff._MAX_DEPTH + "file", "β" * branch_diff._MAX_PATH_BYTES):
        with pytest.raises(ValueError, match="limits"):
            branch_diff._paths(path + "\0")
    assert branch_diff._paths("z\0a\0a\0") == ["a", "z"]


def test_output_and_time_budgets_fail_without_a_partial_result(repo, tmp_path, monkeypatch):
    _, commit = repo
    root = commit({})
    head = commit({"a": "a", "b" * 150: "a"}, root)
    monkeypatch.setattr(branch_diff, "_MAX_PATHS", 1)
    with pytest.raises(ValueError, match="too many"):
        compare(tmp_path, root, head)
    monkeypatch.setattr(branch_diff, "_MAX_BYTES", 128)
    with pytest.raises(ValueError, match="too large"):
        compare(tmp_path, head, root)
    monkeypatch.setattr(branch_diff.selectors.DefaultSelector, "select", lambda *_: [])
    with pytest.raises(ValueError, match="timed out"):
        compare(tmp_path, head, root)
