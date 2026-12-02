"""Inputs of a universe FII (market ranking) from the CVM monthly report, without management-report PDFs.

Pure: takes the monthly rows, an optional last close and the CDI observations. Produces the same input names
the FII analyst uses (pvp, dy_vs_cdi, dividend_trend, leverage); inputs that need PDFs (vacancy, delinquency,
WALE...) are simply absent, which lowers the coverage.

The CVM report has no dividend per share. It has the month's dividend yield on the net asset value per share
(Percentual_Dividend_Yield_Mes), so the dividend per share is ESTIMATED as that yield x NAV per share; every
note says so. Negative yields (reporting errors) are dropped.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .. import messages
from . import derived
from .inputs import AssetInputs, _is_stale
from .scoring import InputValue

PRICE_INPUTS = frozenset({"pvp", "dy_vs_cdi"})      # inputs that need a market price


@dataclass(frozen=True)
class Close:
    date: str                  # ISO
    close_cents: int
    source: str


def _month(row: dict) -> str:
    return row["reference_date"][:7]


def _nav(row: dict) -> float | None:
    shares, worth = row["shares_outstanding"], row["net_worth_cents"]
    if not shares or shares <= 0 or worth is None or worth <= 0:
        return None
    return worth / 100 / shares


def _source(row: dict) -> str:
    return messages.RANK_NOTE_SOURCE.format(file=row["source_file"], rows=row["source_rows"])


def build_fii_inputs(monthly: list[dict], price: Close | None, cdi: list[tuple[str, float]], settings: dict,
                     today: date) -> AssetInputs:
    """`monthly`: universe_fii_monthly rows of one fund (any order)."""
    out = AssetInputs()
    rows = sorted(monthly, key=lambda r: r["reference_date"])
    if not rows:
        return out
    last = rows[-1]
    month = _month(last)
    stale = _is_stale(month, today, settings["max_age_days"])
    if stale:
        out.stale.append(("cvm", month))

    nav = _nav(last)
    nav_note = ""
    if nav is not None:
        nav_note = messages.RANK_NOTE_NAV.format(
            nav=messages.format_decimal(nav), worth=messages.format_brl(last["net_worth_cents"]),
            shares=messages.format_decimal(last["shares_outstanding"], 0), month=month, source=_source(last))
        out.values["nav_per_share"] = InputValue("nav_per_share", None if stale else nav, month, note=nav_note,
                                                 stale=stale)

    worth, liabilities = last["net_worth_cents"], last["liabilities_cents"]
    if worth and worth > 0 and liabilities is not None:
        out.values["leverage"] = InputValue(
            "leverage", None if stale else liabilities / worth * 100, month,
            note=messages.RANK_NOTE_LEVERAGE.format(liabilities=messages.format_brl(liabilities),
                                                    worth=messages.format_brl(worth), month=month,
                                                    source=_source(last)), stale=stale)

    dividends = {}
    for r in rows:
        dy, row_nav = r["dividend_yield_month"], _nav(r)
        if dy is not None and dy >= 0 and row_nav is not None:
            dividends[_month(r)] = dy * row_nav
    if dividends and not any(v > 0 for v in dividends.values()):
        # Many funds fill the field with zero every month: "not reported", never "paid nothing".
        dividends = {}
        for name in ("dividend_trend", "dy_vs_cdi"):
            out.values[name] = InputValue(name, None, month, note=messages.RANK_NOTE_DY_ZERO.format(source=_source(last)))
    out.series["dividend_per_share"] = dividends
    div_note = messages.RANK_NOTE_DIVIDEND.format(source=_source(last))

    price_stale = price is not None and (today - date.fromisoformat(price.date)).days > settings["price_max_age_days"]
    if price_stale:
        out.stale.append(("price", price.date))
    price_ok = price is not None and not price_stale
    price_note = (messages.NOTE_PRICE.format(price=messages.format_brl(price.close_cents), date=price.date,
                                             source=price.source) if price is not None else "")

    if nav is not None and price is not None:
        value = derived.pvp(price.close_cents, nav) if price_ok and not stale else None
        out.values["pvp"] = InputValue("pvp", value, month, note=messages.NOTE_PVP.format(price=price_note, nav=nav_note),
                                       stale=value is None)

    if stale or not dividends:
        return out
    slope = derived.dividend_slope(dividends, settings["trend_months"], settings["trend_min_points"])
    if slope is not None:
        window = derived.last_months(dividends, settings["trend_months"])
        out.values["dividend_trend"] = InputValue(
            "dividend_trend", slope, max(window),
            note=messages.NOTE_TREND.format(count=len(window), first=min(window), last=max(window), reference=div_note))

    if not price_ok:
        return out
    if cdi and (today - date.fromisoformat(cdi[-1][0])).days > settings["max_age_days"]:
        out.stale.append(("cdi", cdi[-1][0]))
        return out
    dy = derived.dy_12m(dividends, price.close_cents, settings["dy_window_months"])
    cdi_12m = derived.cdi_12m(cdi, settings["cdi_min_observations"])
    ratio = derived.dy_vs_cdi(dy, cdi_12m)
    if ratio is not None:
        window = derived.last_months(dividends, settings["dy_window_months"])
        out.values["dy_vs_cdi"] = InputValue(
            "dy_vs_cdi", ratio, max(window),
            note=messages.NOTE_DY.format(
                first=min(window), last=max(window), total=messages.format_decimal(sum(window.values())),
                price=price_note, dy=messages.format_decimal(dy * 100), cdi=messages.format_decimal(cdi_12m * 100),
                reference=div_note))
    return out
