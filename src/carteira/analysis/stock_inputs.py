"""Inputs of the stock analyst, built from CVM DFP/ITR (company_statements).

Ratios use trailing 12 months (never a single quarter annualized). Valuation (P/E, P/B) needs a
share count, which the loaded CVM files do not contain: those inputs are reported as unavailable,
never guessed.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from .. import messages
from . import ttm
from .inputs import AssetInputs
from .scoring import InputValue

STATEMENT_INPUTS = ("roe", "net_margin", "revenue_growth", "earnings_growth", "net_debt_ebit",
                    "earnings_consistency")
VALUATION_INPUTS = ("pe", "pb")


def shares_outstanding(conn: sqlite3.Connection, asset: sqlite3.Row) -> float | None:
    """Share count of the company. No CVM file loaded so far carries it -> always None."""
    return None


def _brl(cents: float) -> str:
    return messages.format_brl(int(round(cents)))


def _source(row) -> str:
    return messages.NOTE_STMT_SOURCE.format(type=row["period_type"], ref=row["reference_date"],
                                            file=row["source_file"])


def _pct_change(now: float | None, before: float | None) -> float | None:
    if now is None or before is None or before <= 0:
        return None            # growth from a non-positive base is not meaningful
    return (now / before - 1) * 100


def build_inputs(conn: sqlite3.Connection, asset: sqlite3.Row, settings: dict,
                 today: date, pit=None) -> AssetInputs:
    """`pit` (carteira.pit.PointInTime) keeps only statements already public on pit.as_of."""
    out = AssetInputs()
    if pit is None:
        rows = conn.execute("SELECT * FROM company_statements WHERE asset_id = ? "
                            "ORDER BY reference_date", (asset["id"],)).fetchall()
    else:
        visible, params = pit.statements_sql()
        rows = conn.execute(f"SELECT * FROM company_statements WHERE asset_id = ? AND {visible} "
                            "ORDER BY reference_date", (asset["id"], *params)).fetchall()
    for name in VALUATION_INPUTS:
        if shares_outstanding(conn, asset) is None:
            out.values[name] = InputValue(name, None, note=messages.NOTE_NO_SHARES)
    statement_inputs(rows, settings, today, out)
    return out


def statement_inputs(rows, settings: dict, today: date, out: AssetInputs) -> AssetInputs:
    """Statement-based inputs (STATEMENT_INPUTS) into `out`. Pure: `rows` are company_statements-like rows
    (reference_date, period_type, period_start, *_cents, source_file) sorted by reference date."""
    if not rows:
        return out
    stmts = ttm.index_statements(rows)
    latest_row = rows[-1]
    latest = date.fromisoformat(latest_row["reference_date"])
    if (today - latest).days > settings["max_age_days"]:
        out.stale.append(("cvm", latest.isoformat()))
        for name in STATEMENT_INPUTS:
            out.values[name] = InputValue(name, None, stale=True)
        return out
    src = _source(latest_row)
    year_ago = ttm.add_months_end(latest, -12)

    def put(name: str, value: float | None, note: str) -> None:
        if value is not None:
            out.values[name] = InputValue(name, value, latest.isoformat(), None, None, note)

    ni = ttm.ttm_at(stmts, latest, "net_income_cents")
    revenue = ttm.ttm_at(stmts, latest, "revenue_cents")
    ebit = ttm.ttm_at(stmts, latest, "ebit_cents")
    equity = latest_row["equity_cents"]

    if ni is not None and equity and equity > 0:
        put("roe", ni / equity * 100,
            messages.NOTE_ROE.format(ni=_brl(ni), equity=_brl(equity), source=src))
    if ni is not None and revenue and revenue > 0:
        put("net_margin", ni / revenue * 100,
            messages.NOTE_MARGIN.format(ni=_brl(ni), revenue=_brl(revenue), source=src))

    for name, field, now in (("revenue_growth", "revenue_cents", revenue),
                             ("earnings_growth", "net_income_cents", ni)):
        before = ttm.ttm_at(stmts, year_ago, field)
        growth = _pct_change(now, before)
        put(name, growth, "" if growth is None else messages.NOTE_GROWTH.format(
            now=_brl(now), before=_brl(before), end=latest.isoformat(),
            end_before=year_ago.isoformat(), source=src))

    gross, cash = latest_row["gross_debt_cents"], latest_row["cash_cents"]
    if gross is not None and cash is not None and ebit is not None and ebit > 0:
        net_debt = gross - cash
        put("net_debt_ebit", net_debt / ebit,
            messages.NOTE_LEVERAGE.format(net_debt=_brl(net_debt), gross=_brl(gross), cash=_brl(cash),
                                          ebit=_brl(ebit), source=src))

    share = ttm.positive_share(stmts, latest, settings["consistency_quarters"])
    if share is not None:
        put("earnings_consistency", share[0] * 100,
            messages.NOTE_CONSISTENCY.format(positive=share[1], total=settings["consistency_quarters"],
                                             end=latest.isoformat(), source=src))
    return out
