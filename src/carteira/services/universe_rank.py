"""Market ranking of the CVM universe (candidate search, step 3). Shared by the CLI and the UI.

FIIs and stocks. Flow: filters (config/candidates.toml) -> inputs from CVM open data (FII monthly report; company
DFP/ITR and share counts) -> score of the criteria that need no price -> shortlist -> last close (Yahoo Finance)
for the shortlist only -> full score with the analyst's criteria and weights (config/analysts/<class>.toml).
Every run is stored in universe_rank_* tables, never as asset scores.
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
from ..analysis.universe_inputs import (PRICE_INPUTS, SHARE_CLASSES, STOCK_PRICE_INPUTS, Close, build_fii_inputs,
                                       build_stock_inputs)
from ..collectors import prices
from ..collectors.common import load_sources
from . import universe as universe_service

CLASSES = ("fii", "stock")
ANALYST_FILES = {"fii": "config/analysts/fii.toml", "stock": "config/analysts/stock.toml"}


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
    ticker: str                            # stocks: the company's ON/PN tickers, comma-separated
    cnpj: str
    name: str
    kind: str | None                       # FII type; stock: CVM sector
    criteria_set: str | None
    net_worth_cents: int | None            # FII net worth; stock: equity
    pre_score: float | None
    shortlisted: bool
    total: float | None
    coverage: float
    status: str                            # rated | not_rated | no_criteria_set | pre_only | no_price
    price_cents: int | None
    price_date: str | None
    price_source: str | None
    holding: str | None                    # None | candidate | registered (already in your assets)
    criteria: tuple[RankCriterion, ...] = ()
    market_cap_cents: int | None = None    # stocks only

    @property
    def tickers(self) -> list[str]:
        return [t.strip() for t in self.ticker.split(",")]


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


def _configs(asset_class: str = "fii"):
    try:
        rank_cfg = universe_rank.load_config()
        needs_cfg = needs.load_config()
        analyst = analyst_config.load_analyst(asset_class)
        if asset_class == "stock" and "price_max_age_days" not in analyst.settings:
            raise analyst_config.ConfigError("[settings] missing: price_max_age_days")
    except (universe_rank.RankConfigError, needs.NeedsConfigError) as exc:
        raise RankError(str(exc)) from None
    except analyst_config.ConfigError as exc:
        raise RankError(messages.RANK_ANALYST_CFG.format(file=ANALYST_FILES[asset_class], detail=exc)) from None
    return rank_cfg, needs_cfg, analyst


def run(conn: sqlite3.Connection, asset_class: str = "fii", today: date | None = None,
        provider: prices.PriceProvider | None = None, fetch_prices: bool = True) -> RankRun:
    """Rank one class of the universe (CLASSES) and store the run."""
    runner = {"fii": run_fii, "stock": run_stock}[asset_class]
    return runner(conn, today, provider, fetch_prices)


def _provider(provider):
    return provider or prices.YFinanceProvider(load_sources()["prices"].get("ticker_suffix", ".SA"))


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
        closes, failures = prices.latest_universe_closes(conn, short, _provider(provider), today,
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
    _insert_score(conn, run_id, item.ticker, item.cnpj, item.name, item.fii_type, set_name, worth, pre_score,
                  shortlisted, result, price, None)


# --- stocks ----------------------------------------------------------------------------
def _companies(conn: sqlite3.Connection) -> list[tuple[sqlite3.Row, list[sqlite3.Row]]]:
    """Companies with at least one exchange ticker, with their tickers (sorted)."""
    tickers: dict[str, list[sqlite3.Row]] = {}
    for t in conn.execute("SELECT * FROM universe_ticker ORDER BY ticker"):
        tickers.setdefault(t["cnpj"], []).append(t)
    return [(c, tickers[c["cnpj"]]) for c in conn.execute("SELECT * FROM universe_company ORDER BY name")
            if c["cnpj"] in tickers]


def run_stock(conn: sqlite3.Connection, today: date | None = None, provider: prices.PriceProvider | None = None,
              fetch_prices: bool = True) -> RankRun:
    """Rank the listed companies of the universe with the stock analyst and store the run.

    One entry per company (its ON/PN tickers together): P/E and P/B use the market value of every share class.
    """
    today = today or date.today()
    rank_cfg, _, analyst = _configs("stock")
    if not conn.execute("SELECT 1 FROM universe_ticker LIMIT 1").fetchone():
        raise RankError(messages.UNIVERSE_EMPTY)
    newest = conn.execute("SELECT MAX(reference_date) FROM universe_company_statements").fetchone()[0]
    if newest is None:
        raise RankError(messages.RANK_NO_STATEMENTS)
    settings = analyst.settings

    excluded = {reason: 0 for reason in universe_rank.STOCK_EXCLUSIONS}
    kept = []                              # (company, share tickers, statements, shares, criteria set)
    for company, tickers in _companies(conn):
        share_tickers = [t for t in tickers if t["security"] in SHARE_CLASSES]
        statements = [dict(r) for r in conn.execute(
            "SELECT * FROM universe_company_statements WHERE cnpj = ? ORDER BY reference_date, period_type",
            (company["cnpj"],))]
        last = statements[-1] if statements else None
        facts = universe_rank.CompanyFacts(
            company["registration_status"], company["issuer_status"], analyst.is_unsupported_sector(company["sector"]),
            bool(share_tickers), last["reference_date"] if last else None, last["equity_cents"] if last else None)
        reason = universe_rank.stock_exclusion(facts, newest, rank_cfg)
        if reason:
            excluded[reason] += 1
            continue
        shares = [dict(r) for r in conn.execute("SELECT * FROM universe_company_shares WHERE cnpj = ?",
                                                (company["cnpj"],))]
        set_name = analyst.criteria_set_for(company["sector"]) or analyst.default_set
        kept.append((company, share_tickers, statements, shares, set_name))

    pre = {}
    for company, _, statements, shares, set_name in kept:
        inputs, _ = build_stock_inputs(statements, shares, None, settings, today)
        free = [c for c in analyst.criteria[set_name] if c.input not in STOCK_PRICE_INPUTS]
        pre[company["cnpj"]] = score_asset(free, inputs.values, 0.0).total if free else None

    short, failures, closes = [], [], {}
    if fetch_prices:
        equity = {c["cnpj"]: s[-1]["equity_cents"] or 0 for c, _, s, _, _ in kept}
        short = universe_rank.shortlist([(k, v, equity[k]) for k, v in pre.items()], rank_cfg.shortlist_per_class)
        wanted = [t["ticker"] for c, ts, _, _, _ in kept if c["cnpj"] in short for t in ts]
        closes, failures = prices.latest_universe_closes(conn, wanted, _provider(provider), today,
                                                         settings["price_max_age_days"])

    config_hash = hashlib.sha256(f"{analyst.config_hash}:{rank_cfg.config_hash}".encode()).hexdigest()
    with conn:
        run_id = conn.execute(
            "INSERT INTO universe_rank_runs (run_at, asset_class, config_hash, universe_reference, ranked, excluded, "
            "price_failures) VALUES (?, 'stock', ?, ?, ?, ?, ?)",
            (datetime.now().isoformat(timespec="seconds"), config_hash, newest, len(kept), json.dumps(excluded),
             json.dumps(failures, ensure_ascii=False))).lastrowid
        for company, share_tickers, statements, shares, set_name in kept:
            shortlisted = company["cnpj"] in short
            company_closes = ({t["ticker"]: (t["security"], Close(*closes[t["ticker"]]))
                               for t in share_tickers if t["ticker"] in closes} if shortlisted else None)
            inputs, cap = build_stock_inputs(statements, shares, company_closes, settings, today)
            result = score_asset(analyst.criteria[set_name], inputs.values, rank_cfg.min_coverage)
            first = next(iter(company_closes.values()))[1] if company_closes else None
            _insert_score(conn, run_id, ", ".join(t["ticker"] for t in share_tickers), company["cnpj"],
                          company["name"], company["sector"], set_name, statements[-1]["equity_cents"],
                          pre.get(company["cnpj"]), shortlisted, result, first,
                          cap.cents if cap else None, needs_price=True)
    return latest(conn, run_id=run_id)


def _insert_score(conn, run_id, ticker, cnpj, name, kind, set_name, size, pre_score, shortlisted, result, price,
                  market_cap, needs_price=False):
    """`needs_price`: a shortlisted asset without a usable close gets no total ('no_price'): for stocks the
    valuation criteria do not block the coverage, and a ticker without quotes may no longer trade."""
    status = ("pre_only" if not shortlisted else "no_price" if needs_price and market_cap is None
              else result.status)
    total = result.total if status in ("rated", "not_rated") else None
    score_id = conn.execute(
        "INSERT INTO universe_rank_scores (run_id, ticker, cnpj, name, kind, criteria_set, net_worth_cents, "
        "pre_score, shortlisted, total_score, coverage, status, price_cents, price_date, price_source, "
        "market_cap_cents) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (run_id, ticker, cnpj, name, kind, set_name, size, pre_score, int(shortlisted), total, result.coverage,
         status, price.close_cents if price else None, price.date if price else None,
         price.source if price else None, market_cap)).lastrowid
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
    def holding(tickers: str) -> str | None:
        found = {holdings.get(t.strip()) for t in tickers.split(",")} - {None}
        return "candidate" if "candidate" in found else next(iter(found), None)

    assets = [RankedAsset(
        s["ticker"], s["cnpj"], s["name"], s["kind"], s["criteria_set"], s["net_worth_cents"], s["pre_score"],
        bool(s["shortlisted"]), s["total_score"], s["coverage"], s["status"], s["price_cents"], s["price_date"],
        s["price_source"], holding(s["ticker"]), tuple(criteria.get(s["id"], ())), s["market_cap_cents"])
        for s in conn.execute(f"SELECT s.* FROM universe_rank_scores s WHERE s.run_id = ? {_ORDER}", (run["id"],))]
    try:
        min_coverage = universe_rank.load_config().min_coverage
    except universe_rank.RankConfigError:
        min_coverage = None
    return RankRun(run["id"], run["run_at"], run["asset_class"], run["config_hash"], run["universe_reference"],
                   run["ranked"], json.loads(run["excluded"]), json.loads(run["price_failures"]), assets, min_coverage)
