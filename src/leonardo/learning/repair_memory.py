"""Versioned evidence for scalar repair parameters."""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from statistics import median_low


class RepairMemory:
    """Keep every version for audit and recall only compatible successes."""

    VERSION = "v1"

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS repair_memory (
                    id INTEGER PRIMARY KEY,
                    version TEXT NOT NULL,
                    skill TEXT NOT NULL,
                    context TEXT NOT NULL,
                    parameter REAL NOT NULL,
                    accepted INTEGER NOT NULL CHECK (accepted IN (0, 1)),
                    evidence TEXT NOT NULL,
                    seconds REAL NOT NULL CHECK (seconds >= 0),
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE (version, skill, context, evidence)
                )"""
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path)) as db, db:
            yield db

    def record(
        self,
        *,
        skill: str,
        context: str,
        parameter: float,
        accepted: bool,
        evidence: str,
        seconds: float,
    ) -> None:
        """Keep the first outcome for each piece of evidence in this scope."""
        if not all(isinstance(s, str) and s.strip() for s in (skill, context, evidence)):
            raise ValueError("Skill, context and evidence must be nonempty strings.")
        if not isinstance(accepted, bool):
            raise TypeError("accepted must be a boolean.")
        if not math.isfinite(parameter):
            raise ValueError("parameter must be finite.")
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("seconds must be finite and nonnegative.")

        with self._connect() as db:
            db.execute(
                """INSERT INTO repair_memory
                   (version, skill, context, parameter, accepted, evidence, seconds)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT (version, skill, context, evidence) DO NOTHING""",
                (
                    self.VERSION,
                    skill,
                    context,
                    float(parameter),
                    accepted,
                    evidence,
                    float(seconds),
                ),
            )

    def recall(self, skill: str, context: str) -> float | None:
        """Return the lower median so even a tie selects an observed success."""
        with self._connect() as db:
            rows = db.execute(
                """SELECT parameter FROM repair_memory
                   WHERE version = ? AND skill = ? AND context = ? AND accepted = 1""",
                (self.VERSION, skill, context),
            )
            values = [row[0] for row in rows]
        return median_low(values) if values else None

    def history(self) -> list[dict]:
        """Return all outcomes in insertion order, including failed attempts."""
        with self._connect() as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT * FROM repair_memory ORDER BY id")
            return [dict(row, accepted=bool(row["accepted"])) for row in rows]
