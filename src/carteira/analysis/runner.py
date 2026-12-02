"""Runs an analyst over assets, stores every run (history) and reads results back."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from .. import messages
from . import alerts as alerts_mod
from .config import Analyst
from .inputs import build_inputs
from .scoring import score_asset


def fii_assets(conn: sqlite3.Connection, ticker: str | None = None) -> list[sqlite3.Row]:
    sql = "SELECT * FROM assets WHERE asset_class = 'fii' AND ticker IS NOT NULL"
    params: tuple = ()
    if ticker:
        sql += " AND ticker = ?"
        params = (ticker,)
    return conn.execute(sql + " ORDER BY ticker", params).fetchall()


def analyze(conn: sqlite3.Connection, analyst: Analyst, ticker: str | None = None,
            today: date | None = None) -> tuple[int, list[int]]:
    """Score the FIIs (or one asset) and store the run. Returns (run_id, score ids)."""
    today = today or date.today()
    assets = fii_assets(conn, ticker)
    with conn:
        run_id = conn.execute("INSERT INTO analysis_runs (run_at, config_hash) VALUES (?, ?)",
                              (datetime.now().isoformat(timespec="seconds"),
                               analyst.config_hash)).lastrowid
        score_ids = [_analyze_asset(conn, analyst, run_id, a, today) for a in assets]
    return run_id, score_ids


def _analyze_asset(conn, analyst: Analyst, run_id: int, asset: sqlite3.Row, today: date) -> int:
    set_name = analyst.criteria_set_for(asset["sector"])
    inputs = build_inputs(conn, asset, analyst.settings, today)
    if set_name is None:
        cur = conn.execute(
            "INSERT INTO analysis_scores (run_id, asset_id, analyst, criteria_set, total_score, "
            "coverage, status) VALUES (?, ?, ?, NULL, NULL, 0, 'no_criteria_set')",
            (run_id, asset["id"], analyst.name))
        return cur.lastrowid
    result = score_asset(analyst.criteria[set_name], inputs.values, analyst.settings["min_coverage"])
    cur = conn.execute(
        "INSERT INTO analysis_scores (run_id, asset_id, analyst, criteria_set, total_score, "
        "coverage, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (run_id, asset["id"], analyst.name, set_name, result.total, result.coverage, result.status))
    score_id = cur.lastrowid
    for r in result.criteria:
        conn.execute(
            "INSERT INTO analysis_criteria (score_id, name, input_name, input_value, score, weight, "
            "indicator_id, source_page, source_note, stale) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (score_id, r.criterion.name, r.criterion.input, r.value, r.score, r.criterion.weight,
             r.indicator_id, r.source_page, r.note, int(r.stale)))
    for alert in alerts_mod.evaluate(inputs, analyst.alerts):
        conn.execute("INSERT INTO analysis_alerts (score_id, code, message) VALUES (?, ?, ?)",
                     (score_id, alert.code, messages.format_alert(alert.code, alert.params)))
    return score_id


def run_scores(conn: sqlite3.Connection, run_id: int) -> list[sqlite3.Row]:
    """Scores of a run with ticker/sector, ranked: best total first, unrated last."""
    return conn.execute(
        "SELECT s.*, a.ticker, a.sector FROM analysis_scores s JOIN assets a ON a.id = s.asset_id "
        "WHERE s.run_id = ? ORDER BY s.total_score IS NULL, s.total_score DESC, a.ticker",
        (run_id,)).fetchall()


def alerts_of(conn: sqlite3.Connection, score_id: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM analysis_alerts WHERE score_id = ? ORDER BY id",
                        (score_id,)).fetchall()


def latest_score(conn: sqlite3.Connection, ticker: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT s.*, a.ticker, a.sector, r.run_at, r.config_hash FROM analysis_scores s "
        "JOIN assets a ON a.id = s.asset_id JOIN analysis_runs r ON r.id = s.run_id "
        "WHERE a.ticker = ? ORDER BY s.run_id DESC LIMIT 1", (ticker,)).fetchone()


def criteria_of(conn: sqlite3.Connection, score_id: int) -> list[sqlite3.Row]:
    """Criteria of a score with the source document name (when an indicator was used)."""
    return conn.execute(
        "SELECT c.*, d.original_filename AS document FROM analysis_criteria c "
        "LEFT JOIN indicators i ON i.id = c.indicator_id "
        "LEFT JOIN documents d ON d.id = i.document_id WHERE c.score_id = ? ORDER BY c.id",
        (score_id,)).fetchall()
