"""A compact read-only view of one task, its proposed change, and the live target."""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from hashlib import sha256

from .inbox import inbox
from .packet import REPO, github_head, integer, require, sha

_MARKER = re.compile(r"^RESULT\r?\nagent: (codex|claude)\r?\ncommit: ([a-f0-9]{40})(?=\r?\n|\Z)")
_TERMINAL = {
    "success",
    "failure",
    "neutral",
    "cancelled",
    "skipped",
    "timed_out",
    "action_required",
    "stale",
    "startup_failure",
}
_OPEN = {"queued", "pending", "requested", "waiting", "in_progress"}


def _stamp(value):
    return sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def _checks(entries, head):
    require(type(entries) is list, "expected check results")
    checks = {}
    for row in entries:
        require(type(row) is dict and row.get("head_sha") == head, "different CI revision")
        item = integer(row.get("id"))
        status, result = row.get("status"), row.get("conclusion")
        require(
            (status == "completed" and result in _TERMINAL) or (status in _OPEN and result is None),
            "ambiguous CI observation",
        )
        fingerprint = _stamp([status, result, row.get("name"), row.get("app", {}).get("id")])
        value = (result or "pending", fingerprint)
        require(checks.setdefault(item, value) == value, "conflicting check delivery")
    counts = Counter(value[0] for value in checks.values())
    return dict(counts), checks


def _task(issue, pages, head):
    if issue is None:
        require(pages == [], "unexpected messages")
        return None, None
    current = inbox(pages, issue)["current"]
    data = {"issue": issue, "handoff": None, "result_note": None}
    if current:
        packet = current["request"]
        data["handoff"] = {k: packet[k] for k in ("worker", "action", "sequence", "revision")}
        data["handoff"].update(comment=current["comment"], matches_head=packet["revision"] == head)
    events = {}
    for page in pages:
        for comment in page:
            user = comment.get("user")
            if type(user) is not dict or user.get("login") != REPO.split("/")[0]:
                continue
            n = comment["id"]
            body = comment["body"]
            events[n] = _stamp(body)
            match = _MARKER.match(body)
            if (
                match
                and sum(line.startswith("commit:") for line in body.splitlines()) == 1
                and n > (data["result_note"] or {}).get("comment", 0)
            ):
                agent, commit = match.groups()
                data["result_note"] = {"agent": agent, "comment": n, "matches_head": commit == head}
    if events:
        data["latest_owner_comment"] = max(events)
    return data, events


def _key(path):
    # Case and canonical-equivalence collisions matter on common macOS volumes.
    return unicodedata.normalize("NFC", path).casefold()


def _paths(paths):
    require(
        type(paths) is list
        and all(
            type(p) is str and p.isprintable() and p and not set(p.split("/")) & {".", "..", ""}
            for p in paths
        )
        and paths == sorted(set(paths)),
        "invalid changed files",
    )
    return paths


def _overlap(files, upstream):
    """Include directory-to-file changes. Do not infer a textual conflict from overlap."""
    direct = {_key(p) for p in upstream}
    prefixes = {p[:i] for p in direct for i, c in enumerate(p) if c == "/"}
    found = []
    for name in files:
        key = _key(name)
        if (
            key in direct
            or key in prefixes
            or any(key[:i] in direct for i, c in enumerate(key) if c == "/")
        ):
            found.append(name)
    return found


def _sample(paths):
    # Show only conventional repository paths. The counts and digest include every path.
    visible = [p for p in paths if re.fullmatch(r"[A-Za-z0-9._/-]{1,100}", p)]
    return {"count": len(paths), "examples": visible[:3]}


def _context(reviewed, review_base, seen):
    require((reviewed is None) == (review_base is None), "supply both prior pins")
    if seen is not None:
        require(type(seen) is str and re.fullmatch("[a-f0-9]{64}", seen), "invalid prior digest")
    return None if reviewed is None else (sha(reviewed), sha(review_base))


def summarize(pr, issue, observation, change, *, reviewed=None, review_base=None, seen=None):
    """A digest suppresses repeated display only. Never infer a review from a comment."""
    try:
        head = github_head(observation["pull"], number=pr)
        revision = head["revision"]
        live = sha(observation["live_base"])
        ancestor = sha(change["ancestor"])
        files, upstream = (_paths(change[k]) for k in ("files", "upstream"))
        pins = _context(reviewed, review_base, seen)
        require(not head["merged"] or head["state"] == "closed", "contradictory pull state")
        target = observation["pull"]["base"]["ref"]
        source = observation["pull"]["head"]["ref"]
        require(
            all(type(x) is str and x and x.isprintable() for x in (target, source)),
            "missing branch names",
        )
        counts, checks = _checks(observation["checks"], revision)
        task, events = _task(issue, observation["comments"], revision)
    except (KeyError, TypeError, AttributeError, OverflowError, RecursionError) as exc:
        raise ValueError("incomplete branch observation") from exc
    overlap = _overlap(files, upstream)
    reasons = []
    if head["state"] != "open":
        reasons.append("closed")
    if head["draft"]:
        reasons.append("draft")
    if head["base"] != live:
        reasons.append("reported base differs from live target")
    if ancestor != live:
        reasons.append("test with current target")
    if overlap:
        reasons.append("inspect shared files")
    if pins and pins != (revision, live):
        reasons.append("prior revision pair changed")
    if not counts or set(counts) != {"success"}:
        reasons.append("missing, pending or unsuccessful checks")
    if task and task["handoff"] and not task["handoff"]["matches_head"]:
        reasons.append("handoff for different revision")
    if task and task["result_note"] and not task["result_note"]["matches_head"]:
        reasons.append("result for different revision")
    report = {
        "schema": "agent-brief/1",
        "pr": pr,
        "head": revision,
        "live_base": live,
        "state": head["state"],
        "merged": head["merged"],
        "draft": head["draft"],
        "observed_checks": counts,
        "changed": len(files),
        "upstream": len(upstream),
        "shared": _sample(overlap),
        "task": task,
        "attention": reasons,
        "prior_pins_match": None if pins is None else pins == (revision, live),
        "authorized": False,
    }
    stamp = _stamp([report, head, source, target, pins, checks, events, ancestor, files, upstream])
    if stamp == seen:
        return {"pr": pr, "unchanged": True, "authorized": False}
    return {**report, "snapshot": stamp}


def run(args):
    from .branch_diff import compare
    from .brief_read import observe

    _context(args.reviewed, args.review_base, args.seen)
    observation = observe(args.pr, args.issue)
    head = github_head(observation["pull"], number=args.pr)
    change = compare(args.root, head["revision"], sha(observation["live_base"]))
    result = summarize(
        args.pr,
        args.issue,
        observation,
        change,
        reviewed=args.reviewed,
        review_base=args.review_base,
        seen=args.seen,
    )
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0
