"""CSV import. Format documented in docs/csv_format.md."""

from __future__ import annotations

import csv
import sqlite3
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path

from . import db, messages

REQUIRED_COLUMNS = ("name", "asset_class", "as_of_date")
COLUMNS = (
    "ticker", "name", "asset_class", "sector", "quantity", "avg_price", "as_of_date",
    "issuer", "index_type", "rate", "maturity_date", "invested_amount",
)


class RowError(ValueError):
    """A row-level validation problem (message is pt-BR)."""


@dataclass
class ImportResult:
    imported: int = 0
    errors: list[tuple[int, str]] = field(default_factory=list)  # (line, message)


def _text(row: dict, key: str) -> str | None:
    value = (row.get(key) or "").strip()
    return value or None


def _required(row: dict, key: str) -> str:
    value = _text(row, key)
    if value is None:
        raise RowError(messages.ERR_MISSING_FIELD.format(field=key))
    return value


def _decimal(value: str, key: str) -> Decimal:
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise RowError(messages.ERR_INVALID_NUMBER.format(field=key, value=value)) from None
    if not number.is_finite():
        raise RowError(messages.ERR_INVALID_NUMBER.format(field=key, value=value))
    return number


def _cents(value: str, key: str) -> int:
    number = _decimal(value, key)
    if number < 0:
        raise RowError(messages.ERR_NEGATIVE.format(field=key))
    return int((number * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _iso_date(value: str, key: str) -> str:
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        parsed = None
    if parsed is None or parsed.isoformat() != value:
        raise RowError(messages.ERR_INVALID_DATE.format(field=key, value=value))
    return value


def parse_row(row: dict) -> dict:
    """Validate one CSV row and return normalized values (money in cents)."""
    asset_class = _required(row, "asset_class").lower()
    if asset_class not in db.ASSET_CLASSES:
        raise RowError(messages.ERR_INVALID_CLASS.format(
            value=asset_class, allowed=", ".join(db.ASSET_CLASSES)))
    name = _required(row, "name")
    ticker = _text(row, "ticker")
    is_fixed = asset_class == "fixed_income"
    if not is_fixed and ticker is None:
        raise RowError(messages.ERR_MISSING_FIELD.format(field="ticker"))
    as_of_date = _iso_date(_required(row, "as_of_date"), "as_of_date")

    parsed = {
        "ticker": ticker.upper() if ticker else None,
        "name": name,
        "asset_class": asset_class,
        "sector": _text(row, "sector"),
        "as_of_date": as_of_date,
        "issuer": None, "index_type": None, "rate": None,
        "maturity_date": None, "invested_amount": None,
    }

    if is_fixed:
        invested = _cents(_required(row, "invested_amount"), "invested_amount")
        index_type = _required(row, "index_type").upper()
        if index_type not in db.INDEX_TYPES:
            raise RowError(messages.ERR_INVALID_INDEX.format(
                value=index_type, allowed=", ".join(db.INDEX_TYPES)))
        rate = _decimal(_required(row, "rate"), "rate")
        if rate < 0:
            raise RowError(messages.ERR_NEGATIVE.format(field="rate"))
        parsed.update(
            issuer=_required(row, "issuer"),
            index_type=index_type,
            rate=float(rate),
            maturity_date=_iso_date(_required(row, "maturity_date"), "maturity_date"),
            invested_amount=invested,
            quantity=1.0,
            avg_price=invested,
        )
    else:
        quantity = _decimal(_required(row, "quantity"), "quantity")
        if quantity <= 0:
            raise RowError(messages.ERR_NOT_POSITIVE.format(field="quantity"))
        parsed.update(
            quantity=float(quantity),
            avg_price=_cents(_required(row, "avg_price"), "avg_price"),
        )
    return parsed


def import_csv(conn: sqlite3.Connection, path: str | Path) -> ImportResult:
    """Import a CSV; invalid rows are reported with their line number, not fatal.

    Idempotent: assets are keyed by ticker (or name for fixed income) and positions
    by (asset, as_of_date), so re-importing the same file changes nothing.
    """
    result = ImportResult()
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise RowError(messages.IMPORT_EMPTY_FILE)
        reader.fieldnames = [(n or "").strip().lower() for n in reader.fieldnames]
        missing = [c for c in REQUIRED_COLUMNS if c not in reader.fieldnames]
        if missing:
            raise RowError(messages.IMPORT_MISSING_COLUMNS.format(columns=", ".join(missing)))

        with conn:
            for row in reader:
                line = reader.line_num
                try:
                    if None in row or None in row.values():
                        raise RowError(messages.ERR_UNEXPECTED_COLUMNS)
                    data = parse_row(row)
                    asset_id = db.upsert_asset(
                        conn, data["ticker"], data["name"], data["asset_class"], data["sector"])
                    db.upsert_position(
                        conn, asset_id, data["quantity"], data["avg_price"], data["as_of_date"],
                        data["issuer"], data["index_type"], data["rate"],
                        data["maturity_date"], data["invested_amount"])
                    result.imported += 1
                except (RowError, db.AssetConflictError) as exc:
                    result.errors.append((line, str(exc)))
    return result
