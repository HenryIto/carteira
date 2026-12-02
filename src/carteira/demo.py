"""Demo mode (branch `demo` only): fictitious data for the hosted preview. Never used by `carteira ui`.

Builds, once per server, a database with fictitious assets (the backtest test seed), an analysis run,
two recommendations and backtest runs, plus a temporary copy of config/ so edits made in the hosted
preview never touch the repository files.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

from . import db, report
from .backtest import engine
from .backtest import report as bt_report

ROOT = Path(__file__).resolve().parents[2]
WORK = Path(tempfile.gettempdir()) / "carteira_demo"
DB_FILE = WORK / "demo.db"


def _seed() -> None:
    sys.path.insert(0, str(ROOT / "tests"))
    import bt_seed  # fictitious assets, prices, statements, rates and targets

    from .services import analysis, backtest, contribution

    tmp = DB_FILE.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    conn = bt_seed.build(tmp)
    with conn:
        terc = db.upsert_asset(conn, "TERC3", "Terceira SA", "stock", "Industria")
        bt_seed._statements(conn, terc, 60_000)
        bt_seed._prices(conn, terc, 4000, 15)
    analysis.run_all(conn, today=bt_seed.TODAY)
    for amount in ("1.000,00", "3.000,00"):
        contribution.save(conn, contribution.compute(conn, amount, today=bt_seed.TODAY))
    backtest.run(conn, "2024-01", "2026-10", "2026-01")             # default sample: refused, no conclusions
    lenient = WORK / "alt"
    lenient.mkdir(exist_ok=True)
    text = engine.btconfig.CONFIG_FILE.read_text(encoding="utf-8")
    (lenient / "backtest.toml").write_text(text.replace("min_assets = 8", "min_assets = 1").replace(
        "min_months = 24", "min_months = 1").replace('test_start = "2024-01"', 'test_start = "2025-06"'),
        encoding="utf-8")
    cs = engine.load_config_set(lenient)
    run_id = engine.save(conn, cs, engine.run(conn, cs, "2024-01", "2026-10"))
    engine.set_report_path(conn, run_id, bt_report.write_report(engine.load_run(conn, run_id)))
    conn.close()
    tmp.replace(DB_FILE)


def setup() -> None:
    """Point the UI at the demo database and a temporary config copy (idempotent)."""
    from .services import config_files

    if os.environ.get("CARTEIRA_DB") not in (None, "", str(DB_FILE)):
        return                       # `carteira ui` / tests chose a database: not the hosted preview
    WORK.mkdir(parents=True, exist_ok=True)
    report.REPORTS_DIR = WORK / "reports"
    bt_report.BACKTESTS_DIR = WORK / "backtests"
    config = WORK / "config"
    if not config.exists():
        shutil.copytree(ROOT / "config", config, ignore=shutil.ignore_patterns("backups"))
    config_files.CONFIG_DIR = config
    if not DB_FILE.exists():
        _seed()
    os.environ["CARTEIRA_DB"] = str(DB_FILE)
