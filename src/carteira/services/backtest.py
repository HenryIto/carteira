"""Backtest for the UI: run (same steps as `carteira backtest`), list, view and compare stored runs.

Alternative configurations are the saved config versions (config/backups/<id>/): files present there
replace the live ones for that run; missing files use the live configuration. Nothing is ever written
to config/.
"""

from __future__ import annotations

import dataclasses
import sqlite3
from dataclasses import dataclass

from .. import messages as m
from ..backtest import config as btconfig
from ..backtest import engine
from ..backtest import report as bt_report
from . import config_files

PERIODS = engine.PERIODS
STRATEGIES = engine.STRATEGIES
BACKTEST_ROLES = (*config_files.ANALYST_FILES.values(), "allocation.toml", "backtest.toml")


@dataclass(frozen=True)
class Version:
    id: str
    created_at: str
    files: tuple[str, ...]


def config_versions() -> list[Version]:
    """Saved config versions that hold at least one file the backtest reads (newest first)."""
    return [Version(b.id, b.created_at, tuple(f for f in b.files if f in BACKTEST_ROLES))
            for b in config_files.list_backups() if any(f in BACKTEST_ROLES for f in b.files)]


def default_split() -> str | None:
    """test_start of the live backtest config (None if the file is invalid)."""
    try:
        return btconfig.load_config().test_start
    except btconfig.BacktestConfigError:
        return None


@dataclass(frozen=True)
class RunResult:
    ok: bool
    message: str
    run_id: int | None = None


def run(conn: sqlite3.Connection, start: str | None, end: str | None, test_start: str | None = None,
        version: str | None = None) -> RunResult:
    """Run, store and write the Markdown report, like the CLI. Errors come back as pt-BR messages."""
    try:
        config_dir = config_files.backup_dir(version) if version else None
        cs = engine.load_config_set(config_dir)
        if test_start:
            if not btconfig.is_month(test_start):
                return RunResult(False, m.BT_BAD_MONTH.format(option=m.UI_BT_SPLIT, value=test_start))
            cs = dataclasses.replace(cs, backtest=dataclasses.replace(cs.backtest, test_start=test_start))
        result = engine.run(conn, cs, start or None, end or None)
    except (engine.BacktestError, config_files.ConfigFileError) as exc:
        return RunResult(False, str(exc))
    run_id = engine.save(conn, cs, result)
    path = bt_report.write_report(engine.load_run(conn, run_id))
    engine.set_report_path(conn, run_id, path)
    return RunResult(True, m.BT_SAVED.format(id=run_id, path=path), run_id)


@dataclass(frozen=True)
class RunRow:
    id: int
    run_at: str
    start: str
    end: str
    config_hash: str
    samples: dict[str, bool | None]     # period -> sufficient (None = no months)
    report_path: str | None


def list_runs(conn: sqlite3.Connection) -> list[RunRow]:
    out = []
    for r in engine.list_runs(conn):
        run = engine.load_run(conn, r["id"])
        periods = run["metrics"]["periods"]
        out.append(RunRow(r["id"], r["run_at"], r["start_month"], r["end_month"], r["config_hash"],
                          {p: None if periods.get(p) is None else periods[p]["sufficient"] for p in PERIODS},
                          r["report_path"]))
    return out


@dataclass(frozen=True)
class Sim:
    invested_cents: int
    final_cents: int
    total_return: float
    annualized: float | None
    max_drawdown: float


@dataclass(frozen=True)
class Period:
    name: str
    start: str
    end: str
    months: int
    assets: int
    sufficient: bool
    sims: dict[str, Sim]                       # strategy -> result
    rank: list[tuple[str, str, dict]]          # (class, horizon, {"spearman", "top", "bottom", "spread"})
    series: list[dict]                         # {"month", "strategy", "value_cents"}; empty for old runs


@dataclass(frozen=True)
class RunView:
    id: int
    run_at: str
    config_hash: str
    start: str
    end: str
    test_start: str
    limitations: list[str]                     # Markdown bullet texts, shown before any number
    periods: dict[str, Period | None]
    reading: list[str]                         # factual statements; refusals for small samples
    tested: list[tuple[str, str, str, int]]    # (analyst, set, criterion, observations)
    untested: list[tuple[str, str, str]]
    report_path: str | None

    @property
    def refused(self) -> bool:
        """No period has a sufficient sample: no conclusions at all."""
        return not any(p and p.sufficient for p in self.periods.values())


def view(conn: sqlite3.Connection, run_id: int) -> RunView | None:
    run = engine.load_run(conn, run_id)
    if run is None:
        return None
    met = run["metrics"]
    periods: dict[str, Period | None] = {}
    for name in PERIODS:
        p = met["periods"].get(name)
        if p is None:
            periods[name] = None
            continue
        sims = {s: Sim(v["invested_cents"], v["final_cents"], v["total_return"], v["annualized"],
                       v["max_drawdown"]) for s, v in p["simulation"].items() if v is not None}
        series = [{"month": month, "strategy": s, "value_cents": value}
                  for s in STRATEGIES for month, value in (p["simulation"].get(s) or {}).get("series", [])]
        periods[name] = Period(name, p["start"], p["end"], p["months"], p["assets"], p["sufficient"], sims,
                               list(bt_report._rank_items(run, p)), series)
    limits = [line[2:] for line in bt_report.limitations(run) if line.startswith("- ")]
    reading = [line[2:] for line in bt_report.reading(run)]
    return RunView(run["id"], run["run_at"], run["config_hash"], met["start"], met["end"],
                   run["params"]["test_start"], limits, periods, reading,
                   [tuple(k) for k in met["criteria"]["tested"]], [tuple(k) for k in met["criteria"]["untested"]],
                   run["report_path"])


# --- comparison --------------------------------------------------------------------
@dataclass(frozen=True)
class MetricPair:
    period: str
    strategy: str
    metric: str                  # annualized | total_return | max_drawdown | final_cents
    a: float | None
    b: float | None


@dataclass(frozen=True)
class ParamDiff:
    key: str
    a: object
    b: object


@dataclass(frozen=True)
class RunComparison:
    a: RunView
    b: RunView
    metrics: list[MetricPair]
    config: list[ParamDiff]


def _params(run: dict) -> dict:
    p = dict(run["params"])
    for f in p.pop("files", []):
        p[f"files.{f['role']}"] = f["sha256"][:12] + (" (alt)" if f["alternative"] else "")
    p["lags"] = ", ".join(f"{k}={v}" for k, v in sorted(p.get("lags", {}).items()))
    p["horizons_months"] = ", ".join(str(h) for h in p.get("horizons_months", []))
    p["period"] = f"{run['metrics']['start']} a {run['metrics']['end']}"
    return p


def compare_runs(conn: sqlite3.Connection, a_id: int, b_id: int) -> RunComparison | None:
    a, b = view(conn, a_id), view(conn, b_id)
    if a is None or b is None:
        return None
    pairs = []
    for period in PERIODS:
        pa, pb = a.periods.get(period), b.periods.get(period)
        for strategy in STRATEGIES:
            sa = pa.sims.get(strategy) if pa else None
            sb = pb.sims.get(strategy) if pb else None
            if sa is None and sb is None:
                continue
            for metric in ("annualized", "total_return", "max_drawdown", "final_cents"):
                pairs.append(MetricPair(period, strategy, metric, getattr(sa, metric, None),
                                        getattr(sb, metric, None)))
    pa, pb = _params(engine.load_run(conn, a_id)), _params(engine.load_run(conn, b_id))
    diffs = [ParamDiff(k, pa.get(k), pb.get(k)) for k in sorted(pa.keys() | pb.keys()) if pa.get(k) != pb.get(k)]
    return RunComparison(a, b, pairs, diffs)
