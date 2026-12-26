"""Private, single-host handoff simulator. Never executes a request.

Only a trusted supervisor may call this API. In particular, a delivery is data,
not approval. The local receipt capability is returned once, after commit.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from .budget import Snapshot
from .packet import Packet, integer, label, overlaps, paths, require, sha
from .policy import Review, Route, holds, release_holds

_SCHEMA = """
CREATE TABLE IF NOT EXISTS requests(
    issue INTEGER PRIMARY KEY, sequence INTEGER NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS deliveries(id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS attempts(
    issue INTEGER, generation INTEGER, sequence INTEGER, body TEXT NOT NULL,
    worker TEXT NOT NULL, token_hash TEXT NOT NULL, state TEXT NOT NULL,
    created INTEGER, expires INTEGER, charge TEXT, run TEXT UNIQUE, checkpoint TEXT,
    finished INTEGER, evidence TEXT, resolution TEXT, settled TEXT, review TEXT,
    PRIMARY KEY(issue,generation));
CREATE TABLE IF NOT EXISTS meters(
    worker TEXT PRIMARY KEY, observed INTEGER, windows TEXT);
CREATE TABLE IF NOT EXISTS conflicts(worker TEXT PRIMARY KEY, observed INTEGER);
CREATE TABLE IF NOT EXISTS checkpoints(
    issue INTEGER, generation INTEGER, serial INTEGER, revision TEXT, evidence TEXT,
    PRIMARY KEY(issue,generation,serial));
CREATE TABLE IF NOT EXISTS review_runs(id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS control(id INTEGER PRIMARY KEY CHECK(id=1), paused INTEGER, last_time INTEGER);
INSERT OR IGNORE INTO control VALUES (1,0,0);
"""
_ACTIVE = ("reserved", "running", "uncertain")
_LIVE = "('reserved','running','uncertain')"
_UNTIMED = object()


@dataclass(frozen=True)
class Ticket:
    issue: int
    generation: int
    worker: str
    token: str = field(repr=False)


def _digest(key):
    return hashlib.sha256(key.encode("ascii")).hexdigest()


def _reserved(db, snapshot):
    total = dict.fromkeys(snapshot.windows, 0)
    for row in db.execute(
        "SELECT charge FROM attempts WHERE worker=? AND settled IS NULL", (snapshot.provider,)
    ):
        charges = json.loads(row["charge"])
        require(charges.keys() == total.keys(), "outstanding windows changed")
        for name, points in charges.items():
            total[name] += points
    return {k: n / 100 for k, n in total.items()}


def _observe(db, snapshot):
    """No stale observations, disappearing windows or mid-window resets."""
    previous = db.execute("SELECT * FROM meters WHERE worker=?", (snapshot.provider,)).fetchone()
    current = {k: (w.used_percent, w.resets_at) for k, w in snapshot.windows.items()}
    if previous:
        observed = previous["observed"]
        require(snapshot.observed_at >= observed, "older observation")
        old = json.loads(previous["windows"])
        require(current.keys() == old.keys(), "meter coverage changed")
        for k, (used, reset) in current.items():
            before, boundary = old[k]
            if snapshot.observed_at < boundary:
                require(reset == boundary and used >= before, "inconsistent allowance")
            if snapshot.observed_at == observed:
                require((used, reset) == (before, boundary), "contradictory allowance")
    db.execute(
        "INSERT OR REPLACE INTO meters VALUES(?,?,?)",
        (snapshot.provider, snapshot.observed_at, json.dumps(current)),
    )


class Ledger:
    """Store simulated claims in a dedicated directory outside any checkout."""

    def __init__(self, directory: Path):
        directory = Path(directory).absolute()
        require(not directory.is_symlink(), "use a private directory")
        directory = directory.resolve()
        require(
            not any((p / ".git").exists() for p in (directory, *directory.parents)),
            "private state belongs outside the worktree",
        )
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = directory.stat()
        require(
            info.st_uid == os.getuid() and info.st_mode & 0o077 == 0, "need a private directory"
        )
        self.db = directory / "handoff.sqlite"
        descriptor = os.open(self.db, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            meta = os.fstat(descriptor)
            require(
                meta.st_uid == os.getuid() and meta.st_mode & 0o077 == 0 and meta.st_nlink == 1,
                "need a private database",
            )
        finally:
            os.close(descriptor)
        with self._transaction() as db:
            db.executescript(_SCHEMA)

    @contextmanager
    def _transaction(self, now=_UNTIMED, reading=None):
        db = sqlite3.connect(self.db, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("BEGIN IMMEDIATE")
            if now is not _UNTIMED:
                integer(now)
                last = db.execute("SELECT last_time FROM control").fetchone()[0]
                require(now >= last, "clock moved backwards")
                db.execute("UPDATE control SET last_time=?", (now,))
                db.execute(
                    f"UPDATE attempts SET state='uncertain' WHERE state IN {_LIVE} AND expires<=?",
                    (now,),
                )
                # A rejected late receipt must not undo the expiry that rejected it.
                # Likewise remember fresh usage even when no headroom remains.
                if reading is not None:
                    try:
                        recorded = db.execute(
                            "SELECT observed FROM conflicts WHERE worker=?", (reading.provider,)
                        ).fetchone()
                        require(
                            not recorded or reading.observed_at > recorded[0],
                            "fresh observation required",
                        )
                        _observe(db, reading)
                    except ValueError:
                        db.execute(
                            "INSERT INTO conflicts VALUES(?,?) ON CONFLICT(worker) "
                            "DO UPDATE SET observed=max(observed,excluded.observed)",
                            (reading.provider, reading.observed_at),
                        )
                        db.commit()
                        raise
                db.execute("SAVEPOINT operation")
            try:
                yield db
            except ValueError:
                if now is not _UNTIMED:
                    db.execute("ROLLBACK TO operation")
                    db.commit()
                raise
            db.commit()
        finally:
            db.close()  # rollback on error

    def pause(self, paused: bool):
        require(type(paused) is bool, "expected pause switch")
        with self._transaction() as db:
            db.execute("UPDATE control SET paused=?", (paused,))

    def intake(self, delivery: str, packet: Packet) -> bool:
        """After private approval only. Replays are no-ops. Never evict a writer."""
        label(delivery)
        body = packet.encode()
        with self._transaction() as db:
            seen = db.execute("SELECT body FROM deliveries WHERE id=?", (delivery,)).fetchone()
            if seen:
                require(seen["body"] == body, "delivery ID reused")
                return False
            db.execute("INSERT INTO deliveries VALUES(?,?)", (delivery, body))
            old = db.execute("SELECT * FROM requests WHERE issue=?", (packet.issue,)).fetchone()
            if old and packet.sequence <= old["sequence"]:
                require(
                    packet.sequence < old["sequence"] or old["body"] == body,
                    "conflicting request version",
                )
                return False
            require(
                not db.execute(
                    f"SELECT 1 FROM attempts WHERE issue=? AND state IN {_LIVE}", (packet.issue,)
                ).fetchone(),
                "reconcile current worker first",
            )
            db.execute(
                "INSERT OR REPLACE INTO requests VALUES(?,?,?)",
                (packet.issue, packet.sequence, body),
            )
            return True

    def reserve(
        self,
        packet: Packet,
        *,
        route: Route,
        snapshot: Snapshot,
        now: int,
        live_revision: str,
        claim_clear: bool,
        charge: dict[str, int],
        seconds: int,
    ) -> Ticket:
        """Charge in hundredths of a percentage point, including review and margin."""
        integer(now)
        body = packet.encode()
        observed = (
            type(snapshot) is Snapshot
            and snapshot.provider == packet.worker
            and 0 <= now - snapshot.observed_at <= 300
            and all(now < w.resets_at for w in snapshot.windows.values())
        )
        with self._transaction(now, snapshot if observed else None) as db:
            require(type(snapshot) is Snapshot, "missing allowance")
            require(claim_clear is True and sha(live_revision) == packet.revision, "recheck GitHub")
            require(integer(seconds) <= 300, "step too long")
            require(
                type(charge) is dict and all(integer(v) <= 10000 for v in charge.values()),
                "invalid charge",
            )
            require(not db.execute("SELECT paused FROM control").fetchone()[0], "paused")
            known = db.execute(
                "SELECT body FROM requests WHERE issue=?", (packet.issue,)
            ).fetchone()
            require(known and known[0] == body, "request not current")
            last = self._last(db, packet.issue)
            if last and last["sequence"] == packet.sequence:
                require(last["state"] == "stopped", "already assigned")
            for row in db.execute(f"SELECT body FROM attempts WHERE state IN {_LIVE}"):
                other = Packet.read(row["body"])
                require(not (packet.rig and other.rig), "rig occupied")
                require(
                    not (packet.writes and other.writes and overlaps(packet.files, other.files)),
                    "scope occupied",
                )
            demand = {name: value / 100 for name, value in charge.items()}
            problems = holds(
                packet, route, snapshot, now=now, demand=demand, reserved=_reserved(db, snapshot)
            )
            if problems:
                raise ValueError(", ".join(problems))
            require(
                all(now + seconds < w.resets_at for w in snapshot.windows.values()),
                "step crosses reset",
            )
            generation = last["generation"] + 1 if last else 1
            ticket = Ticket(packet.issue, generation, packet.worker, secrets.token_urlsafe(32))
            db.execute(
                "INSERT INTO attempts(issue,generation,sequence,body,worker,token_hash,"
                "state,created,expires,charge) VALUES(?,?,?,?,?,?,'reserved',?,?,?)",
                (
                    packet.issue,
                    generation,
                    packet.sequence,
                    body,
                    packet.worker,
                    _digest(ticket.token),
                    now,
                    now + seconds,
                    json.dumps(charge),
                ),
            )
        return ticket

    @staticmethod
    def _last(db, issue):
        return db.execute(
            "SELECT * FROM attempts WHERE issue=? ORDER BY generation DESC LIMIT 1",
            (integer(issue),),
        ).fetchone()

    def _authorized(self, db, ticket):
        row = self._last(db, ticket.issue)
        require(
            row
            and row["generation"] == integer(ticket.generation)
            and row["worker"] == ticket.worker
            and secrets.compare_digest(row["token_hash"], _digest(ticket.token)),
            "stale or unauthorized receipt",
        )
        return row

    def acknowledge(self, ticket: Ticket, run: str, *, now: int):
        label(run)
        with self._transaction(now) as db:
            row = self._authorized(db, ticket)
            if row["state"] == "running" and row["run"] == run:
                return False
            require(not db.execute("SELECT paused FROM control").fetchone()[0], "paused")
            require(row["state"] == "reserved", "cannot start")
            require(
                not db.execute(
                    "SELECT 1 FROM attempts WHERE run=? UNION ALL "
                    "SELECT 1 FROM review_runs WHERE id=?",
                    (run, run),
                ).fetchone(),
                "run ID reused",
            )
            db.execute(
                "UPDATE attempts SET state='running',run=? WHERE issue=? AND generation=?",
                (run, ticket.issue, ticket.generation),
            )
            return True

    def save(
        self,
        ticket: Ticket,
        run: str,
        revision: str,
        *,
        now: int,
        evidence: str | None = None,
        serial: int | None = None,
    ):
        """A final receipt attests the writer stopped. It never accepts the result."""
        sha(revision)
        label(run)
        if evidence is not None:
            paths((evidence,))
        with self._transaction(now) as db:
            row = self._authorized(db, ticket)
            require(row["run"] == run, "wrong run")
            saved = db.execute(
                "SELECT serial, revision, evidence FROM checkpoints WHERE issue=? AND generation=? "
                "ORDER BY serial DESC",
                (ticket.issue, ticket.generation),
            ).fetchall()
            if serial is not None:
                integer(serial)
            for receipt in saved:
                if receipt["revision"] == revision and receipt["evidence"] == evidence:
                    require(serial is None or serial == receipt["serial"], "conflicting receipt")
                    return False
            previous = saved[0]["serial"] if saved else 0
            if serial is None:
                serial = previous + 1
            require(serial > previous, "out-of-order checkpoint")
            if (
                row["state"] in ("submitted", "verified")
                and row["checkpoint"] == revision
                and row["evidence"] == evidence
            ):
                return False
            require(row["state"] == "running", "worker not running")
            packet = Packet.read(row["body"])
            require(packet.writes or revision == packet.revision, "read-only task changed revision")
            done = evidence is not None
            if done and saved and revision != saved[0]["revision"]:
                require(
                    not any(v["revision"] == revision for v in saved),
                    "submission predates checkpoint",
                )
            db.execute(
                "INSERT INTO checkpoints VALUES(?,?,?,?,?)",
                (ticket.issue, ticket.generation, serial, revision, evidence),
            )
            db.execute(
                "UPDATE attempts SET checkpoint=?,state=?,evidence=?,finished=? "
                "WHERE issue=? AND generation=?",
                (
                    revision,
                    "submitted" if done else "running",
                    evidence,
                    now if done else None,
                    ticket.issue,
                    ticket.generation,
                ),
            )
            return True

    def stop(self, issue: int, generation: int, *, now: int, revoked: str):
        """Trusted supervisor attests stop/revocation and retains the checkpoint and charge."""
        label(revoked)
        with self._transaction(now) as db:
            row = self._last(db, issue)
            require(
                row and row["generation"] == integer(generation) and row["state"] in _ACTIVE,
                "no matching worker",
            )
            db.execute(
                "UPDATE attempts SET state='stopped',resolution=?,finished=? "
                "WHERE issue=? AND generation=?",
                (revoked, now, issue, generation),
            )

    def settle(self, issue, generation, *, snapshot: Snapshot, now, reflected: str):
        """Only after supervisor verified this charge is reflected in a new reading."""
        label(reflected)
        with self._transaction(now) as db:
            row = db.execute(
                "SELECT * FROM attempts WHERE issue=? AND generation=?",
                (integer(issue), integer(generation)),
            ).fetchone()
            require(
                row
                and row["worker"] == snapshot.provider
                and row["finished"] is not None
                and row["settled"] is None
                and snapshot.observed_at > row["finished"]
                and 0 <= now - snapshot.observed_at <= 300
                and all(w.resets_at > now for w in snapshot.windows.values()),
                "unsettled charge needs fresh evidence",
            )
            _observe(db, snapshot)
            db.execute(
                "UPDATE attempts SET settled=? WHERE issue=? AND generation=?",
                (reflected, issue, generation),
            )

    def verify(self, issue, generation, *, now, review: Review, contributors, **proof):
        """Record an independent exact-head verdict. Release is a separate live decision."""
        with self._transaction(now) as db:
            row = self._last(db, issue)
            require(
                row and row["generation"] == integer(generation) and row["state"] == "submitted",
                "no pending submission",
            )
            packet = Packet.read(row["body"])
            current = db.execute("SELECT body FROM requests WHERE issue=?", (issue,)).fetchone()
            require(current[0] == row["body"] and review.run != row["run"], "stale or shared run")
            require(packet.worker in contributors, "missing worker identity")
            label(review.run)
            known = db.execute("SELECT * FROM attempts WHERE run=?", (review.run,)).fetchone()
            if known:
                task = Packet.read(known["body"])
                require(
                    known["worker"] == review.reviewer
                    and task.action == "review"
                    and known["state"] in ("submitted", "verified")
                    and known["checkpoint"] == review.revision
                    and known["evidence"] == review.evidence
                    and task.suite == review.suite,
                    "conflicting review identity or scope",
                )
            require(
                not db.execute("SELECT 1 FROM review_runs WHERE id=?", (review.run,)).fetchone(),
                "review already used",
            )
            problems = release_holds(
                candidate=row["checkpoint"],
                suite=packet.suite,
                contributors=contributors,
                review=review,
                **proof,
            )
            if problems:
                raise ValueError(", ".join(problems))
            db.execute("INSERT INTO review_runs VALUES(?)", (review.run,))
            db.execute(
                "UPDATE attempts SET state='verified',review=? WHERE issue=? AND generation=?",
                (
                    json.dumps(
                        {
                            "reviewer": review.reviewer,
                            "run": review.run,
                            "evidence": review.evidence,
                            "checked_at": now,
                        }
                    ),
                    issue,
                    generation,
                ),
            )

    def history(self, *, now: int):
        """Minimal private view, with expired claims fenced even after a restart."""
        with self._transaction(now) as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT issue,generation,sequence,worker,state,checkpoint,evidence,resolution,"
                    "review FROM attempts ORDER BY issue,generation"
                )
            ]
