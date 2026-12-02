"""Shared pieces for the data collectors."""

from __future__ import annotations

import sqlite3
import tomllib
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from .. import db

SOURCES_FILE = db.PROJECT_ROOT / "config" / "sources.toml"
USER_AGENT = "carteira/0.1"


class CollectorError(Exception):
    """Expected collector failure (network, bad payload). Message is pt-BR."""


@dataclass
class CollectorResult:
    name: str
    added: int = 0
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)  # non-fatal notices


def load_sources(path: Path | None = None) -> dict:
    with open(SOURCES_FILE if path is None else path, "rb") as fh:
        return tomllib.load(fh)


def fetch_bytes(url: str, timeout: int = 120) -> bytes:
    """HTTP GET. Raises urllib/OS errors; collectors translate them."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def day_after(iso: str | None, default: str) -> date:
    """Day after the latest stored ISO date, or `default` (an ISO date) when nothing is stored."""
    if iso is None:
        return date.fromisoformat(default)
    return date.fromisoformat(iso) + timedelta(days=1)


def parse_br_date(text: str) -> str:
    """'DD/MM/YYYY' -> ISO 'YYYY-MM-DD'."""
    return datetime.strptime(text.strip(), "%d/%m/%Y").date().isoformat()


def parse_br_number(text: str) -> float | None:
    """'1.234,56' or '1234,56' -> float; empty -> None."""
    text = text.strip()
    if not text:
        return None
    return float(text.replace(".", "").replace(",", "."))


def to_cents(value: float) -> int:
    return round(value * 100)


def latest(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> str | None:
    row = conn.execute(sql, params).fetchone()
    return row[0] if row else None
