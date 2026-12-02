"""'Primeiros passos' checklist for the dashboard: live status of each setup step."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from .. import db
from . import data_status

# step key -> page that handles it (ui/views/<page>.py); order = display order
STEPS = (
    ("portfolio", "carteira"),
    ("targets", "carteira"),
    ("data", "dados"),
    ("pdfs", "dados"),
    ("review", "revisao"),
    ("analysis", "analises"),
    ("recommendation", "aporte"),
)


@dataclass(frozen=True)
class Step:
    key: str
    page: str
    done: bool


@dataclass(frozen=True)
class Checklist:
    steps: tuple[Step, ...]

    @property
    def complete(self) -> bool:
        return all(s.done for s in self.steps)

    @property
    def done_count(self) -> int:
        return sum(s.done for s in self.steps)


def _count(conn: sqlite3.Connection, sql: str) -> int:
    return conn.execute(sql).fetchone()[0]


def checklist(conn: sqlite3.Connection, today: date | None = None) -> Checklist:
    status = data_status.status(conn, today)
    has_assets = bool(status.rows)
    done = {
        "portfolio": _count(conn, "SELECT COUNT(*) FROM positions") > 0,
        "targets": sum(db.get_targets(conn).values()) == 10000,
        "data": has_assets and status.stale_count == 0,
        # every PDF placed and read (none waiting for an asset or for extraction); none at all also counts
        "pdfs": _count(conn, "SELECT COUNT(*) FROM documents WHERE status IN "
                             "('needs_review', 'pending_extraction', 'extraction_failed')") == 0
                and _count(conn, "SELECT COUNT(*) FROM documents") > 0,
        "review": _count(conn, "SELECT COUNT(*) FROM indicators WHERE validation_status = 'needs_review'") == 0,
        "analysis": _count(conn, "SELECT COUNT(*) FROM analysis_runs") > 0,
        "recommendation": _count(conn, "SELECT COUNT(*) FROM recommendations") > 0,
    }
    return Checklist(tuple(Step(key, page, done[key]) for key, page in STEPS))
