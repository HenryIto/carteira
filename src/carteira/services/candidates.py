"""Candidates for new contributions (assets without a position that may receive money)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from .. import db, messages
from ..analysis import runner as analysis_runner
from . import universe
from .common import Outcome


@dataclass(frozen=True)
class Candidate:
    asset_id: int
    label: str
    asset_class: str
    sector: str | None
    has_position: bool


def list_candidates(conn: sqlite3.Connection) -> list[Candidate]:
    rows = conn.execute(
        "SELECT a.id, COALESCE(a.ticker, a.name) AS label, a.asset_class, a.sector, "
        "EXISTS (SELECT 1 FROM positions p WHERE p.asset_id = a.id) AS has_position "
        "FROM assets a WHERE a.is_candidate = 1 ORDER BY a.asset_class, label").fetchall()
    return [Candidate(r["id"], r["label"], r["asset_class"], r["sector"], bool(r["has_position"])) for r in rows]


def remove_candidate(conn: sqlite3.Connection, key: str) -> Outcome:
    asset = analysis_runner.find_asset(conn, key)
    if asset is None:
        return Outcome(False, messages.CANDIDATE_REMOVE_UNKNOWN.format(key=key))
    db.set_candidate(conn, asset["id"], False)
    has_position = any(p["asset_id"] == asset["id"] for p in db.latest_positions(conn))
    return Outcome(True, messages.CANDIDATE_REMOVED.format(label=asset["ticker"] or asset["name"])
                   + (messages.CANDIDATE_HAS_POSITION if has_position else ""))


def add_candidate(conn: sqlite3.Connection, key: str, asset_class: str | None = None,
                  name: str | None = None, sector: str | None = None) -> Outcome:
    """Flag a known asset; an unknown one is created when `asset_class` is given."""
    asset = analysis_runner.find_asset(conn, key)
    if asset is not None:
        db.set_candidate(conn, asset["id"], True)
        return Outcome(True, messages.CANDIDATE_ADDED.format(label=asset["ticker"] or asset["name"]))
    found = universe.lookup(conn, key, typed=False)
    if found is not None and asset_class in (None, found.asset_class):
        return _create_from_universe(conn, found, name, sector)
    if found is not None:
        return Outcome(False, messages.CANDIDATE_CLASS_MISMATCH.format(
            key=found.ticker, given=messages.CLASS_LABELS[asset_class],
            found=messages.CLASS_LABELS[found.asset_class]))
    if not asset_class:
        return Outcome(False, messages.CANDIDATE_UNKNOWN.format(key=key))
    if asset_class not in db.ASSET_CLASSES:
        return Outcome(False, messages.ERR_UNKNOWN_CLASS_CLI.format(
            value=asset_class, allowed=", ".join(db.ASSET_CLASSES)))
    fixed = asset_class == "fixed_income"
    ticker = None if fixed else key.upper()
    name = name or key
    asset_id = db.upsert_asset(conn, ticker, name, asset_class, sector)
    db.set_candidate(conn, asset_id, True)
    return Outcome(True, messages.CANDIDATE_CREATED.format(label=ticker or name,
                                                           class_name=messages.CLASS_LABELS[asset_class]))


def _create_from_universe(conn: sqlite3.Connection, item: universe.UniverseItem, name: str | None,
                          sector: str | None) -> Outcome:
    """New candidate with class, name, CNPJ, CVM code and sector from the CVM registration (user values win)."""
    asset_id = db.upsert_asset(conn, item.ticker, name or item.name, item.asset_class,
                              sector or universe.sector_for(item))
    conn.execute("UPDATE assets SET cnpj = ?, cvm_code = ? WHERE id = ?", (item.cnpj, item.cvm_code, asset_id))
    db.set_candidate(conn, asset_id, True)
    return Outcome(True, messages.CANDIDATE_CREATED_FROM_UNIVERSE.format(
        label=item.ticker, class_name=messages.CLASS_LABELS[item.asset_class], name=name or item.name))
