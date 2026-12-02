"""Backtest orchestration: point-in-time scores, rank metrics, contribution simulation, storage.

Sanity check only: no weight is ever tuned here, no config file is ever written.
The real analysts (runner.score_one) and the real allocation (allocation.allocate) are reused.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from .. import allocation, db, messages
from ..analysis.config import ANALYSTS_DIR, ConfigError, load_analyst
from ..analysis.registry import ANALYST_ORDER
from ..analysis.ttm import add_months_end
from . import config as btconfig
from . import metrics, returns, scores

RANKED_CLASSES = ("stock", "fii")          # classes with a price series
STRATEGIES = ("model", "equal_eligible", "equal_all", "cdi")
PERIODS = ("calibration", "test")
SYNTHETIC_FI_ID = 0                        # asset ids start at 1


class BacktestError(ValueError):
    """Backtest cannot run (message is pt-BR)."""


# --- configuration ----------------------------------------------------------
@dataclass(frozen=True)
class ConfigSet:
    analysts: dict
    allocation: allocation.AllocConfig
    backtest: btconfig.BacktestConfig
    files: tuple[dict, ...]               # {"role", "path", "sha256", "alternative"}
    config_dir: str | None

    @property
    def config_hash(self) -> str:
        joined = "|".join(f"{f['role']}={f['sha256']}" for f in self.files)
        return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def load_config_set(config_dir: Path | None = None) -> ConfigSet:
    """Live configs, each replaced by the file of the same name in `config_dir` when present.

    config_dir layout: analysts/<name>.toml, allocation.toml, backtest.toml (all optional).
    Read-only: nothing is ever written.
    """
    if config_dir is not None and not Path(config_dir).is_dir():
        raise BacktestError(messages.BT_CONFIG_DIR_NOT_FOUND.format(path=config_dir))

    def pick(relative: str, live: Path) -> tuple[Path, bool]:
        if config_dir is not None and (Path(config_dir) / relative).exists():
            return Path(config_dir) / relative, True
        return live, False

    files, analysts = [], {}
    try:
        for name in ANALYST_ORDER:
            path, alt = pick(f"analysts/{name}.toml", ANALYSTS_DIR / f"{name}.toml")
            analysts[name] = load_analyst(name, path.parent)
            files.append({"role": f"analysts/{name}", "path": str(path), "alternative": alt,
                          "sha256": analysts[name].config_hash})
        path, alt = pick("allocation.toml", allocation.CONFIG_FILE)
        alloc = allocation.load_config(path)
        files.append({"role": "allocation", "path": str(path), "alternative": alt, "sha256": alloc.config_hash})
        path, alt = pick("backtest.toml", btconfig.CONFIG_FILE)
        bt = btconfig.load_config(path)
        files.append({"role": "backtest", "path": str(path), "alternative": alt, "sha256": bt.config_hash})
    except (ConfigError, allocation.AllocationError, btconfig.BacktestConfigError) as exc:
        raise BacktestError(messages.BT_CONFIG_ERROR.format(detail=exc)) from None
    return ConfigSet(analysts, alloc, bt, tuple(files), None if config_dir is None else str(config_dir))


# --- periods ----------------------------------------------------------------
def split_periods(dates: list[date], test_start: str) -> dict[str, list[date]]:
    """Calibration = months before test_start (YYYY-MM); test = test_start onward."""
    return {"calibration": [d for d in dates if d.strftime("%Y-%m") < test_start],
            "test": [d for d in dates if d.strftime("%Y-%m") >= test_start]}


def forward_dates(dates: list[date], months: int) -> list[date]:
    """Dates whose forward window of `months` ends inside the period (never crosses into the next)."""
    return [d for d in dates if dates and add_months_end(d, months) <= dates[-1]]


# --- rank metrics -----------------------------------------------------------
def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def rank_metrics(dates: list[date], hist: scores.ScoreHistory, book: returns.PriceBook,
                 dist: returns.Distributions, horizons: tuple[int, ...]) -> tuple[dict, set[int]]:
    """Per class and horizon: Spearman(score, forward total return) per date, aggregated over dates,
    and the mean forward return of the top vs bottom third by score. Forward windows never go past
    the last date of `dates` (the period). Returns (metrics, ids of assets that took part)."""
    out: dict = {}
    used: set[int] = set()
    for cls in RANKED_CLASSES:
        members = [a for a in hist.assets if a["asset_class"] == cls]
        out[cls] = {}
        for h in horizons:
            rhos, tops, bottoms, spreads = [], [], [], []
            for d in forward_dates(dates, h):
                rows = []
                for a in members:
                    o = hist.scores[d][a["id"]]
                    if o.status != "rated" or o.total is None:
                        continue
                    r = returns.total_return(book, dist, a["id"], d, h)
                    if r is not None:
                        rows.append((a["ticker"] or a["name"], o.total, r))
                        used.add(a["id"])
                rho = metrics.spearman([r[1] for r in rows], [r[2] for r in rows])
                if rho is not None:
                    rhos.append(rho)
                third = metrics.thirds(rows)
                if third is not None:
                    tops.append(third[0])
                    bottoms.append(third[1])
                    spreads.append(third[0] - third[1])
            out[cls][str(h)] = {"spearman": metrics.summarize(rhos), "top": _mean(tops),
                                "bottom": _mean(bottoms), "spread": metrics.summarize(spreads)}
    return out, used


# --- contribution simulation ------------------------------------------------
def _sim_assets(strategy: str, d: date, hist: scores.ScoreHistory, book: returns.PriceBook,
                units: dict[int, int], fi_pool: float, price_days: int) -> list[allocation.Asset]:
    out = []
    for a in hist.assets:
        if a["asset_class"] not in RANKED_CLASSES:
            continue
        held = units.get(a["id"], 0)
        close = book.close(a["id"], d)
        if close is None and not held:
            continue
        last = book.last(a["id"], d)
        o = hist.scores[d][a["id"]]
        if strategy == "equal_all":
            score, coverage, status, alerts = (10.0, 1.0, "rated", ()) if close else (None, None, None, ())
        else:
            score, coverage, status = o.total, o.coverage, o.status
            alerts = tuple(x.code for x in o.alerts)
        out.append(allocation.make_asset(
            a["id"], a["ticker"] or a["name"], a["asset_class"], held > 0, held, last[1] if last else 0,
            None, close[1] if close else None, close[0] if close else None,
            score, coverage, status, None, alerts, d, price_days))
    out.append(allocation.Asset(SYNTHETIC_FI_ID, messages.BT_SYNTHETIC_FI, allocation.FIXED_INCOME,
                                fi_pool > 0, int(fi_pool), True, None, None, 10.0, 1.0, "rated", None))
    return out


def simulate(strategy: str, dates: list[date], hist: scores.ScoreHistory, book: returns.PriceBook,
             dist: returns.Distributions, cdi: returns.CdiCurve, targets: dict[str, int],
             cfg: allocation.AllocConfig, monthly_cents: int, price_days: int) -> dict | None:
    """A fixed contribution at every month end but the last; the last month end only values the portfolio.

    model          = real allocate() with point-in-time scores
    equal_eligible = same eligibility, equal weights (score_exponent = 0)
    equal_all      = every priced asset eligible with equal weight (no scores at all)
    cdi            = everything in 100% CDI
    Fixed income budget, reserve, leftover and distributions earn 100% CDI; cash is offered again
    to the allocation with the next contribution. Costs and taxes ignored.
    """
    if len(dates) < 2:
        return None
    if strategy != "model":
        cfg = dataclasses.replace(cfg, score_exponent=Decimal(0))
    units: dict[int, int] = {}
    fi_pool = cash = 0.0

    def holdings(d: date) -> float:
        total = 0.0
        for aid, n in units.items():
            last = book.last(aid, d)
            total += n * last[1] if last else 0
        return total

    index, flows, value_after, series = [1.0], [], 0.0, []
    for i, d in enumerate(dates):
        if i:
            prev = dates[i - 1]
            growth = cdi.factor(prev, d)
            fi_pool *= growth
            cash *= growth
            for aid, n in units.items():
                cash += n * dist.between(aid, prev, d)
            value = holdings(d) + fi_pool + cash
            index.append(index[-1] * (value / value_after if value_after else 1.0))
        if i == len(dates) - 1:
            break
        flows.append(-float(monthly_cents))
        if strategy == "cdi":
            fi_pool += monthly_cents
        else:
            spend = int(cash)
            cash -= spend
            plan = allocation.allocate(_sim_assets(strategy, d, hist, book, units, fi_pool, price_days),
                                       targets, monthly_cents + spend, cfg)
            for ln in plan.lines:
                if ln.kind == "buy":
                    units[ln.asset_id] = units.get(ln.asset_id, 0) + ln.units
                elif ln.kind == "class_value" and ln.asset_id == SYNTHETIC_FI_ID:
                    fi_pool += ln.amount_cents
                else:
                    cash += ln.amount_cents
        value_after = holdings(d) + fi_pool + cash
        series.append([d.strftime("%Y-%m"), round(value_after)])
    final = holdings(dates[-1]) + fi_pool + cash
    series.append([dates[-1].strftime("%Y-%m"), round(final)])
    invested = monthly_cents * (len(dates) - 1)
    monthly_irr = metrics.irr(flows + [final])
    return {"invested_cents": invested, "final_cents": round(final), "total_return": final / invested - 1,
            "annualized": metrics.annualize_monthly(monthly_irr), "max_drawdown": metrics.max_drawdown(index),
            "months": len(dates) - 1, "series": series}   # series: [month, value after contribution]


# --- the run ----------------------------------------------------------------
def _previous_month(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7])
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


def run(conn: sqlite3.Connection, cs: ConfigSet, start: str | None = None, end: str | None = None) -> dict:
    """Run the backtest and return everything the report needs (JSON-serializable). Writes nothing."""
    bt = cs.backtest
    price_days = db.get_stale_thresholds()[0]
    assets = scores.universe(conn, cs.analysts)
    priced = [a for a in assets if a["asset_class"] in RANKED_CLASSES]
    book = returns.PriceBook(conn, [a["id"] for a in priced], price_days)
    span = book.months([a["id"] for a in priced])
    if span is None:
        raise BacktestError(messages.BT_NO_PRICES)
    for key, value in (("--start", start), ("--end", end)):
        if value is not None and not btconfig.is_month(value):
            raise BacktestError(messages.BT_BAD_MONTH.format(option=key, value=value))
    start = start or span[0]
    end = end or _previous_month(span[1])
    if start > end:
        raise BacktestError(messages.BT_START_AFTER_END.format(start=start, end=end))

    dates = scores.month_ends(start, end)
    hist = scores.score_history(conn, cs.analysts, dates, bt.lags)
    dist = returns.load_distributions(conn, priced)
    cdi = returns.CdiCurve(conn)
    targets = db.get_targets(conn)

    periods = {}
    for name, p_dates in split_periods(dates, bt.test_start).items():
        if not p_dates:
            periods[name] = None
            continue
        rank, used = rank_metrics(p_dates, hist, book, dist, bt.horizons_months)
        sims = {s: simulate(s, p_dates, hist, book, dist, cdi, targets, cs.allocation,
                            bt.monthly_contribution_cents, price_days) for s in STRATEGIES}
        periods[name] = {
            "start": p_dates[0].strftime("%Y-%m"), "end": p_dates[-1].strftime("%Y-%m"),
            "months": len(p_dates), "assets": len(used),
            "sufficient": len(used) >= bt.min_assets and len(p_dates) >= bt.min_months,
            "cdi_covered": cdi.covers(p_dates[0], p_dates[-1]),
            "rank": rank, "simulation": sims,
        }

    labels = {a["id"]: a["ticker"] or a["name"] for a in assets}
    fii_compare = []
    for a in priced:
        if a["asset_class"] == "fii":
            cvm, prov = returns.provider_vs_cvm(conn, a["id"], dates[0], dates[-1])
            fii_compare.append([labels[a["id"]], cvm, prov])
    return {
        "start": start, "end": end, "months": len(dates),
        "periods": periods,
        "criteria": {"tested": [[*k, n] for k, n in hist.tested.items()],
                     "untested": [list(k) for k in hist.untested]},
        "universe": {"by_class": {c: sorted(labels[a["id"]] for a in assets if a["asset_class"] == c)
                                  for c in sorted({a["asset_class"] for a in assets})}},
        "distributions": {"methods": {labels[aid]: m for aid, m in sorted(dist.method.items())},
                          "fii_compare": fii_compare},
        "targets": targets,
    }


def params_of(cs: ConfigSet) -> dict:
    bt = cs.backtest
    return {"lags": dataclasses.asdict(bt.lags), "test_start": bt.test_start,
            "min_assets": bt.min_assets, "min_months": bt.min_months,
            "monthly_contribution_cents": bt.monthly_contribution_cents,
            "horizons_months": list(bt.horizons_months), "price_max_age_days": db.get_stale_thresholds()[0],
            "config_dir": cs.config_dir, "files": list(cs.files)}


# --- storage ----------------------------------------------------------------
def save(conn: sqlite3.Connection, cs: ConfigSet, result: dict, run_at: str | None = None) -> int:
    run_at = run_at or datetime.now().isoformat(timespec="seconds")
    with conn:
        return conn.execute(
            "INSERT INTO backtest_runs (run_at, start_month, end_month, config_hash, params, metrics) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (run_at, result["start"], result["end"], cs.config_hash,
             json.dumps(params_of(cs), sort_keys=True), json.dumps(result, sort_keys=True))).lastrowid


def set_report_path(conn: sqlite3.Connection, run_id: int, path: Path) -> None:
    with conn:
        conn.execute("UPDATE backtest_runs SET report_path = ? WHERE id = ?", (str(path), run_id))


def load_run(conn: sqlite3.Connection, run_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM backtest_runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        return None
    return {"id": row["id"], "run_at": row["run_at"], "config_hash": row["config_hash"],
            "params": json.loads(row["params"]), "metrics": json.loads(row["metrics"]),
            "report_path": row["report_path"]}


def list_runs(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM backtest_runs ORDER BY id DESC").fetchall()
