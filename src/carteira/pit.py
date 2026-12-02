"""Point-in-time visibility: the ONE place that decides which rows were public on a date.

Used by the backtest. Live code passes `pit=None` everywhere, which adds no filter at all, so
live queries are unchanged.

A row dated by a reference period (statement, monthly report) becomes public `lag` days after
the END of that period; a row dated by an observation day (price, rate, quote) becomes public
`lag` days after that day. Visible  <=>  period_end + lag <= as_of.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, fields
from datetime import date, timedelta


@dataclass(frozen=True)
class Lags:
    """Publication lags in days (see config/backtest.toml for the reasoning behind each)."""
    fii_monthly_days: int
    itr_days: int
    dfp_days: int
    indicator_days: int
    price_days: int
    rates_days: int
    treasury_days: int


LAG_KEYS = tuple(f.name for f in fields(Lags))


def month_end(month: str) -> date:
    """'YYYY-MM' -> last day of that month."""
    year, mon = int(month[:4]), int(month[5:7])
    return date(year, mon, calendar.monthrange(year, mon)[1])


def last_complete_month(cutoff: date) -> str:
    """Newest 'YYYY-MM' whose month end is <= cutoff."""
    if cutoff == month_end(cutoff.strftime("%Y-%m")):
        return cutoff.strftime("%Y-%m")
    first = cutoff.replace(day=1) - timedelta(days=1)
    return first.strftime("%Y-%m")


@dataclass(frozen=True)
class PointInTime:
    as_of: date
    lags: Lags

    def _cutoff(self, days: int) -> date:
        return self.as_of - timedelta(days=days)

    # --- day-dated rows: visible when date <= returned ISO date ---------------------------
    @property
    def price_until(self) -> str:
        return self._cutoff(self.lags.price_days).isoformat()

    @property
    def rates_until(self) -> str:
        return self._cutoff(self.lags.rates_days).isoformat()

    @property
    def treasury_until(self) -> str:
        return self._cutoff(self.lags.treasury_days).isoformat()

    @property
    def positions_until(self) -> str:
        return self.as_of.isoformat()

    # --- period-dated rows ----------------------------------------------------------------
    @property
    def indicator_month_until(self) -> str:
        """Indicators with reference_month <= this are public."""
        return last_complete_month(self._cutoff(self.lags.indicator_days))

    @property
    def fii_month_until(self) -> str:
        return last_complete_month(self._cutoff(self.lags.fii_monthly_days))

    def statement_until(self, period_type: str) -> str:
        """Statements of this type with reference_date <= returned ISO date are public."""
        days = self.lags.dfp_days if period_type == "DFP" else self.lags.itr_days
        return self._cutoff(days).isoformat()

    def statements_sql(self) -> tuple[str, list]:
        """SQL condition (no leading AND) over company_statements columns."""
        return ("((period_type = 'DFP' AND reference_date <= ?) OR "
                "(period_type = 'ITR' AND reference_date <= ?))",
                [self.statement_until("DFP"), self.statement_until("ITR")])

    # --- plain predicates (tests, reports) ------------------------------------------------
    def is_visible(self, kind: str, reference: str) -> bool:
        """kind: price | rates | treasury | position | indicator | fii_monthly | DFP | ITR.

        reference: ISO date, or YYYY-MM for indicator / fii_monthly (ISO date accepted too).
        """
        if kind in ("indicator", "fii_monthly"):
            limit = self.indicator_month_until if kind == "indicator" else self.fii_month_until
            return reference[:7] <= limit
        if kind in ("DFP", "ITR"):
            return reference <= self.statement_until(kind)
        limit = {"price": self.price_until, "rates": self.rates_until, "treasury": self.treasury_until,
                 "position": self.positions_until}[kind]
        return reference <= limit
