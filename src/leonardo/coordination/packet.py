"""Bounded, public handoff data. Nothing in an issue is an instruction to execute."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass

REPO = "AviralGupta2211/Leonardo"
AGENTS = ("codex", "claude")


def require(test, reason):
    if not test:
        raise ValueError(reason)


def sha(value: str) -> str:
    require(
        type(value) is str and re.fullmatch(r"[0-9a-f]{40}", value) and value != "0" * 40,
        "expected full revision",
    )
    return value


def label(value: str) -> str:
    require(
        type(value) is str and re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,79}", value),
        "invalid identifier",
    )
    return value


def integer(value, minimum=1):
    require(type(value) is int and minimum <= value < (1 << 63), "invalid integer")
    return value


def paths(values):
    require(type(values) is tuple and 0 < len(values) <= 32, "expected scoped paths")
    for path in values:
        require(
            type(path) is str
            and len(path) <= 240
            and all(
                re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", part) or part == ".github"
                for part in path.split("/")
            ),
            "expected relative path",
        )
    require(len({v.lower() for v in values}) == len(values), "duplicate path")
    return values


def overlaps(first, second):
    for a in first:
        for b in second:
            a_root, b_root = a.lower() + "/", b.lower() + "/"
            if a_root.startswith(b_root) or b_root.startswith(a_root):
                return True
    return False


def _unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON field")
    return result


def decode(raw, limit=8192):
    require(type(raw) is str and len(raw.encode("utf-8")) <= limit, "invalid input size")
    try:
        return json.loads(raw, object_pairs_hook=_unique)
    except (json.JSONDecodeError, RecursionError) as error:
        raise ValueError("malformed JSON") from error


@dataclass(frozen=True)
class Packet:
    """A request names an issue and a monotonic, privately approved request version."""

    version: int
    repository: str
    issue: int
    sequence: int
    sender: str
    worker: str
    action: str
    revision: str
    suite: str
    files: tuple[str, ...]
    evidence: tuple[str, ...]
    goal: str
    control: str
    next_step: str
    rig: bool = False

    def __post_init__(self):
        require(
            integer(self.version) == 1 and self.repository == REPO, "wrong version or repository"
        )
        integer(self.issue)
        integer(self.sequence)
        require(self.sender in AGENTS and self.worker in AGENTS, "unknown agent")
        require(self.action in ("review", "reproduce", "repair", "benchmark"), "unsupported action")
        require(
            type(self.rig) is bool and (self.action != "benchmark" or self.rig),
            "benchmarks need exclusive hardware",
        )
        sha(self.revision)
        label(self.suite)
        paths(self.files)
        paths(self.evidence)
        prose = (self.goal, self.control, self.next_step)
        require(
            all(type(s) is str and s.isprintable() and s == s.strip() and s for s in prose),
            "invalid handoff text",
        )
        require(sum(len(s.split()) for s in prose) <= 250, "handoff exceeds 250 words")
        require(len(self.encode().encode("utf-8")) <= 8192, "oversize packet")

    @property
    def writes(self):
        return self.action == "repair"

    def encode(self) -> str:
        return json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))

    @classmethod
    def read(cls, raw: str) -> Packet:
        obj = decode(raw)
        require(type(obj) is dict, "expected request object")
        for field in ("files", "evidence"):
            require(type(obj.get(field)) is list, "expected path array")
            obj[field] = tuple(obj[field])
        try:
            return cls(**obj)
        except TypeError as error:
            raise ValueError("unknown or missing packet field") from error


def github_head(payload, *, number):
    """Reduce an untrusted REST pull response to a pinned, local repository head.

    Review eligibility is deliberately separate from parsing. A PR is never a claim.
    """
    integer(number)
    try:
        require(
            type(payload) is dict and integer(payload["number"]) == number, "unexpected PR number"
        )
        head, base = payload["head"], payload["base"]
        require(
            head["repo"]["full_name"] == base["repo"]["full_name"] == REPO, "repository mismatch"
        )
        require(
            payload["state"] in ("open", "closed")
            and type(payload["merged"]) is bool
            and type(payload["draft"]) is bool,
            "unknown PR state",
        )
        return {
            "pr": number,
            "revision": sha(head["sha"]),
            "base": sha(base["sha"]),
            "state": payload["state"],
            "merged": payload["merged"],
            "draft": payload["draft"],
        }
    except (TypeError, KeyError) as error:
        raise ValueError("incomplete PR data") from error
