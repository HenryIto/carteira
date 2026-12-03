"""Builds the input values of an asset: validated indicators plus derived metrics.

Indicators are read ONLY through indicators_view.usable_indicators (valid/approved).
Prices, rates and CVM data come from the DB tables filled by the collectors.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta

from .. import indicators_view, messages
from . import derived
from .scoring import InputValue


@dataclass
class AssetInputs:
    values: dict[str, InputValue] = field(default_factory=dict)
    series: dict[str, dict[str, float]] = field(default_factory=dict)   # name -> {YYYY-MM: value}
    stale: list[tuple[str, str]] = field(default_factory=list)          # (input name, reference)
    extra: dict = field(default_factory=dict)                           # analyst-specific facts for alerts


def _is_stale(reference_month: str, today: date, max_age_days: int) -> bool:
    return (today - derived.month_end(reference_month)).days > max_age_days


def _unit_note(name: str, row: sqlite3.Row) -> str:
    return messages.NOTE_INDICATOR.format(
        label=messages.INDICATOR_LABELS.get(name, name),
        value=messages.format_indicator(row["value"], row["unit"]),
        id=row["id"], reference=row["reference_month"])


def build_inputs(conn: sqlite3.Connection, asset: sqlite3.Row, settings: dict,
                 today: date, pit=None) -> AssetInputs:
    """`pit` (carteira.pit.PointInTime) limits every read to data public on pit.as_of."""
    out = AssetInputs()
    max_age = settings["max_age_days"]

    # Latest usable row per (name, month); the newest id wins within a month.
    per_month: dict[tuple[str, str], sqlite3.Row] = {}
    for row in indicators_view.usable_indicators(conn, asset["ticker"], pit=pit):
        if row["reference_month"]:
            per_month[(row["name"], row["reference_month"])] = row
    latest: dict[str, sqlite3.Row] = {}
    for (name, month), row in per_month.items():
        out.series.setdefault(name, {})[month] = row["value"]
        if name not in latest or month > latest[name]["reference_month"]:
            latest[name] = row

    for name, row in latest.items():
        stale = _is_stale(row["reference_month"], today, max_age)
        out.values[name] = InputValue(name, row["value"], row["reference_month"], row["id"],
                                      row["source_page"], _unit_note(name, row), stale)
        if stale:
            out.stale.append((name, row["reference_month"]))

    _derive(conn, asset, settings, today, out, latest, pit)
    return out


def cdi_observations(conn: sqlite3.Connection, today: date, pit=None) -> list[tuple[str, float]]:
    """Daily CDI (% a.a.) of the last ~400 days, oldest first (limited to pit.rates_until in point-in-time mode)."""
    since = (today - timedelta(days=400)).isoformat()
    if pit is None:
        rows = conn.execute("SELECT date, value FROM rates WHERE name = 'cdi' AND date >= ? "
                            "ORDER BY date", (since,)).fetchall()
    else:
        rows = conn.execute("SELECT date, value FROM rates WHERE name = 'cdi' AND date >= ? "
                            "AND date <= ? ORDER BY date", (since, pit.rates_until)).fetchall()
    return [(r["date"], r["value"]) for r in rows]


def _dy_dividends(conn: sqlite3.Connection, asset_id: int, dividends: dict[str, float],
                  pit=None) -> tuple[dict[str, float], list[str]]:
    """PDF dividends (BRL per month), completed with the CVM monthly estimate for the months the PDFs lack.

    PDF months win over CVM. Returns the merged series and the months taken from CVM (empty if none)."""
    merged, added = dict(dividends), []
    rows = conn.execute("SELECT reference_date, dividend_per_share_cents FROM fii_monthly "
                        "WHERE asset_id = ? AND dividend_per_share_cents IS NOT NULL", (asset_id,)).fetchall()
    for row in rows:
        month = row["reference_date"][:7]
        if month in merged or (pit is not None and not pit.is_visible("fii_monthly", month)):
            continue
        merged[month] = row["dividend_per_share_cents"] / 100
        added.append(month)
    return merged, sorted(added)


def _derive(conn, asset, settings, today, out: AssetInputs, latest: dict[str, sqlite3.Row],
            pit=None) -> None:
    price_until = "" if pit is None else " AND date <= ?"
    price = conn.execute("SELECT date, close_cents, source FROM prices WHERE asset_id = ?" + price_until +
                         " ORDER BY date DESC LIMIT 1",
                         (asset["id"],) + (() if pit is None else (pit.price_until,))).fetchone()
    price_stale = False
    if price is not None:
        age = (today - date.fromisoformat(price["date"])).days
        price_stale = age > settings["price_max_age_days"]
        if price_stale:
            out.stale.append(("price", price["date"]))
    price_ok = price is not None and not price_stale
    price_note = (messages.NOTE_PRICE.format(price=messages.format_brl(price["close_cents"]),
                                             date=price["date"], source=price["source"])
                  if price is not None else "")

    nav = out.values.get("nav_per_share")
    if nav is not None and price_ok and not nav.stale:
        value = derived.pvp(price["close_cents"], nav.value)
        if value is not None:
            out.values["pvp"] = InputValue(
                "pvp", value, nav.reference, nav.indicator_id, nav.source_page,
                messages.NOTE_PVP.format(price=price_note, nav=nav.note))
    elif nav is not None and (nav.stale or price_stale):
        out.values["pvp"] = InputValue("pvp", None, stale=True)

    dividends = out.series.get("dividend_per_share", {})
    div = out.values.get("dividend_per_share")
    if div is None:
        return
    if div.stale:
        out.values["dividend_trend"] = InputValue("dividend_trend", None, stale=True)
        out.values["dy_vs_cdi"] = InputValue("dy_vs_cdi", None, stale=True)
        return

    slope = derived.dividend_slope(dividends, settings["trend_months"], settings["trend_min_points"])
    if slope is not None:
        window = derived.last_months(dividends, settings["trend_months"])
        out.values["dividend_trend"] = InputValue(
            "dividend_trend", slope, div.reference, div.indicator_id, div.source_page,
            messages.NOTE_TREND.format(count=len(window), first=min(window), last=max(window),
                                       reference=div.note))

    obs = cdi_observations(conn, today, pit)
    if obs and (today - date.fromisoformat(obs[-1][0])).days > settings["max_age_days"]:
        out.stale.append(("cdi", obs[-1][0]))
        out.values["dy_vs_cdi"] = InputValue("dy_vs_cdi", None, stale=True)
        return
    cdi = derived.cdi_12m(obs, settings["cdi_min_observations"])
    dy_series, cvm_months = _dy_dividends(conn, asset["id"], dividends, pit)
    dy = derived.dy_12m(dy_series, price["close_cents"], settings["dy_window_months"]) if price_ok else None
    ratio = derived.dy_vs_cdi(dy, cdi)
    if ratio is not None:
        window = derived.last_months(dy_series, settings["dy_window_months"])
        reference = div.note
        if cvm_months:
            reference = f"{reference}; {messages.NOTE_DY_CVM.format(months=', '.join(cvm_months))}"
        out.values["dy_vs_cdi"] = InputValue(
            "dy_vs_cdi", ratio, div.reference, div.indicator_id, div.source_page,
            messages.NOTE_DY.format(
                first=min(window), last=max(window), total=messages.format_decimal(sum(window.values())),
                price=price_note, dy=messages.format_decimal(dy * 100), cdi=messages.format_decimal(cdi * 100),
                reference=reference))
    elif price_stale:
        out.values["dy_vs_cdi"] = InputValue("dy_vs_cdi", None, stale=True)
