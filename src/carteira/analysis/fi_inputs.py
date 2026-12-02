"""Inputs of the fixed income analyst: the latest position, Treasury benchmark, manual fields.

Fixed rate (PRE) is compared with the Treasury fixed-rate bond of similar maturity, IPCA-linked
with the Treasury IPCA+ of similar maturity (both from treasury_bonds); CDI/SELIC-linked compare
the percentage of CDI with a configured reference. Manual fields left empty are missing data
(lower coverage), never a bad score.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, timedelta

from .. import db, messages
from .inputs import AssetInputs
from .scoring import InputValue

DAYS_PER_YEAR = 365.25


def index_key(index_type: str | None) -> str | None:
    return index_type.strip().lower() if index_type and index_type.strip() else None


def normalize_issuer(issuer: str | None) -> str:
    return " ".join((issuer or "").lower().split())


def rating_value(text: str | None, scale: dict) -> float | None:
    """Numeric value of a credit rating (AAA, brAA+, A-, ...) in the configured scale."""
    if not text:
        return None
    letters = re.sub(r"[^A-Z]", "", text.upper())
    for candidate in (letters, letters[2:] if letters.startswith("BR") else ""):
        if candidate in scale:
            return float(scale[candidate])
    return None


def percentile_rank(history: list[float], value: float) -> float:
    """Percent of historical observations that are <= value (0-100)."""
    return sum(1 for h in history if h <= value) / len(history) * 100


def nearest_bond(conn: sqlite3.Connection, prefix: str, maturity: date, tolerance_days: int,
                 until: str | None = None):
    """Latest quote of the bond family (name prefix) with maturity closest to `maturity`.

    `until` (ISO date, point-in-time mode) ignores quotes after that day.
    """
    if until is None:
        rows = conn.execute(
            "SELECT t.* FROM treasury_bonds t WHERE t.bond_name LIKE ? AND t.buy_rate IS NOT NULL "
            "AND t.date = (SELECT MAX(date) FROM treasury_bonds WHERE bond_name = t.bond_name "
            "AND maturity_date = t.maturity_date AND buy_rate IS NOT NULL)", (prefix + "%",)).fetchall()
    else:
        rows = conn.execute(
            "SELECT t.* FROM treasury_bonds t WHERE t.bond_name LIKE ? AND t.buy_rate IS NOT NULL "
            "AND t.date = (SELECT MAX(date) FROM treasury_bonds WHERE bond_name = t.bond_name "
            "AND maturity_date = t.maturity_date AND buy_rate IS NOT NULL AND date <= ?)",
            (prefix + "%", until)).fetchall()
    best, best_gap = None, None
    for r in rows:
        gap = abs((date.fromisoformat(r["maturity_date"]) - maturity).days)
        if gap <= tolerance_days and (best_gap is None or (gap, r["bond_name"]) < (best_gap, best["bond_name"])):
            best, best_gap = r, gap
    return best


def latest_position(conn: sqlite3.Connection, asset_id: int, until: str | None = None):
    if until is None:
        return conn.execute("SELECT * FROM positions WHERE asset_id = ? ORDER BY as_of_date DESC LIMIT 1",
                            (asset_id,)).fetchone()
    return conn.execute("SELECT * FROM positions WHERE asset_id = ? AND as_of_date <= ? "
                        "ORDER BY as_of_date DESC LIMIT 1", (asset_id, until)).fetchone()


def issuer_exposure_cents(conn: sqlite3.Connection, issuer: str | None,
                          until: str | None = None) -> int | None:
    key = normalize_issuer(issuer)
    if not key:
        return None
    return sum(db.position_value_cents(p) for p in db.latest_positions(conn, until)
               if p["asset_class"] == "fixed_income" and normalize_issuer(p["issuer"]) == key)


def build_inputs(conn: sqlite3.Connection, asset: sqlite3.Row, settings: dict,
                 today: date, pit=None) -> AssetInputs:
    """`pit` (carteira.pit.PointInTime) limits positions and Treasury quotes to pit.as_of."""
    out = AssetInputs()
    pos = latest_position(conn, asset["id"], None if pit is None else pit.positions_until)
    if pos is None:
        return out
    asof = pos["as_of_date"]
    index = index_key(pos["index_type"])
    out.extra.update(index_key=index, issuer=pos["issuer"], position_asof=asof,
                     issuer_exposure_cents=issuer_exposure_cents(
                         conn, pos["issuer"], None if pit is None else pit.positions_until))

    def put(name: str, value: float | None, note: str) -> None:
        if value is not None:
            out.values[name] = InputValue(name, value, asof, None, None, note)

    # Maturity: days (for the alert) and fit with the preferred range (years outside it).
    maturity = date.fromisoformat(pos["maturity_date"]) if pos["maturity_date"] else None
    if maturity is not None:
        days = (maturity - today).days
        out.extra["days_to_maturity"] = days
        if days > 0:
            years = days / DAYS_PER_YEAR
            lo, hi = settings["pref_min_years"], settings["pref_max_years"]
            put("maturity_fit", max(lo - years, years - hi, 0.0), messages.NOTE_MATURITY.format(
                date=maturity.isoformat(), years=messages.format_decimal(years, 1),
                lo=messages.format_decimal(lo, 1), hi=messages.format_decimal(hi, 1)))

    # Manual fields.
    manual = messages.NOTE_MANUAL.format(asof=asof)
    if pos["liquidity"] in db.LIQUIDITY_VALUES:
        put("liquidity", settings[f"liquidity_{pos['liquidity']}"],
            messages.NOTE_LIQUIDITY.format(value=messages.LIQUIDITY_LABELS[pos["liquidity"]], manual=manual))
    if pos["fgc_covered"] is not None:
        put("fgc", float(bool(pos["fgc_covered"])),
            messages.NOTE_FGC.format(value=messages.YES if pos["fgc_covered"] else messages.NO, manual=manual))
    rating = rating_value(pos["credit_rating"], settings.get("rating_scale", {}))
    if rating is not None:
        put("credit_rating", rating,
            messages.NOTE_RATING.format(value=pos["credit_rating"], manual=manual))

    rate = pos["rate"]
    if rate is None or index is None:
        return out
    if index in ("cdi", "selic"):
        ref = settings["cdi_pct_reference"]
        spread = rate - ref
        out.extra["spread"] = spread
        put("benchmark_spread", spread, messages.NOTE_SPREAD_CDI.format(
            rate=messages.format_decimal(rate), ref=messages.format_decimal(ref)))
        return out
    prefix = settings.get({"pre": "bond_prefix_pre", "ipca": "bond_prefix_ipca"}.get(index, ""))
    if prefix is None or maturity is None:
        return out
    bond = nearest_bond(conn, prefix, maturity, settings["maturity_tolerance_days"],
                        None if pit is None else pit.treasury_until)
    if bond is None:
        return out
    if (today - date.fromisoformat(bond["date"])).days > settings["max_age_days"]:
        out.stale.append(("treasury", bond["date"]))
        out.values["benchmark_spread"] = InputValue("benchmark_spread", None, stale=True)
        out.values["rate_percentile"] = InputValue("rate_percentile", None, stale=True)
        return out
    spread = rate - bond["buy_rate"]
    out.extra["spread"] = spread
    quote = messages.NOTE_BOND.format(
        bond=bond["bond_name"], maturity=bond["maturity_date"],
        rate=messages.format_decimal(bond["buy_rate"]), date=bond["date"])
    put("benchmark_spread", spread,
        messages.NOTE_SPREAD_TREASURY.format(rate=messages.format_decimal(rate), bond=quote))
    since = (today - timedelta(days=settings["percentile_window_days"])).isoformat()
    until = "" if pit is None else " AND date <= ?"
    history = [r["buy_rate"] for r in conn.execute(
        "SELECT buy_rate FROM treasury_bonds WHERE bond_name = ? AND maturity_date = ? "
        "AND buy_rate IS NOT NULL AND date >= ?" + until,
        (bond["bond_name"], bond["maturity_date"], since) + (() if pit is None else (pit.treasury_until,)))]
    if len(history) >= settings["percentile_min_obs"]:
        pct = percentile_rank(history, rate)
        put("rate_percentile", pct, messages.NOTE_PERCENTILE.format(
            rate=messages.format_decimal(rate), count=len(history), since=since,
            bond=bond["bond_name"] + " " + bond["maturity_date"], pct=messages.format_decimal(pct, 0)))
    return out
