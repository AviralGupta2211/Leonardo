"""Read the two committed path sets relative to a unique local merge base."""

import ntpath
import os
import selectors
import subprocess
import time
from functools import partial
from pathlib import Path

from .packet import require, sha

_SECONDS = 10
_MAX_BYTES = 1 << 20
_MAX_PATHS = 10_000
_MAX_PATH_BYTES = 4096
_MAX_DEPTH = 128
_TIMEOUT = "local Git comparison timed out"
_UNAVAILABLE = "local Git repository or complete history unavailable"

# Do not inherit repository redirects, config overrides, tracing sinks or credentials.
_ENV = {
    "PATH": os.defpath,
    "LC_ALL": "C",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_OPTIONAL_LOCKS": "0",
    "GIT_NO_REPLACE_OBJECTS": "1",
    "GIT_GRAFT_FILE": os.devnull,
    "GIT_NO_LAZY_FETCH": "1",
    "GIT_ALLOW_PROTOCOL": "",
    "GIT_TERMINAL_PROMPT": "0",
}
_GIT = ("git", "--no-pager", "-c", f"core.hooksPath={os.devnull}")
_DIFF = ("diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--name-only", "-z")


def _read(stream, deadline):
    """Bound stdout during collection, including when the writer stalls."""
    output = bytearray()
    with selectors.DefaultSelector() as events:
        events.register(stream, selectors.EVENT_READ)
        while True:
            remaining = deadline - time.monotonic()
            require(remaining > 0 and events.select(remaining), _TIMEOUT)
            chunk = os.read(stream.fileno(), min(65536, _MAX_BYTES + 1 - len(output)))
            if not chunk:
                return output
            output.extend(chunk)
            require(len(output) <= _MAX_BYTES, "Git output too large")


def _git(root, deadline, *args, allow_empty=False):
    command = [*_GIT, "-c", "core.fsmonitor=false", "-c", "core.commitGraph=false", *args]
    try:
        require(time.monotonic() < deadline, _TIMEOUT)
        with subprocess.Popen(
            command,
            cwd=root,
            env=_ENV,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as process:
            try:
                output = _read(process.stdout, deadline)
                status = process.wait(timeout=deadline - time.monotonic())
            finally:
                if process.poll() is None:
                    process.kill()
    except subprocess.TimeoutExpired:
        raise ValueError(_TIMEOUT) from None
    except (OSError, subprocess.SubprocessError):
        raise ValueError(_UNAVAILABLE) from None
    require(status == 0 or (allow_empty and status == 1 and not output), _UNAVAILABLE)
    try:
        return output.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("non-UTF-8 Git output") from None


def _paths(raw):
    if not raw:
        return []
    require(raw.endswith("\0"), "incomplete Git path list")
    require(raw.count("\0") <= _MAX_PATHS, "too many changed paths")
    names = set(raw[:-1].split("\0"))
    for name in names:
        # The overlap report also indexes all parent directories.
        require(
            len(name.encode("utf-8")) <= _MAX_PATH_BYTES and name.count("/") < _MAX_DEPTH,
            "Git path exceeds comparison limits",
        )
        require(
            name.isprintable()
            and "\\" not in name
            and not ntpath.splitdrive(name)[0]
            and all(part not in ("", ".", "..") for part in name.split("/")),
            "unsafe Git path",
        )
    return sorted(names)


def compare(root: Path, head: str, base: str) -> dict:
    """Compare two literal commit IDs against their unique, unreplaced common ancestor."""
    head, base = sha(head), sha(base)
    require(isinstance(root, Path), "expected a Git repository root")
    git = partial(_git, root, time.monotonic() + _SECONDS)
    # Older Git versions can ignore GIT_NO_LAZY_FETCH. Check before any object lookup.
    partial_clone = git(
        "config",
        "--name-only",
        "--get-regexp",
        r"^(extensions\.partialclone|remote\..*\.(promisor|partialclonefilter))$",
        allow_empty=True,
    )
    require(not partial_clone, "partial Git clone requires complete local history")
    # An empty prefix identifies the repository root. Reject peeled tags and abbreviations.
    info = git(
        "rev-parse",
        "--is-shallow-repository",
        "--show-prefix",
        "--revs-only",
        f"{head}^{{commit}}",
        f"{base}^{{commit}}",
        "--",
    ).splitlines()
    require(info[:1] != ["true"], "shallow Git repository requires complete history")
    require(info == ["false", "", head, base], _UNAVAILABLE)
    # A merge base can be found before Git visits a missing parent further back.
    git("rev-list", "--count", head, base, "--")
    ancestors = git("merge-base", "--all", head, base, allow_empty=True).splitlines()
    require(ancestors, "unrelated Git histories")
    require(len(ancestors) == 1, "multiple Git merge bases")
    ancestor = sha(ancestors[0])

    def paths(tip):
        raw = git(*_DIFF, "--ignore-submodules=none", f"-O{os.devnull}", ancestor, tip, "--")
        return _paths(raw)

    return {"ancestor": ancestor, "files": paths(head), "upstream": paths(base)}
