"""Analysis: run the analysts, latest ranking per class, asset drill-down and fixed income manual fields."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from .. import db, messages
from ..analysis import runner
from ..analysis.config import ConfigError, load_analyst
from ..analysis.fi_inputs import rating_value
from ..analysis.registry import ANALYST_ORDER, SPECS
from .alerts import blocking_codes
from .common import Outcome

LIQUIDITY_VALUES = db.LIQUIDITY_VALUES  # re-exported for the UI (pages never import the DB layer)

RANKED_CLASSES = ("stock", "fii", "fixed_income", "fund")   # display order; funds are never scored


@dataclass(frozen=True)
class RunOutcome:
    ok: bool
    runs: dict[str, int]                 # asset class -> analysis run id (classes with assets)
    scored: int                          # assets scored in this run
    error: str | None = None             # pt-BR (invalid analyst config)


def run_all(conn: sqlite3.Connection, today: date | None = None) -> RunOutcome:
    """Score every stock, FII and fixed income asset (same as `carteira analyze` without a ticker)."""
    runs, scored = {}, 0
    for name in ANALYST_ORDER:
        try:
            analyst = load_analyst(name)
        except ConfigError as exc:
            return RunOutcome(False, runs, scored, messages.ANALYSIS_CONFIG_ERROR.format(detail=exc))
        if not runner.class_assets(conn, SPECS[name].asset_class):
            continue
        run_id, score_ids = runner.analyze(conn, analyst, today=today)
        runs[SPECS[name].asset_class] = run_id
        scored += len(score_ids)
    return RunOutcome(True, runs, scored)


# --- ranking ---------------------------------------------------------------------
@dataclass(frozen=True)
class AlertInfo:
    code: str
    message: str                         # pt-BR text stored by the analyst
    blocking: bool                       # excludes the asset from contributions


@dataclass(frozen=True)
class RankRow:
    asset_id: int
    label: str
    sector: str | None
    score: float | None
    coverage: float | None
    # rated | not_rated | no_criteria_set | unsupported_sector | unsupported_class | not_analyzed
    status: str
    alerts: tuple[AlertInfo, ...]
    run_id: int | None
    run_at: str | None

    @property
    def rated(self) -> bool:
        return self.status == "rated"


@dataclass(frozen=True)
class ClassRanking:
    asset_class: str
    rows: tuple[RankRow, ...]


def _alerts(conn: sqlite3.Connection, score_id: int, blocking: set[str]) -> tuple[AlertInfo, ...]:
    return tuple(AlertInfo(a["code"], a["message"], a["code"] in blocking) for a in runner.alerts_of(conn, score_id))


def rankings(conn: sqlite3.Connection) -> list[ClassRanking]:
    """Latest score of every asset, ranked per class (best first, unrated last). Empty classes omitted."""
    blocking = blocking_codes()
    rows = conn.execute(
        "SELECT a.id, COALESCE(a.ticker, a.name) AS label, a.asset_class, a.sector, s.id AS score_id, "
        "s.total_score, s.coverage, s.status, s.reason, s.run_id, r.run_at "
        "FROM assets a LEFT JOIN analysis_scores s ON s.id = "
        "  (SELECT MAX(id) FROM analysis_scores WHERE asset_id = a.id) "
        "LEFT JOIN analysis_runs r ON r.id = s.run_id "
        "ORDER BY s.total_score IS NULL, s.total_score DESC, label").fetchall()
    out = []
    for asset_class in RANKED_CLASSES:
        items = []
        for r in rows:
            if r["asset_class"] != asset_class:
                continue
            if asset_class == "fund":
                status = "unsupported_class"
            elif r["score_id"] is None:
                status = "not_analyzed"
            else:
                status = r["reason"] or r["status"]
            items.append(RankRow(r["id"], r["label"], r["sector"], r["total_score"], r["coverage"], status,
                                 _alerts(conn, r["score_id"], blocking) if r["score_id"] else (),
                                 r["run_id"], r["run_at"]))
        if items:
            out.append(ClassRanking(asset_class, tuple(items)))
    return out


# --- drill-down (same content as `carteira explain`) ---------------------------------
@dataclass(frozen=True)
class CriterionRow:
    input_name: str                      # labels in messages.CRITERION_LABELS
    value: float | None
    score: float | None
    weight: float
    stale: bool
    document: str | None                 # source PDF (indicator criteria)
    page: int | None
    note: str                            # pt-BR: numbers and sources used (CVM file + month, price date, rates...)


@dataclass(frozen=True)
class HistoryPoint:
    run_id: int
    run_at: str
    score: float | None


@dataclass(frozen=True)
class Explanation:
    asset_id: int
    label: str
    asset_class: str
    sector: str | None
    run_id: int
    run_at: str
    criteria_set: str | None
    config_hash: str
    score: float | None
    coverage: float
    status: str                          # as in RankRow.status
    criteria: tuple[CriterionRow, ...]
    alerts: tuple[AlertInfo, ...]
    history: tuple[HistoryPoint, ...]    # every run of this asset, oldest first


def explain(conn: sqlite3.Connection, asset_id: int) -> Explanation | None:
    asset = conn.execute("SELECT * FROM assets WHERE id = ?", (asset_id,)).fetchone()
    if asset is None:
        return None
    score = conn.execute(
        "SELECT s.*, r.run_at, r.config_hash FROM analysis_scores s JOIN analysis_runs r ON r.id = s.run_id "
        "WHERE s.asset_id = ? ORDER BY s.run_id DESC, s.id DESC LIMIT 1", (asset_id,)).fetchone()
    if score is None:
        return None
    criteria = tuple(CriterionRow(c["input_name"], c["input_value"], c["score"], c["weight"], bool(c["stale"]),
                                  c["document"], c["source_page"], c["source_note"])
                     for c in runner.criteria_of(conn, score["id"]))
    history = tuple(HistoryPoint(h["run_id"], h["run_at"], h["total_score"]) for h in conn.execute(
        "SELECT s.run_id, r.run_at, s.total_score FROM analysis_scores s JOIN analysis_runs r ON r.id = s.run_id "
        "WHERE s.asset_id = ? ORDER BY s.run_id, s.id", (asset_id,)))
    return Explanation(asset_id, asset["ticker"] or asset["name"], asset["asset_class"], asset["sector"],
                       score["run_id"], score["run_at"], score["criteria_set"], score["config_hash"],
                       score["total_score"], score["coverage"], score["reason"] or score["status"], criteria,
                       _alerts(conn, score["id"], blocking_codes()), history)


# --- fixed income manual fields (same as `carteira set-fi`) ----------------------------
@dataclass(frozen=True)
class FixedIncomeFields:
    asset_id: int
    name: str
    issuer: str | None
    as_of_date: str
    credit_rating: str | None
    fgc_covered: bool | None
    liquidity: str | None                # daily | at_maturity | None


def fixed_income_positions(conn: sqlite3.Connection) -> list[FixedIncomeFields]:
    """Latest position of each fixed income asset with its manual fields."""
    out = []
    for p in db.latest_positions(conn):
        if p["asset_class"] != "fixed_income":
            continue
        fgc = p["fgc_covered"]
        out.append(FixedIncomeFields(p["asset_id"], p["name"], p["issuer"], p["as_of_date"], p["credit_rating"],
                                     None if fgc is None else bool(fgc), p["liquidity"]))
    return sorted(out, key=lambda f: f.name)


def _rating_scale() -> dict:
    try:
        return load_analyst("fixed_income").settings.get("rating_scale", {})
    except ConfigError:
        return {}


def set_fixed_income(conn: sqlite3.Connection, asset_id: int, rating: str | None = None,
                     fgc_covered: bool | None = None, liquidity: str | None = None) -> Outcome:
    """Validate and store the manual fields given (None = unchanged) on the asset's latest position."""
    asset = conn.execute("SELECT * FROM assets WHERE id = ?", (asset_id,)).fetchone()
    if asset is None or asset["asset_class"] != "fixed_income":
        return Outcome(False, messages.SET_FI_NOT_FOUND.format(key=asset_id))
    rating = (rating or "").strip() or None
    if rating is None and fgc_covered is None and liquidity is None:
        return Outcome(False, messages.UI_FI_NOTHING)
    if rating is not None:
        scale = _rating_scale()
        if len(rating) > 10 or (scale and rating_value(rating, scale) is None):
            return Outcome(False, messages.UI_FI_BAD_RATING.format(value=rating, allowed=", ".join(scale)))
    if liquidity is not None and liquidity not in db.LIQUIDITY_VALUES:
        return Outcome(False, messages.UI_FI_BAD_LIQUIDITY.format(value=liquidity))
    if not db.set_fixed_income_fields(conn, asset_id, rating, fgc_covered, liquidity):
        return Outcome(False, messages.SET_FI_NO_POSITION.format(key=asset["name"]))
    return Outcome(True, messages.SET_FI_DONE.format(name=asset["name"]))
