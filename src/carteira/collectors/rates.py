"""Selic, CDI and IPCA from the Banco Central SGS public API."""

from __future__ import annotations

import json
import sqlite3
import urllib.error
from datetime import date, timedelta
from typing import Callable

from .. import messages
from .common import (CollectorError, CollectorResult, day_after, fetch_bytes, latest,
                     now_iso, parse_br_date)

SOURCE = "bcb-sgs"


def parse_series(payload: bytes) -> list[tuple[str, float]]:
    """SGS JSON -> [(iso_date, value)]. An error object or bad shape raises."""
    try:
        data = json.loads(payload)
        if isinstance(data, dict) and data.get("erro", {}).get("statusCode") == 404:
            return []  # the API answers "not found" for a range with no published values
        if not isinstance(data, list):
            raise ValueError("resposta não é uma lista")
        return [(parse_br_date(item["data"]), float(item["valor"])) for item in data]
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise CollectorError(messages.UPDATE_BAD_PAYLOAD.format(detail=exc)) from None


def _windows(start: date, end: date, years: int) -> list[tuple[date, date]]:
    """Split [start, end] into consecutive windows of at most `years` years."""
    out = []
    while start <= end:
        try:
            stop = start.replace(year=start.year + years) - timedelta(days=1)
        except ValueError:  # Feb 29
            stop = start.replace(year=start.year + years, day=28) - timedelta(days=1)
        stop = min(stop, end)
        out.append((start, stop))
        start = stop + timedelta(days=1)
    return out


def collect(conn: sqlite3.Connection, sources: dict, fetch: Callable[[str], bytes] = fetch_bytes,
            today: date | None = None) -> CollectorResult:
    cfg = sources["rates"]
    today = today or date.today()
    result = CollectorResult("rates")
    for name, code in cfg["series"].items():
        start = day_after(latest(conn, "SELECT MAX(date) FROM rates WHERE name = ?", (name,)),
                          cfg["start_date"])
        if start > today:
            continue
        try:
            rows = {}  # keyed by date: windows never overlap, but be safe
            for win_start, win_end in _windows(start, today, cfg.get("window_years", 9)):
                url = cfg["url_template"].format(
                    code=code, start=win_start.strftime("%d/%m/%Y"),
                    end=win_end.strftime("%d/%m/%Y"))
                try:
                    payload = fetch(url)
                except urllib.error.HTTPError as exc:
                    if exc.code != 404:
                        raise
                    payload = b"[]"  # HTTP 404 = no published values in this range
                rows.update(parse_series(payload))
            rows = sorted(rows.items())
        except CollectorError as exc:
            result.failures.append(f"{name}: {exc}")
            continue
        except (urllib.error.URLError, OSError) as exc:
            result.failures.append(f"{name}: {messages.UPDATE_NETWORK_ERROR.format(detail=exc)}")
            continue
        fetched_at = now_iso()
        with conn:
            conn.executemany(
                "INSERT INTO rates (name, date, value, source, fetched_at) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT (name, date) DO UPDATE SET value = excluded.value, "
                "source = excluded.source, fetched_at = excluded.fetched_at",
                [(name, d, v, SOURCE, fetched_at) for d, v in rows],
            )
        result.added += len(rows)
    return result
