"""CNPJ / CVM code of each asset (needed to collect CVM open data)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from .. import db, messages
from .common import Outcome


@dataclass(frozen=True)
class MissingId:
    asset_id: int
    ticker: str
    asset_class: str                     # 'stock' or 'fii'
    cnpj: str | None
    cvm_code: str | None


def missing_ids(conn: sqlite3.Connection) -> list[MissingId]:
    """Stocks/FIIs the CVM collector cannot match (same rule as its 'set-id' warning).

    A FII needs a CNPJ; a stock needs a CNPJ or a CVM code.
    """
    rows = conn.execute(
        "SELECT id, ticker, asset_class, cnpj, cvm_code FROM assets "
        "WHERE asset_class IN ('stock', 'fii') AND ticker IS NOT NULL "
        "AND COALESCE(cnpj, '') = '' AND NOT (asset_class = 'stock' AND COALESCE(cvm_code, '') != '') "
        "ORDER BY asset_class, ticker").fetchall()
    return [MissingId(r["id"], r["ticker"], r["asset_class"], r["cnpj"], r["cvm_code"]) for r in rows]


def set_ids(conn: sqlite3.Connection, ticker: str, cnpj: str | None, cvm_code: str | None) -> Outcome:
    """Validate and store the identifiers given (None = unchanged); same rules as `carteira set-id`."""
    if cnpj is None and cvm_code is None:
        return Outcome(False, messages.SET_ID_NOTHING)
    if cnpj is not None:
        try:
            db.normalize_cnpj(cnpj)
        except ValueError:
            return Outcome(False, messages.ERR_INVALID_CNPJ.format(value=cnpj))
    if cvm_code is not None:
        try:
            db.normalize_cvm_code(cvm_code)
        except ValueError:
            return Outcome(False, messages.ERR_INVALID_CVM_CODE.format(value=cvm_code))
    try:
        db.set_asset_ids(conn, ticker, cnpj, cvm_code)
    except LookupError:
        return Outcome(False, messages.ERR_UNKNOWN_TICKER.format(ticker=ticker))
    return Outcome(True, messages.SET_ID_DONE.format(ticker=ticker))
