"""Contribution allocation (aporte): compute, save, report, latest recommendation."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .. import allocation, report

AllocationError = allocation.AllocationError
ReportError = report.ReportError
BUY_KINDS = ("buy", "class_value")


@dataclass(frozen=True)
class Computed:
    plan: allocation.Plan
    cfg: allocation.AllocConfig

    def lines(self, *kinds: str) -> list[allocation.Line]:
        return [ln for ln in self.plan.lines if ln.kind in kinds]

    @property
    def bought_cents(self) -> int:
        return sum(ln.amount_cents for ln in self.lines(*BUY_KINDS))

    @property
    def reserve_cents(self) -> int:
        return sum(ln.amount_cents for ln in self.lines("reserve"))

    @property
    def leftover_cents(self) -> int:
        return sum(ln.amount_cents for ln in self.lines("leftover"))

    @property
    def has_approx(self) -> bool:
        return any(d.asset.approx for d in self.plan.decisions)

    @property
    def empty(self) -> bool:
        """No asset with a position or flagged as candidate."""
        return not self.plan.decisions


def compute(conn: sqlite3.Connection, value_text: str, today: date | None = None,
            config_path: Path | None = None) -> Computed:
    """Parse the Brazilian-format amount and run the allocation. Raises AllocationError (pt-BR)."""
    cents = allocation.parse_brl(value_text)
    cfg = allocation.load_config(config_path)
    return Computed(allocation.run(conn, cents, cfg, today), cfg)


def save(conn: sqlite3.Connection, computed: Computed) -> int:
    """Append the recommendation (with its report snapshot) to the history; returns its id."""
    return allocation.save(conn, computed.plan, computed.cfg.config_hash,
                           snapshot=report.build_snapshot(conn, computed.plan, computed.cfg))


def write_report(conn: sqlite3.Connection, rec_id: int, out_dir: Path | None = None) -> tuple[Path, Path]:
    """Write the Markdown and HTML report of a saved recommendation. Raises ReportError (pt-BR)."""
    return report.write_report(conn, rec_id, out_dir)


@dataclass(frozen=True)
class RecLine:
    label: str | None
    asset_class: str | None
    kind: str
    units: int | None
    amount_cents: int


@dataclass(frozen=True)
class RecSummary:
    id: int
    run_at: str
    contribution_cents: int
    lines: tuple[RecLine, ...]

    @property
    def buys(self) -> list[RecLine]:
        return [ln for ln in self.lines if ln.kind in BUY_KINDS]


def latest_recommendation(conn: sqlite3.Connection) -> RecSummary | None:
    rec = conn.execute("SELECT id, run_at, contribution_cents FROM recommendations "
                       "ORDER BY id DESC LIMIT 1").fetchone()
    if rec is None:
        return None
    lines = conn.execute(
        "SELECT COALESCE(a.ticker, a.name) AS label, l.asset_class, l.kind, l.units, l.amount_cents "
        "FROM recommendation_lines l LEFT JOIN assets a ON a.id = l.asset_id "
        "WHERE l.recommendation_id = ? ORDER BY l.id", (rec["id"],)).fetchall()
    return RecSummary(rec["id"], rec["run_at"], rec["contribution_cents"],
                      tuple(RecLine(r["label"], r["asset_class"], r["kind"], r["units"], r["amount_cents"])
                            for r in lines))
