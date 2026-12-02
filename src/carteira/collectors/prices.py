"""Daily closing prices for B3 tickers held in the assets table."""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from .. import messages
from .common import CollectorResult, day_after, now_iso, to_cents


class ProviderError(Exception):
    """Provider could not deliver data (message is pt-BR)."""


@dataclass(frozen=True)
class PriceBar:
    date: str        # ISO 8601
    close_cents: int


class PriceProvider(Protocol):
    source: str

    def fetch(self, ticker: str, start: date, end: date) -> list[PriceBar]:
        """Closing prices for B3 `ticker` (no suffix) with start <= date <= end."""
        ...


class YFinanceProvider:
    """Yahoo Finance via yfinance; B3 tickers use the '.SA' suffix. Raw (unadjusted) close."""

    source = "yfinance"

    def __init__(self, suffix: str = ".SA"):
        self.suffix = suffix

    def fetch(self, ticker: str, start: date, end: date) -> list[PriceBar]:
        import yfinance as yf  # imported lazily: keeps module import cheap and testable

        logging.getLogger("yfinance").setLevel(logging.CRITICAL)  # we report errors ourselves

        try:
            # yfinance's `end` is exclusive
            frame = yf.Ticker(ticker + self.suffix).history(
                start=start.isoformat(), end=(end.fromordinal(end.toordinal() + 1)).isoformat(),
                auto_adjust=False)
        except Exception as exc:  # yfinance raises many unrelated exception types
            raise ProviderError(messages.UPDATE_NETWORK_ERROR.format(detail=exc)) from None
        return [PriceBar(idx.date().isoformat(), to_cents(float(close)))
                for idx, close in frame["Close"].dropna().items()] if "Close" in frame else []


def tracked_tickers(conn: sqlite3.Connection) -> list[tuple[int, str]]:
    return [(r["id"], r["ticker"]) for r in conn.execute(
        "SELECT id, ticker FROM assets WHERE ticker IS NOT NULL "
        "AND asset_class IN ('stock', 'fii', 'fund') ORDER BY ticker")]


def collect(conn: sqlite3.Connection, sources: dict, provider: PriceProvider | None = None,
            today: date | None = None) -> CollectorResult:
    cfg = sources["prices"]
    provider = provider or YFinanceProvider(cfg.get("ticker_suffix", ".SA"))
    today = today or date.today()
    result = CollectorResult("prices")
    for asset_id, ticker in tracked_tickers(conn):
        last = conn.execute("SELECT MAX(date) FROM prices WHERE asset_id = ?",
                            (asset_id,)).fetchone()[0]
        start = day_after(last, cfg["start_date"])
        if start > today:
            continue
        try:
            bars = provider.fetch(ticker, start, today)
        except ProviderError as exc:
            result.failures.append(f"{ticker}: {exc}")
            continue
        bars = [b for b in bars if b.date >= start.isoformat()]
        if not bars and last is None:  # never had data: most likely an unknown ticker
            result.failures.append(f"{ticker}: {messages.UPDATE_NO_PRICE_DATA}")
            continue
        fetched_at = now_iso()
        with conn:
            conn.executemany(
                "INSERT INTO prices (asset_id, date, close_cents, source, fetched_at) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT (asset_id, date) DO UPDATE SET "
                "close_cents = excluded.close_cents, source = excluded.source, "
                "fetched_at = excluded.fetched_at",
                [(asset_id, b.date, b.close_cents, provider.source, fetched_at) for b in bars],
            )
        result.added += len(bars)
    return result
