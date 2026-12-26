"""Read GitHub's paginated issue comments as untrusted data, never as authorization."""

from dataclasses import asdict

from .packet import REPO, Packet, integer, require


def inbox(pages, issue, worker=None):
    """Project one public work item. Input is gh api --paginate --slurp output.

    Keep a single logical request at the highest version. No silent tie-breaking
    between conflicting payloads. Never echo arbitrary comments, bodies or links.
    """
    integer(issue)
    require(type(pages) is list and all(type(p) is list for p in pages), "need comment pages")
    url = f"https://api.github.com/repos/{REPO}/issues/{issue}"
    candidates = {}
    seen = {}
    ignored = 0
    for page in pages:
        for comment in page:
            require(
                type(comment) is dict and comment.get("issue_url") == url,
                "comment provenance mismatch",
            )
            identifier = integer(comment.get("id"))
            body = comment.get("body")
            require(type(body) is str, "missing comment body")
            user = comment.get("user")
            record = (body, user.get("login") if type(user) is dict else None)
            if identifier in seen:
                require(seen[identifier] == record, "inconsistent comment replay")
                continue
            seen[identifier] = record
            header, _, payload = body.partition("\n")
            if header.rstrip("\r") != "HANDOFF v1":
                continue
            if type(user) is not dict or user.get("login") != REPO.split("/")[0]:
                ignored += 1
                continue
            packet = Packet.read(payload)
            require(packet.issue == issue, "wrong task in packet")
            previous = candidates.get(packet.sequence)
            if previous:
                require(previous[1] == packet, "conflicting requests")
            if not previous or identifier < previous[0]:
                candidates[packet.sequence] = identifier, packet
    current = None
    if candidates:
        identifier, packet = candidates[max(candidates)]
        if worker is None or worker == packet.worker:
            current = {"comment": identifier, "request": asdict(packet)}
    return {"authorized": False, "ignored_senders": ignored, "current": current}
