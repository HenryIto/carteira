"""Runs an analyst over assets, stores every run (history) and reads results back."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from .. import messages
from .alerts import Alert
from .config import Analyst
from .registry import SPECS
from .scoring import AssetScore, score_asset


def find_asset(conn: sqlite3.Connection, key: str) -> sqlite3.Row | None:
    """Asset by ticker, else by name, else by numeric id (fixed income has no ticker)."""
    row = conn.execute("SELECT * FROM assets WHERE ticker = ?", (key,)).fetchone()
    if row is None:
        row = conn.execute("SELECT * FROM assets WHERE name = ?", (key,)).fetchone()
    if row is None and key.isdigit():
        row = conn.execute("SELECT * FROM assets WHERE id = ?", (int(key),)).fetchone()
    return row


def class_assets(conn: sqlite3.Connection, asset_class: str, key: str | None = None) -> list[sqlite3.Row]:
    rows = conn.execute("SELECT * FROM assets WHERE asset_class = ? ORDER BY COALESCE(ticker, name)",
                        (asset_class,)).fetchall()
    if key is None:
        return rows
    wanted = find_asset(conn, key)
    return [r for r in rows if wanted is not None and r["id"] == wanted["id"]]


def analyze(conn: sqlite3.Connection, analyst: Analyst, ticker: str | None = None,
            today: date | None = None) -> tuple[int, list[int]]:
    """Score the assets of the analyst's class (or one asset) and store the run.

    `ticker` may be a ticker, a name or an asset id. Returns (run_id, score ids).
    """
    today = today or date.today()
    assets = class_assets(conn, SPECS[analyst.name].asset_class, ticker)
    with conn:
        run_id = conn.execute("INSERT INTO analysis_runs (run_at, config_hash) VALUES (?, ?)",
                              (datetime.now().isoformat(timespec="seconds"),
                               analyst.config_hash)).lastrowid
        score_ids = [_analyze_asset(conn, analyst, run_id, a, today) for a in assets]
    return run_id, score_ids


@dataclass(frozen=True)
class ScoreOutcome:
    """Result of scoring one asset, before anything is stored."""
    status: str                           # rated | not_rated | no_criteria_set
    criteria_set: str | None = None
    result: AssetScore | None = None      # None for unsupported sector / no criteria set
    alerts: tuple[Alert, ...] = ()
    reason: str | None = None             # e.g. unsupported_sector

    @property
    def total(self) -> float | None:
        return self.result.total if self.result else None

    @property
    def coverage(self) -> float:
        return self.result.coverage if self.result else 0.0


def score_one(conn: sqlite3.Connection, analyst: Analyst, asset: sqlite3.Row, today: date,
              pit=None) -> ScoreOutcome:
    """Score one asset without writing anything. `pit` = point-in-time mode (backtest)."""
    spec = SPECS[analyst.name]
    if analyst.is_unsupported_sector(asset["sector"]):
        # Never scored: the criteria do not fit this sector (e.g. banks, insurers).
        return ScoreOutcome("not_rated", reason="unsupported_sector")
    inputs = spec.build_inputs(conn, asset, analyst.settings, today, pit=pit)
    set_name = analyst.criteria_set_for(spec.set_key(asset, inputs))
    if set_name is None:
        return ScoreOutcome("no_criteria_set")
    result = score_asset(analyst.criteria[set_name], inputs.values, analyst.settings["min_coverage"])
    return ScoreOutcome(result.status, set_name, result, tuple(spec.evaluate(inputs, analyst.alerts)))


def _analyze_asset(conn, analyst: Analyst, run_id: int, asset: sqlite3.Row, today: date) -> int:
    outcome = score_one(conn, analyst, asset, today)
    if outcome.reason == "unsupported_sector":
        return conn.execute(
            "INSERT INTO analysis_scores (run_id, asset_id, analyst, criteria_set, total_score, "
            "coverage, status, reason) VALUES (?, ?, ?, NULL, NULL, 0, 'not_rated', "
            "'unsupported_sector')", (run_id, asset["id"], analyst.name)).lastrowid
    if outcome.status == "no_criteria_set":
        cur = conn.execute(
            "INSERT INTO analysis_scores (run_id, asset_id, analyst, criteria_set, total_score, "
            "coverage, status) VALUES (?, ?, ?, NULL, NULL, 0, 'no_criteria_set')",
            (run_id, asset["id"], analyst.name))
        return cur.lastrowid
    set_name, result = outcome.criteria_set, outcome.result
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
    for alert in outcome.alerts:
        conn.execute("INSERT INTO analysis_alerts (score_id, code, message) VALUES (?, ?, ?)",
                     (score_id, alert.code, messages.format_alert(alert.code, alert.params)))
    return score_id


def run_scores(conn: sqlite3.Connection, run_id: int) -> list[sqlite3.Row]:
    """Scores of a run with ticker/sector, ranked: best total first, unrated last."""
    return conn.execute(
        "SELECT s.*, COALESCE(a.ticker, a.name) AS ticker, a.sector FROM analysis_scores s JOIN assets a ON a.id = s.asset_id "
        "WHERE s.run_id = ? ORDER BY s.total_score IS NULL, s.total_score DESC, COALESCE(a.ticker, a.name)",
        (run_id,)).fetchall()


def alerts_of(conn: sqlite3.Connection, score_id: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM analysis_alerts WHERE score_id = ? ORDER BY id",
                        (score_id,)).fetchall()


def latest_score(conn: sqlite3.Connection, key: str) -> sqlite3.Row | None:
    """Latest score of an asset given by ticker, name or id."""
    asset = find_asset(conn, key)
    if asset is None:
        return None
    return conn.execute(
        "SELECT s.*, COALESCE(a.ticker, a.name) AS ticker, a.sector, r.run_at, r.config_hash "
        "FROM analysis_scores s JOIN assets a ON a.id = s.asset_id "
        "JOIN analysis_runs r ON r.id = s.run_id "
        "WHERE a.id = ? ORDER BY s.run_id DESC LIMIT 1", (asset["id"],)).fetchone()


def criteria_of(conn: sqlite3.Connection, score_id: int) -> list[sqlite3.Row]:
    """Criteria of a score with the source document name (when an indicator was used)."""
    return conn.execute(
        "SELECT c.*, d.original_filename AS document FROM analysis_criteria c "
        "LEFT JOIN indicators i ON i.id = c.indicator_id "
        "LEFT JOIN documents d ON d.id = i.document_id WHERE c.score_id = ? ORDER BY c.id",
        (score_id,)).fetchall()
