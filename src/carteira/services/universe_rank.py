"""Market ranking of the CVM universe (candidate search, step 3). Shared by the CLI and the UI.

FIIs only for now. Flow: filters (config/candidates.toml) -> inputs from the CVM monthly report -> score of the
criteria that need no price -> shortlist -> last close (Yahoo Finance) for the shortlist only -> full score with
the FII analyst's criteria and weights (config/analysts/fii.toml). Every run is stored in universe_rank_* tables,
never as asset scores.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from .. import messages, needs, universe_rank
from ..analysis import config as analyst_config
from ..analysis.inputs import cdi_observations
from ..analysis.scoring import score_asset
from ..analysis.universe_inputs import PRICE_INPUTS, Close, build_fii_inputs
from ..collectors import prices
from ..collectors.common import load_sources
from . import universe as universe_service

CLASSES = ("fii",)


class RankError(ValueError):
    """The ranking cannot run (message is pt-BR)."""


@dataclass(frozen=True)
class RankCriterion:
    name: str
    input_name: str
    value: float | None
    score: float | None
    weight: float
    note: str
    stale: bool


@dataclass(frozen=True)
class RankedAsset:
    ticker: str
    cnpj: str
    name: str
    kind: str | None
    criteria_set: str | None
    net_worth_cents: int | None
    pre_score: float | None
    shortlisted: bool
    total: float | None
    coverage: float
    status: str                            # rated | not_rated | no_criteria_set | pre_only
    price_cents: int | None
    price_date: str | None
    price_source: str | None
    holding: str | None                    # None | candidate | registered (already in your assets)
    criteria: tuple[RankCriterion, ...] = ()


@dataclass(frozen=True)
class RankRun:
    id: int
    run_at: str
    asset_class: str
    config_hash: str
    universe_reference: str | None
    ranked: int
    excluded: dict[str, int]
    price_failures: list[str]
    assets: list[RankedAsset]
    min_coverage: float | None = None      # config of the current file (for display); None if unreadable


def _configs():
    try:
        rank_cfg = universe_rank.load_config()
        needs_cfg = needs.load_config()
        analyst = analyst_config.load_analyst("fii")
    except (universe_rank.RankConfigError, needs.NeedsConfigError) as exc:
        raise RankError(str(exc)) from None
    except analyst_config.ConfigError as exc:
        raise RankError(messages.RANK_ANALYST_CFG.format(detail=exc)) from None
    return rank_cfg, needs_cfg, analyst


def _monthly(conn: sqlite3.Connection, cnpj: str) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM universe_fii_monthly WHERE cnpj = ? ORDER BY reference_date",
                                          (cnpj,))]


def run_fii(conn: sqlite3.Connection, today: date | None = None, provider: prices.PriceProvider | None = None,
            fetch_prices: bool = True) -> RankRun:
    """Rank the FIIs of the universe and store the run. `fetch_prices=False` ranks without prices (no network)."""
    today = today or date.today()
    rank_cfg, needs_cfg, analyst = _configs()
    newest = conn.execute("SELECT MAX(reference_date) FROM universe_fii_monthly").fetchone()[0]
    if newest is None:
        raise RankError(messages.UNIVERSE_EMPTY)
    settings = analyst.settings

    excluded = {reason: 0 for reason in universe_rank.EXCLUSIONS}
    kept = []
    for item in universe_service.search(conn, "", "fii", limit=10 ** 9, cfg=needs_cfg):
        fund = conn.execute("SELECT target_public, exclusive FROM universe_fii WHERE cnpj = ?",
                            (item.cnpj,)).fetchone()
        monthly = _monthly(conn, item.cnpj)
        last = monthly[-1] if monthly else None
        facts = universe_rank.FundFacts(item.name, fund["target_public"], bool(fund["exclusive"]),
                                        last["reference_date"] if last else None,
                                        last["net_worth_cents"] if last else None, last["holders"] if last else None)
        reason = universe_rank.exclusion(facts, newest, rank_cfg)
        if reason:
            excluded[reason] += 1
            continue
        label = messages.UNIVERSE_FII_TYPES[item.fii_type] if item.fii_type != "unknown" else None
        kept.append((item, monthly, analyst.criteria_set_for(label)))

    cdi = cdi_observations(conn, today)
    pre = {}
    for item, monthly, set_name in kept:
        if set_name is None:
            continue
        inputs = build_fii_inputs(monthly, None, cdi, settings, today)
        free = [c for c in analyst.criteria[set_name] if c.input not in PRICE_INPUTS]
        pre[item.ticker] = score_asset(free, inputs.values, 0.0).total if free else None

    short, failures, closes = [], [], {}
    if fetch_prices:
        worth = {item.ticker: monthly[-1]["net_worth_cents"] or 0 for item, monthly, _ in kept}
        short = universe_rank.shortlist([(t, s, worth[t]) for t, s in pre.items()], rank_cfg.shortlist_per_class)
        if provider is None:
            provider = prices.YFinanceProvider(load_sources()["prices"].get("ticker_suffix", ".SA"))
        closes, failures = prices.latest_universe_closes(conn, short, provider, today,
                                                         settings["price_max_age_days"])

    config_hash = hashlib.sha256(f"{analyst.config_hash}:{rank_cfg.config_hash}".encode()).hexdigest()
    with conn:
        run_id = conn.execute(
            "INSERT INTO universe_rank_runs (run_at, asset_class, config_hash, universe_reference, ranked, excluded, "
            "price_failures) VALUES (?, 'fii', ?, ?, ?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), config_hash, newest, len(kept), json.dumps(excluded),
             json.dumps(failures, ensure_ascii=False))).lastrowid
        for item, monthly, set_name in kept:
            _store(conn, run_id, item, monthly, set_name, analyst, rank_cfg, cdi, today, pre.get(item.ticker),
                   item.ticker in short, closes.get(item.ticker))
    return latest(conn, run_id=run_id)


def _store(conn, run_id, item, monthly, set_name, analyst, rank_cfg, cdi, today, pre_score, shortlisted, close):
    price = Close(*close) if close else None
    worth = monthly[-1]["net_worth_cents"]
    if set_name is None:
        conn.execute(
            "INSERT INTO universe_rank_scores (run_id, ticker, cnpj, name, kind, criteria_set, net_worth_cents, "
            "pre_score, shortlisted, total_score, coverage, status) "
            "VALUES (?, ?, ?, ?, ?, NULL, ?, NULL, 0, NULL, 0, 'no_criteria_set')",
            (run_id, item.ticker, item.cnpj, item.name, item.fii_type, worth))
        return
    inputs = build_fii_inputs(monthly, price, cdi, analyst.settings, today)
    result = score_asset(analyst.criteria[set_name], inputs.values, rank_cfg.min_coverage)
    status = result.status if shortlisted else "pre_only"
    total = result.total if shortlisted else None
    score_id = conn.execute(
        "INSERT INTO universe_rank_scores (run_id, ticker, cnpj, name, kind, criteria_set, net_worth_cents, "
        "pre_score, shortlisted, total_score, coverage, status, price_cents, price_date, price_source) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (run_id, item.ticker, item.cnpj, item.name, item.fii_type, set_name, worth, pre_score, int(shortlisted),
         total, result.coverage, status, price.close_cents if price else None, price.date if price else None,
         price.source if price else None)).lastrowid
    conn.executemany(
        "INSERT INTO universe_rank_criteria (score_id, name, input_name, input_value, score, weight, source_note, "
        "stale) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [(score_id, r.criterion.name, r.criterion.input, r.value, r.score, r.criterion.weight,
          r.note or messages.RANK_NOTE_MISSING.get(r.criterion.input, messages.RANK_NOTE_NO_DATA), int(r.stale))
         for r in result.criteria])


# --- reading ---------------------------------------------------------------------
_ORDER = ("ORDER BY s.shortlisted DESC, s.status = 'rated' DESC, s.total_score IS NULL, s.total_score DESC, "
          "s.pre_score IS NULL, s.pre_score DESC, s.net_worth_cents DESC, s.ticker")


def latest(conn: sqlite3.Connection, asset_class: str = "fii", run_id: int | None = None) -> RankRun | None:
    """Latest stored run of a class (or run `run_id`), ranked: shortlisted and rated first, best total first."""
    run = (conn.execute("SELECT * FROM universe_rank_runs WHERE id = ?", (run_id,)).fetchone() if run_id else
           conn.execute("SELECT * FROM universe_rank_runs WHERE asset_class = ? ORDER BY id DESC LIMIT 1",
                        (asset_class,)).fetchone())
    if run is None:
        return None
    holdings = {r["ticker"]: ("candidate" if r["is_candidate"] else "registered") for r in conn.execute(
        "SELECT ticker, is_candidate FROM assets WHERE ticker IS NOT NULL")}
    criteria: dict[int, list[RankCriterion]] = {}
    for c in conn.execute("SELECT c.* FROM universe_rank_criteria c JOIN universe_rank_scores s ON s.id = c.score_id "
                          "WHERE s.run_id = ? ORDER BY c.id", (run["id"],)):
        criteria.setdefault(c["score_id"], []).append(RankCriterion(
            c["name"], c["input_name"], c["input_value"], c["score"], c["weight"], c["source_note"], bool(c["stale"])))
    assets = [RankedAsset(
        s["ticker"], s["cnpj"], s["name"], s["kind"], s["criteria_set"], s["net_worth_cents"], s["pre_score"],
        bool(s["shortlisted"]), s["total_score"], s["coverage"], s["status"], s["price_cents"], s["price_date"],
        s["price_source"], holdings.get(s["ticker"]), tuple(criteria.get(s["id"], ())))
        for s in conn.execute(f"SELECT s.* FROM universe_rank_scores s WHERE s.run_id = ? {_ORDER}", (run["id"],))]
    try:
        min_coverage = universe_rank.load_config().min_coverage
    except universe_rank.RankConfigError:
        min_coverage = None
    return RankRun(run["id"], run["run_at"], run["asset_class"], run["config_hash"], run["universe_reference"],
                   run["ranked"], json.loads(run["excluded"]), json.loads(run["price_failures"]), assets, min_coverage)
