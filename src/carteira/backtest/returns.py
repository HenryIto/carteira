"""Prices, distributions, CDI and total returns for the backtest (outcomes, not score inputs).

Total return = raw close (prices table, unadjusted) + cash distributions, compounded month by month
(distributions reinvested in the same asset). Distribution source per asset:
  FII   -> CVM monthly report (fii_monthly.dividend_per_share_cents, credited at the end of its
           reference month); if the FII has no CVM rows, the price provider's distributions.
  stock -> the price provider's distributions (distributions table, by ex-date).
  none  -> price only (stated in the report).
"""

from __future__ import annotations

import bisect
import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta

from ..analysis.ttm import add_months_end
from ..pit import month_end

METHOD_CVM, METHOD_PROVIDER, METHOD_NONE = "cvm", "provider", "none"


class PriceBook:
    """All closes of the given assets, in memory (one query per asset)."""

    def __init__(self, conn: sqlite3.Connection, asset_ids, max_age_days: int):
        self.max_age_days = max_age_days
        self._dates: dict[int, list[str]] = {}
        self._closes: dict[int, list[int]] = {}
        for aid in asset_ids:
            rows = conn.execute("SELECT date, close_cents FROM prices WHERE asset_id = ? ORDER BY date",
                                (aid,)).fetchall()
            self._dates[aid] = [r["date"] for r in rows]
            self._closes[aid] = [r["close_cents"] for r in rows]

    def last(self, asset_id: int, day: date) -> tuple[str, int] | None:
        """Last close on or before `day`, however old."""
        dates = self._dates.get(asset_id, [])
        i = bisect.bisect_right(dates, day.isoformat())
        return (dates[i - 1], self._closes[asset_id][i - 1]) if i else None

    def close(self, asset_id: int, day: date) -> tuple[str, int] | None:
        """Last close on or before `day`, only if at most max_age_days old (else: not trading)."""
        found = self.last(asset_id, day)
        if found is None or (day - date.fromisoformat(found[0])).days > self.max_age_days:
            return None
        return found

    def months(self, asset_ids) -> tuple[str, str] | None:
        """(first, last) YYYY-MM with any close among the assets."""
        firsts = [d[0] for a in asset_ids if (d := self._dates.get(a))]
        lasts = [d[-1] for a in asset_ids if (d := self._dates.get(a))]
        return (min(firsts)[:7], max(lasts)[:7]) if firsts else None


@dataclass
class Distributions:
    method: dict[int, str] = field(default_factory=dict)
    events: dict[int, list[tuple[str, float]]] = field(default_factory=dict)   # sorted (ISO date, cents)

    def between(self, asset_id: int, after: date, until: date) -> float:
        """Cents per share with after < date <= until."""
        ev = self.events.get(asset_id, [])
        lo = bisect.bisect_right(ev, (after.isoformat(), float("inf")))
        hi = bisect.bisect_right(ev, (until.isoformat(), float("inf")))
        return sum(v for _, v in ev[lo:hi])


def load_distributions(conn: sqlite3.Connection, assets) -> Distributions:
    out = Distributions()
    for a in assets:
        aid = a["id"]
        events: list[tuple[str, float]] = []
        if a["asset_class"] == "fii":
            rows = conn.execute("SELECT reference_date, dividend_per_share_cents FROM fii_monthly "
                                "WHERE asset_id = ? AND dividend_per_share_cents IS NOT NULL", (aid,)).fetchall()
            events = [(month_end(r[0][:7]).isoformat(), float(r[1])) for r in rows]
            if events:
                out.method[aid] = METHOD_CVM
        if not events:
            rows = conn.execute("SELECT ex_date, amount_cents FROM distributions WHERE asset_id = ?",
                                (aid,)).fetchall()
            events = [(r[0], float(r[1])) for r in rows]
            out.method[aid] = METHOD_PROVIDER if events else METHOD_NONE
        out.events[aid] = sorted(events)
    return out


def provider_vs_cvm(conn: sqlite3.Connection, asset_id: int, start: date, end: date) -> tuple[float, float]:
    """(CVM, provider) sum of cents per share with start < date <= end, for the FII comparison."""
    cvm = 0.0
    for ref, cents in conn.execute("SELECT reference_date, dividend_per_share_cents FROM fii_monthly "
                                   "WHERE asset_id = ? AND dividend_per_share_cents IS NOT NULL", (asset_id,)):
        if start < month_end(ref[:7]) <= end:
            cvm += cents
    prov = conn.execute("SELECT COALESCE(SUM(amount_cents), 0) FROM distributions WHERE asset_id = ? "
                        "AND ex_date > ? AND ex_date <= ?", (asset_id, start.isoformat(), end.isoformat())).fetchone()[0]
    return float(cvm), float(prov)


def total_return(book: PriceBook, dist: Distributions, asset_id: int, start: date, months: int) -> float | None:
    """Total return from month end `start` over `months` month ends; None if any close is missing."""
    prev_day, prev = start, book.close(asset_id, start)
    if prev is None:
        return None
    acc = 1.0
    for i in range(1, months + 1):
        day = add_months_end(start, i)
        cur = book.close(asset_id, day)
        if cur is None:
            return None
        acc *= (cur[1] + dist.between(asset_id, prev_day, day)) / prev[1]
        prev_day, prev = day, cur
    return acc - 1


class CdiCurve:
    """Accumulation factor of 100% CDI between two dates (daily '% a.a.', 252 business days)."""

    def __init__(self, conn: sqlite3.Connection):
        rows = conn.execute("SELECT date, value FROM rates WHERE name = 'cdi' ORDER BY date").fetchall()
        self.dates = [r[0] for r in rows]
        self.cum = [1.0]
        for r in rows:
            self.cum.append(self.cum[-1] * (1 + r[1] / 100) ** (1 / 252))

    def factor(self, after: date, until: date) -> float:
        lo = bisect.bisect_right(self.dates, after.isoformat())
        hi = bisect.bisect_right(self.dates, until.isoformat())
        return self.cum[hi] / self.cum[lo] if hi > lo else 1.0

    def covers(self, start: date, end: date) -> bool:
        return bool(self.dates) and self.dates[0] <= (start + timedelta(days=7)).isoformat() \
            and self.dates[-1] >= (end - timedelta(days=7)).isoformat()
