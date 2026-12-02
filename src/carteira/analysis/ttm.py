"""Trailing-12-month (TTM) and single-quarter values built from CVM DFP/ITR statements.

Pure functions. Income lines in company_statements are year-to-date (YTD) from the fiscal-year
start; a DFP is the full year. Nothing here annualizes a single quarter: a value is None unless
every statement it needs is present.

    TTM(ITR at d) = DFP(previous fiscal year) + YTD(d) - YTD(same date one year earlier)
    quarter flow  = YTD(d) - YTD(previous quarter end), or YTD(d) in the first quarter of the year
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta

# {reference_date ISO: {"DFP"|"ITR": row-like mapping}}
Statements = dict[str, dict[str, object]]


def month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def add_months_end(d: date, months: int) -> date:
    """Last day of the month `months` away from d's month."""
    index = d.year * 12 + (d.month - 1) + months
    return month_end(index // 12, index % 12 + 1)


def same_date_prior_year(d: date) -> date:
    return month_end(d.year - 1, d.month) if d.day == calendar.monthrange(d.year, d.month)[1] \
        else d.replace(year=d.year - 1)


def index_statements(rows) -> Statements:
    out: Statements = {}
    for r in rows:
        out.setdefault(r["reference_date"], {})[r["period_type"]] = r
    return out


def row_at(stmts: Statements, d: date):
    """Statement at a reference date (DFP wins over ITR when both exist)."""
    by_type = stmts.get(d.isoformat())
    if not by_type:
        return None
    return by_type.get("DFP") or by_type.get("ITR")


def _ytd(stmts: Statements, d: date, field: str) -> float | None:
    row = row_at(stmts, d)
    return None if row is None else row[field]


def ttm_at(stmts: Statements, d: date, field: str) -> float | None:
    """TTM of an income line ending at d, or None when any needed statement is missing."""
    row = row_at(stmts, d)
    if row is None or row[field] is None:
        return None
    if row["period_type"] == "DFP":
        return row[field]
    if not row["period_start"]:
        return None
    previous_year_end = date.fromisoformat(row["period_start"]) - timedelta(days=1)
    dfp = (stmts.get(previous_year_end.isoformat()) or {}).get("DFP")
    prior_itr = (stmts.get(same_date_prior_year(d).isoformat()) or {}).get("ITR")
    if dfp is None or prior_itr is None or dfp[field] is None or prior_itr[field] is None:
        return None
    return dfp[field] + row[field] - prior_itr[field]


def quarter_flow(stmts: Statements, d: date, field: str) -> float | None:
    """Value of the single quarter ending at d, from YTD differences."""
    row = row_at(stmts, d)
    if row is None or row[field] is None or not row["period_start"]:
        return None
    previous_quarter_end = add_months_end(d, -3)
    if date.fromisoformat(row["period_start"]) > previous_quarter_end:
        return row[field]                              # first quarter of the fiscal year
    before = row_at(stmts, previous_quarter_end)
    if before is None or before[field] is None or before["period_start"] != row["period_start"]:
        return None
    return row[field] - before[field]


def quarter_ends(latest: date, count: int) -> list[date]:
    """`count` consecutive quarter-end dates ending at `latest`, newest first."""
    return [add_months_end(latest, -3 * i) for i in range(count)]


def positive_share(stmts: Statements, latest: date, quarters: int,
                   field: str = "net_income_cents") -> tuple[float, int] | None:
    """(share of the last `quarters` quarters with positive value, number positive).

    None unless all quarters can be built (a partial window would bias the share).
    """
    flows = [quarter_flow(stmts, d, field) for d in quarter_ends(latest, quarters)]
    if any(f is None for f in flows):
        return None
    positive = sum(1 for f in flows if f > 0)
    return positive / quarters, positive
