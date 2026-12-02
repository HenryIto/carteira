"""Portfolio holdings (cost basis) and allocation overview (last close)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .. import allocation, db

ASSET_CLASSES = db.ASSET_CLASSES        # re-exported for the UI (pages never import the DB layer)


def share_pct(part: int, total: int) -> Decimal:
    """part/total as a percentage with 2 decimals (0 when total is 0)."""
    if total == 0:
        return Decimal("0.00")
    return (Decimal(part) * 100 / Decimal(total)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def bp_to_pct(bp: int | None) -> Decimal | None:
    """Hundredths of a percent -> percent."""
    return None if bp is None else Decimal(bp) / 100


@dataclass(frozen=True)
class PositionRow:
    asset_id: int
    asset_class: str
    ticker: str | None
    name: str
    sector: str | None
    quantity: float
    avg_price_cents: int | None
    value_cents: int                     # cost basis (invested amount for fixed income)
    issuer: str | None = None
    index_type: str | None = None
    rate: float | None = None
    maturity_date: str | None = None
    as_of_date: str | None = None

    @property
    def label(self) -> str:
        return self.ticker or self.name


@dataclass(frozen=True)
class ClassHoldings:
    asset_class: str
    value_cents: int
    current_pct: Decimal
    target_bp: int | None
    positions: tuple[PositionRow, ...]


@dataclass(frozen=True)
class Holdings:
    total_cents: int
    classes: tuple[ClassHoldings, ...]   # every class in db.ASSET_CLASSES order
    target_sum_bp: int

    @property
    def positions(self) -> list[PositionRow]:
        return [p for c in self.classes for p in c.positions]


def _row(r: sqlite3.Row) -> PositionRow:
    return PositionRow(
        asset_id=r["asset_id"], asset_class=r["asset_class"], ticker=r["ticker"], name=r["name"],
        sector=r["sector"], quantity=r["quantity"], avg_price_cents=r["avg_price"],
        value_cents=db.position_value_cents(r), issuer=r["issuer"], index_type=r["index_type"],
        rate=r["rate"], maturity_date=r["maturity_date"], as_of_date=r["as_of_date"])


def holdings(conn: sqlite3.Connection) -> Holdings:
    """Latest positions grouped by class, at cost basis (same numbers as `carteira show`)."""
    rows = [_row(r) for r in db.latest_positions(conn)]
    targets = db.get_targets(conn)
    total = sum(p.value_cents for p in rows)
    classes = []
    for asset_class in db.ASSET_CLASSES:
        items = tuple(p for p in rows if p.asset_class == asset_class)
        value = sum(p.value_cents for p in items)
        classes.append(ClassHoldings(asset_class, value, share_pct(value, total), targets.get(asset_class), items))
    return Holdings(total, tuple(classes), sum(targets.values()))


def filter_positions(positions: list[PositionRow], asset_classes: list[str] | None = None,
                     search: str | None = None) -> list[PositionRow]:
    """Keep positions of the given classes whose ticker/name contains `search` (case-insensitive)."""
    needle = (search or "").strip().lower()
    return [p for p in positions
            if (not asset_classes or p.asset_class in asset_classes)
            and (not needle or needle in (p.ticker or "").lower() or needle in p.name.lower())]


@dataclass(frozen=True)
class ClassAllocation:
    asset_class: str
    value_cents: int
    approx_cents: int                    # part of value_cents that is approximate
    current_pct: Decimal
    target_pct: Decimal | None

    @property
    def gap_pct(self) -> Decimal | None:
        """target - current, in percentage points (positive = below target)."""
        return None if self.target_pct is None else self.target_pct - self.current_pct


@dataclass(frozen=True)
class Overview:
    total_cents: int
    approx_cents: int                    # fixed income at invested amount / assets without price
    position_count: int
    classes: tuple[ClassAllocation, ...]
    target_sum_pct: Decimal

    @property
    def targets_ok(self) -> bool:
        return self.target_sum_pct == 100

    @property
    def empty(self) -> bool:
        return self.position_count == 0


def overview(conn: sqlite3.Connection, today: date | None = None) -> Overview:
    """Portfolio valued at the last close (same valuation as the contribution allocation)."""
    price_days, _ = db.get_stale_thresholds()
    assets = [a for a in allocation.load_assets(conn, today or date.today(), price_days) if a.has_position]
    targets = db.get_targets(conn)
    total = sum(a.value_cents for a in assets)
    classes = []
    for asset_class in db.ASSET_CLASSES:
        items = [a for a in assets if a.asset_class == asset_class]
        value = sum(a.value_cents for a in items)
        classes.append(ClassAllocation(asset_class, value, sum(a.value_cents for a in items if a.approx),
                                       share_pct(value, total), bp_to_pct(targets.get(asset_class))))
    return Overview(total, sum(c.approx_cents for c in classes), len(assets), tuple(classes),
                    Decimal(sum(targets.values())) / 100)
