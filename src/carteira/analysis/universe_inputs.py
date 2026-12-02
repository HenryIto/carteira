"""Inputs of universe assets (market ranking). FIIs: from the CVM monthly report, without management-report PDFs.
Stocks: the stock analyst's statement inputs (CVM DFP/ITR) plus P/E and P/B from the market value.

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
from . import derived, stock_inputs, ttm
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


# --- stocks ---------------------------------------------------------------------------
STOCK_PRICE_INPUTS = frozenset({"pe", "pb"})         # inputs that need a market price
SHARE_CLASSES = {"Ações Ordinárias": "ordinary", "Ações Preferenciais": "preferred"}


@dataclass(frozen=True)
class MarketCap:
    cents: int
    note: str                  # pt-BR: prices x shares per class, with sources
    estimated: bool            # a class without its own close used another class's price


def _shares_source(row) -> str:
    return messages.RANK_NOTE_SHARES_SOURCE.format(type=row["period_type"], ref=row["reference_date"],
                                                   file=row["source_file"], rows=row["source_rows"])


def market_cap(shares, closes: dict[str, tuple[str, Close]]) -> MarketCap | None:
    """Market value = sum over share classes of (close of that class) x (shares outstanding, treasury excluded).

    `shares`: universe_company_shares row; `closes`: {ticker: (security, Close)} with fresh closes only
    (units and other securities are ignored). A class with shares but no close of its own uses the close of the
    other class (ESTIMATED, said in the note). None without any close or outstanding share.
    """
    by_class: dict[str, tuple[str, Close]] = {}
    for ticker in sorted(closes):
        security, close = closes[ticker]
        cls = SHARE_CLASSES.get(security)
        if cls and cls not in by_class:                # several tickers of one class: the first by ticker
            by_class[cls] = (ticker, close)
    if not by_class:
        return None
    parts, total, estimated = [], 0, False
    for cls in ("ordinary", "preferred"):
        count = shares[cls] - shares[f"{cls}_treasury"]
        if count <= 0:
            continue
        own = by_class.get(cls)
        ticker, close = own or next(iter(by_class.values()))
        estimated = estimated or own is None
        total += close.close_cents * count
        parts.append(messages.RANK_NOTE_CAP_PART.format(
            ticker=ticker, price=messages.format_brl(close.close_cents), date=close.date, source=close.source,
            shares=messages.format_decimal(count, 0), cls=messages.RANK_SHARE_CLASSES[cls],
            estimated=messages.RANK_NOTE_CAP_ESTIMATED if own is None else ""))
    if not parts:
        return None
    return MarketCap(total, messages.RANK_NOTE_CAP.format(cap=messages.format_brl(total), parts=" + ".join(parts),
                                                          source=_shares_source(shares)), estimated)


def build_stock_inputs(statements: list, shares: list, closes: dict[str, tuple[str, Close]] | None,
                       settings: dict, today: date) -> tuple[AssetInputs, MarketCap | None]:
    """Inputs of a universe company (the stock analyst's statement inputs plus P/E and P/B) and its market value.

    `statements`: universe_company_statements rows (any order); `shares`: universe_company_shares rows;
    `closes`: {ticker: (security, Close)} of its ON/PN tickers, or None when no price was fetched.
    """
    rows = sorted(statements, key=lambda r: (r["reference_date"], r["period_type"]))
    out = stock_inputs.statement_inputs(rows, settings, today, AssetInputs())
    if not rows or out.stale:
        return out, None
    latest_row = rows[-1]
    latest = date.fromisoformat(latest_row["reference_date"])

    def missing(note: str) -> tuple[AssetInputs, None]:
        for name in STOCK_PRICE_INPUTS:
            out.values[name] = InputValue(name, None, note=note)
        return out, None

    usable = [s for s in shares if s["reference_date"] <= latest_row["reference_date"]]
    if not usable:
        return missing(messages.RANK_NOTE_NO_SHARES)
    share_row = max(usable, key=lambda s: (s["reference_date"], s["period_type"]))
    if closes is None:
        return missing(messages.RANK_NOTE_MISSING["pe"])
    fresh = {t: (sec, c) for t, (sec, c) in closes.items()
             if (today - date.fromisoformat(c.date)).days <= settings["price_max_age_days"]}
    for _, close in closes.values():
        if (today - date.fromisoformat(close.date)).days > settings["price_max_age_days"]:
            out.stale.append(("price", close.date))
    cap = market_cap(share_row, fresh)
    if cap is None:
        return missing(messages.RANK_NOTE_NO_PRICE)

    src = stock_inputs._source(latest_row)
    ni = ttm.ttm_at(ttm.index_statements(rows), latest, "net_income_cents")
    equity = latest_row["equity_cents"]
    if ni is not None and ni > 0:
        out.values["pe"] = InputValue("pe", cap.cents / ni, latest.isoformat(), note=messages.RANK_NOTE_PE.format(
            cap=cap.note, ni=messages.format_brl(int(round(ni))), source=src))
    else:
        out.values["pe"] = InputValue("pe", None, note=messages.RANK_NOTE_PE_LOSS.format(
            ni=messages.UI_NONE if ni is None else messages.format_brl(int(round(ni))), source=src))
    if equity and equity > 0:
        out.values["pb"] = InputValue("pb", cap.cents / equity, latest.isoformat(), note=messages.RANK_NOTE_PB.format(
            cap=cap.note, equity=messages.format_brl(equity), source=src))
    return out, cap
