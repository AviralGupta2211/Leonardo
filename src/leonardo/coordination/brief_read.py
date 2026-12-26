"""One bounded observation of the public board using the operator's installed gh."""

import json
import os
import re
import selectors
import subprocess
import time

from .packet import REPO, decode, github_head, integer, require, sha

_MAX_BYTES = 16 << 20
_SECONDS = 60
_PAGE = 100
_MAX_PAGES = 10
_MOVED = "GitHub pull or branch changed, retry the observation"
_INCOMPLETE = "incomplete or changing GitHub check results, retry"
_TIMEOUT = "GitHub read timed out, retry"
_FAILED = "GitHub read failed, check gh access and retry"


class _Reader:
    """Share one time and byte budget across the PR, refs and all pages."""

    def __init__(self):
        self.deadline = time.monotonic() + _SECONDS
        self.remaining = _MAX_BYTES

    def _read(self, stream):
        data = bytearray()
        with selectors.DefaultSelector() as ready:
            ready.register(stream, selectors.EVENT_READ)
            while True:
                wait = self.deadline - time.monotonic()
                require(wait > 0 and ready.select(wait), _TIMEOUT)
                chunk = os.read(stream.fileno(), min(65536, self.remaining + 1))
                if not chunk:
                    return data
                self.remaining -= len(chunk)
                require(self.remaining >= 0, "GitHub observation too large")
                data.extend(chunk)

    def get(self, path):
        argv = ["gh", "api", "--hostname", "github.com", "--method", "GET", f"repos/{REPO}/{path}"]
        env = os.environ | {
            "GH_PROMPT_DISABLED": "1",
            "GH_NO_UPDATE_NOTIFIER": "1",
            "GH_FORCE_TTY": "",
            "GH_DEBUG": "",
        }
        require(time.monotonic() < self.deadline, _TIMEOUT)
        try:
            with subprocess.Popen(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=env,
                shell=False,
            ) as process:
                try:
                    data = self._read(process.stdout)
                    status = process.wait(timeout=self.deadline - time.monotonic())
                finally:
                    if process.poll() is None:
                        process.kill()
        except subprocess.TimeoutExpired:
            raise ValueError(_TIMEOUT) from None
        except (OSError, subprocess.SubprocessError):
            raise ValueError(_FAILED) from None
        require(status == 0, _FAILED)
        try:
            result = decode(data.decode("utf-8"), limit=_MAX_BYTES)
            # Python's JSON decoder also accepts non-finite numbers, including overflow.
            json.dumps(result, allow_nan=False)
            return result
        except (ValueError, RecursionError, OverflowError):
            raise ValueError("invalid GitHub JSON response") from None


def _branch(name):
    # Only literal, unreserved path components. No gh placeholders or URL escapes.
    require(
        type(name) is str
        and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._/-]{0,254}", name)
        and ".." not in name
        and all(
            p and not p.startswith(".") and not p.endswith((".", ".lock")) for p in name.split("/")
        ),
        "invalid GitHub branch name",
    )
    return name


def _tip(get, name):
    ref = get(f"git/ref/heads/{name}")
    require(type(ref) is dict and ref.get("ref") == f"refs/heads/{name}", _MOVED)
    obj = ref.get("object")
    require(type(obj) is dict and obj.get("type") == "commit", "invalid GitHub branch tip")
    return sha(obj.get("sha"))


def _snapshot(get, pr):
    pull = get(f"pulls/{pr}")
    pins = github_head(pull, number=pr)
    source, target = (_branch(pull[side].get("ref")) for side in ("head", "base"))
    require(_tip(get, source) == pins["revision"], _MOVED)
    # The PR's recorded base may lag behind the actual target branch.
    return pull, _tip(get, target), (pins, source, target)


def _checks(get, head):
    rows, seen, total = [], set(), None
    for page in range(1, _MAX_PAGES + 1):
        data = get(f"commits/{head}/check-runs?filter=all&per_page={_PAGE}&page={page}")
        require(type(data) is dict, _INCOMPLETE)
        count = integer(data.get("total_count"), 0)
        require(count <= _PAGE * _MAX_PAGES, "too many GitHub check runs")
        require(total is None or count == total, _INCOMPLETE)
        total = count
        batch = data.get("check_runs")
        require(type(batch) is list and len(batch) == min(_PAGE, total - len(rows)), _INCOMPLETE)
        for row in batch:
            require(type(row) is dict and row.get("head_sha") == head, _INCOMPLETE)
            identifier = integer(row.get("id"))
            require(identifier not in seen, _INCOMPLETE)
            seen.add(identifier)
        rows.extend(batch)
        if len(rows) == total:
            return rows
    raise ValueError(_INCOMPLETE)


def _comments(get, issue):
    pages = []
    for page in range(1, _MAX_PAGES + 1):
        rows = get(f"issues/{issue}/comments?per_page={_PAGE}&page={page}")
        require(
            type(rows) is list and len(rows) <= _PAGE and all(type(r) is dict for r in rows),
            "invalid GitHub comments",
        )
        if rows or not pages:
            pages.append(rows)
        if len(rows) < _PAGE:
            return pages
    raise ValueError("GitHub comments may be truncated")


def observe(pr: int, issue: int | None) -> dict:
    """Read a stable PR and live target. Leave comment provenance and content to inbox."""
    integer(pr)
    if issue is not None:
        integer(issue)
    get = _Reader().get
    pull, base, before = _snapshot(get, pr)
    checks = _checks(get, pull["head"]["sha"])
    comments = [] if issue is None else _comments(get, issue)
    pull, live_base, after = _snapshot(get, pr)
    require(before == after and base == live_base, _MOVED)
    return {"pull": pull, "live_base": live_base, "checks": checks, "comments": comments}
