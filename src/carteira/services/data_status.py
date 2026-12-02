"""Freshness of prices and CVM reports per asset."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from .. import db


@dataclass(frozen=True)
class StatusRow:
    label: str
    asset_class: str
    last_price: str | None
    last_cvm: str | None
    price_applicable: bool
    cvm_applicable: bool
    price_stale: bool
    cvm_stale: bool
    last_indicator: str | None = None    # latest reference month (YYYY-MM) of an extracted indicator

    @property
    def stale(self) -> bool:
        return self.price_stale or self.cvm_stale


@dataclass(frozen=True)
class DataStatus:
    rows: tuple[StatusRow, ...]
    price_days: int
    cvm_days: int

    @property
    def stale_count(self) -> int:
        return sum(1 for r in self.rows if r.stale)

    @property
    def stale_labels(self) -> list[str]:
        return [r.label for r in self.rows if r.stale]


def status(conn: sqlite3.Connection, today: date | None = None, price_days: int | None = None,
           cvm_days: int | None = None) -> DataStatus:
    """One row per asset: last price date, last CVM report, stale flags (thresholds from config)."""
    today = today or date.today()
    if price_days is None or cvm_days is None:
        price_days, cvm_days = db.get_stale_thresholds()

    def is_stale(day: str | None, limit: int, applicable: bool) -> bool:
        if not applicable:
            return False
        return day is None or (today - date.fromisoformat(day)).days > limit

    rows = []
    for a in conn.execute(
        "SELECT a.id, COALESCE(a.ticker, a.name) AS label, a.asset_class, "
        "(SELECT MAX(date) FROM prices WHERE asset_id = a.id) AS last_price, "
        "NULLIF(MAX(COALESCE((SELECT MAX(reference_date) FROM fii_monthly WHERE asset_id = a.id), ''), "
        "    COALESCE((SELECT MAX(reference_date) FROM company_statements WHERE asset_id = a.id), '')), '') "
        "AS last_cvm, "
        "(SELECT MAX(reference_month) FROM indicators WHERE asset_id = a.id) AS last_indicator "
        "FROM assets a ORDER BY a.asset_class, label"):
        price_ok = a["asset_class"] != "fixed_income"
        cvm_ok = a["asset_class"] in ("stock", "fii")
        rows.append(StatusRow(a["label"], a["asset_class"], a["last_price"], a["last_cvm"], price_ok, cvm_ok,
                              is_stale(a["last_price"], price_days, price_ok),
                              is_stale(a["last_cvm"], cvm_days, cvm_ok), a["last_indicator"]))
    return DataStatus(tuple(rows), price_days, cvm_days)


def filter_rows(rows: tuple[StatusRow, ...] | list[StatusRow], asset_classes: list[str] | None = None,
                stale_only: bool = False) -> list[StatusRow]:
    """Keep rows of the given classes (all when empty), optionally only the stale ones."""
    return [r for r in rows if (not asset_classes or r.asset_class in asset_classes)
            and (not stale_only or r.stale)]
