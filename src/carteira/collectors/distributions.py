"""Cash distributions per share (dividends, JCP, FII income) for B3 tickers.

Market data used ONLY to compute total returns in the backtest; the analysts never read it.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from .. import messages
from .common import CollectorResult, now_iso
from .prices import ProviderError, tracked_tickers


@dataclass(frozen=True)
class Distribution:
    ex_date: str            # ISO 8601
    amount_cents: float     # per share, gross


class DistributionProvider(Protocol):
    source: str

    def fetch(self, ticker: str, start: date) -> list[Distribution]:
        """Distributions of B3 `ticker` (no suffix) with ex_date >= start."""
        ...


class YFinanceDistributions:
    """Yahoo Finance via yfinance (Ticker.dividends: gross amount per share, by ex-date)."""

    source = "yfinance"

    def __init__(self, suffix: str = ".SA"):
        self.suffix = suffix

    def fetch(self, ticker: str, start: date) -> list[Distribution]:
        import yfinance as yf  # imported lazily: keeps module import cheap and testable

        logging.getLogger("yfinance").setLevel(logging.CRITICAL)
        try:
            series = yf.Ticker(ticker + self.suffix).dividends
        except Exception as exc:  # yfinance raises many unrelated exception types
            raise ProviderError(messages.UPDATE_NETWORK_ERROR.format(detail=exc)) from None
        if series is None:        # yfinance returns None (instead of raising) when the request failed
            raise ProviderError(messages.UPDATE_NETWORK_ERROR.format(detail=messages.UPDATE_NO_PROVIDER_ANSWER))
        out = []
        for idx, amount in series.items():
            day = idx.date().isoformat()
            if day >= start.isoformat() and float(amount) > 0:
                out.append(Distribution(day, round(float(amount) * 100, 6)))
        return out


def collect(conn: sqlite3.Connection, sources: dict,
            provider: DistributionProvider | None = None) -> CollectorResult:
    cfg = sources.get("distributions", {})
    suffix = sources.get("prices", {}).get("ticker_suffix", ".SA")
    provider = provider or YFinanceDistributions(suffix)
    start = date.fromisoformat(cfg.get("start_date", sources.get("prices", {}).get("start_date", "2016-01-01")))
    result = CollectorResult("distributions")
    for asset_id, ticker in tracked_tickers(conn):
        try:
            rows = provider.fetch(ticker, start)
        except ProviderError as exc:
            result.failures.append(f"{ticker}: {exc}")
            continue
        before = conn.execute("SELECT COUNT(*) FROM distributions WHERE asset_id = ? AND source = ?",
                              (asset_id, provider.source)).fetchone()[0]
        fetched_at = now_iso()
        with conn:
            conn.executemany(
                "INSERT INTO distributions (asset_id, ex_date, amount_cents, source, fetched_at) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT (asset_id, ex_date, source) DO UPDATE SET "
                "amount_cents = excluded.amount_cents, fetched_at = excluded.fetched_at",
                [(asset_id, r.ex_date, r.amount_cents, provider.source, fetched_at) for r in rows])
        after = conn.execute("SELECT COUNT(*) FROM distributions WHERE asset_id = ? AND source = ?",
                             (asset_id, provider.source)).fetchone()[0]
        result.added += after - before
    return result
