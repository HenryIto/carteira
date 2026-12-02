"""Tesouro Direto price/rate history (Tesouro Transparente CSV)."""

from __future__ import annotations

import csv
import io
import sqlite3
import urllib.error
from datetime import date, timedelta
from typing import Callable

from .. import messages
from .common import (CollectorError, CollectorResult, fetch_bytes, latest, now_iso,
                     parse_br_date, parse_br_number, to_cents)

SOURCE = "tesouro-transparente"
REQUIRED = ("Tipo Titulo", "Data Vencimento", "Data Base", "Taxa Compra Manha",
            "Taxa Venda Manha", "PU Compra Manha", "PU Venda Manha")


def _cents(text: str) -> int | None:
    value = parse_br_number(text)
    return None if value is None else to_cents(value)


def parse_csv(payload: bytes, since: str) -> list[tuple]:
    """Rows with Data Base > `since` (ISO), as DB tuples (without source/fetched_at)."""
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = payload.decode("latin-1")
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    missing = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
    if missing:
        raise CollectorError(messages.UPDATE_MISSING_COLUMNS.format(columns=", ".join(missing)))
    rows = []
    try:
        for r in reader:
            day = parse_br_date(r["Data Base"])
            if day <= since:
                continue
            rows.append((r["Tipo Titulo"].strip(), parse_br_date(r["Data Vencimento"]), day,
                         parse_br_number(r["Taxa Compra Manha"]),
                         parse_br_number(r["Taxa Venda Manha"]),
                         _cents(r["PU Compra Manha"]), _cents(r["PU Venda Manha"])))
    except (ValueError, TypeError, AttributeError) as exc:
        raise CollectorError(messages.UPDATE_BAD_PAYLOAD.format(detail=exc)) from None
    return rows


def collect(conn: sqlite3.Connection, sources: dict, fetch: Callable[[str], bytes] = fetch_bytes,
            today: date | None = None) -> CollectorResult:
    cfg = sources["treasury"]
    result = CollectorResult("treasury")
    since = latest(conn, "SELECT MAX(date) FROM treasury_bonds")
    if since is None:  # first run: keep rows from the configured start date on
        since = (date.fromisoformat(cfg["start_date"]) - timedelta(days=1)).isoformat()
    try:
        rows = parse_csv(fetch(cfg["csv_url"]), since)
    except CollectorError as exc:
        result.failures.append(str(exc))
        return result
    except (urllib.error.URLError, OSError) as exc:
        result.failures.append(messages.UPDATE_NETWORK_ERROR.format(detail=exc))
        return result
    fetched_at = now_iso()
    with conn:
        conn.executemany(
            "INSERT INTO treasury_bonds (bond_name, maturity_date, date, buy_rate, sell_rate, "
            "buy_price_cents, sell_price_cents, source, fetched_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (bond_name, maturity_date, date) DO UPDATE SET "
            "buy_rate = excluded.buy_rate, sell_rate = excluded.sell_rate, "
            "buy_price_cents = excluded.buy_price_cents, "
            "sell_price_cents = excluded.sell_price_cents, "
            "source = excluded.source, fetched_at = excluded.fetched_at",
            [r + (SOURCE, fetched_at) for r in rows],
        )
    result.added = len(rows)
    return result
