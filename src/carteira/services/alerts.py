"""Alerts from each asset's latest analysis."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from .. import allocation


@dataclass(frozen=True)
class AlertItem:
    label: str
    asset_class: str
    code: str
    message: str                         # pt-BR text stored by the analyst
    blocking: bool                       # excludes the asset from contributions (config/allocation.toml)


def blocking_codes() -> set[str]:
    """Alert codes that exclude an asset from contributions (empty if the config cannot be read)."""
    try:
        return set(allocation.load_config().blocking_alerts)
    except allocation.AllocationError:
        return set()


def top_alerts(conn: sqlite3.Connection, limit: int = 5) -> list[AlertItem]:
    """Alerts of the latest score of each asset with a position or flagged as candidate.

    Blocking alerts first, then by asset label.
    """
    blocking = blocking_codes()
    rows = conn.execute(
        "SELECT COALESCE(a.ticker, a.name) AS label, a.asset_class, al.code, al.message "
        "FROM assets a "
        "JOIN analysis_scores s ON s.id = (SELECT MAX(id) FROM analysis_scores WHERE asset_id = a.id) "
        "JOIN analysis_alerts al ON al.score_id = s.id "
        "WHERE a.is_candidate = 1 OR EXISTS (SELECT 1 FROM positions p WHERE p.asset_id = a.id) "
        "ORDER BY label, al.id").fetchall()
    items = [AlertItem(r["label"], r["asset_class"], r["code"], r["message"], r["code"] in blocking) for r in rows]
    items.sort(key=lambda x: not x.blocking)          # stable: keeps label order within each group
    return items[:limit]
