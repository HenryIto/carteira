"""Backtest 10B end to end: run, storage, report, sample guard, --config, list, dividend collector."""

import hashlib
import shutil
from datetime import date

import pytest

import bt_seed
from carteira import cli, db
from carteira.backtest import config as btconfig
from carteira.backtest import engine
from carteira.backtest import report as bt_report
from carteira.collectors import distributions
from carteira.collectors.prices import ProviderError

LIVE_FILES = sorted((db.PROJECT_ROOT / "config").rglob("*.toml"))


def _hashes():
    return {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in LIVE_FILES}


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    path = tmp_path_factory.mktemp("bt") / "seed.db"
    conn = bt_seed.build(path)
    with conn:      # a third stock so that per-class rank metrics have >= 3 assets
        terc = db.upsert_asset(conn, "TERC3", "Terceira SA", "stock", "Industria")
        bt_seed._statements(conn, terc, 60_000)
        bt_seed._prices(conn, terc, 4000, 15)
    conn.close()
    return path


@pytest.fixture
def db_path(seeded, tmp_path, monkeypatch):
    monkeypatch.setattr(bt_report, "BACKTESTS_DIR", tmp_path / "backtests")
    return shutil.copy(seeded, tmp_path / "c.db")


def alt_config(tmp_path, **changes):
    """A --config folder holding only backtest.toml with some values replaced."""
    text = btconfig.CONFIG_FILE.read_text(encoding="utf-8")
    for old, new in changes.items():
        assert old in text
        text = text.replace(old, new)
    folder = tmp_path / "alt"
    folder.mkdir(exist_ok=True)
    (folder / "backtest.toml").write_text(text, encoding="utf-8")
    return folder


def run_cli(db_path, capsys, *argv):
    code = cli.main(["--db", str(db_path), "backtest", *argv])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_run_stores_report_and_never_touches_live_config(db_path, tmp_path, capsys):
    before = _hashes()
    code, out, _ = run_cli(db_path, capsys, "--start", "2024-01", "--end", "2026-10")
    assert code == 0
    assert out.startswith("## Limitações")
    assert "Viés de sobrevivência" in out and "Custos ignorados" in out and "Defasagens" in out
    assert "fii/brick/leverage" in out                       # untested criteria are named
    assert _hashes() == before
    conn = db.connect(db_path)
    row = conn.execute("SELECT * FROM backtest_runs").fetchone()
    assert row["start_month"] == "2024-01" and row["end_month"] == "2026-10"
    run = engine.load_run(conn, row["id"])
    assert len(run["config_hash"]) == 64
    assert {f["role"] for f in run["params"]["files"]} == {
        "analysts/stock", "analysts/fii", "analysts/fixed_income", "allocation", "backtest"}
    report_text = (tmp_path / "backtests" / f"backtest_{row['run_at'][:10]}_{row['id']}.md").read_text(encoding="utf-8")
    assert report_text.index("## Limitações") < report_text.index("## Correlação de Spearman")
    assert row["report_path"].endswith(f"_{row['id']}.md")
    for table in ("analysis_runs", "recommendations"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    conn.close()


def test_small_sample_refuses_conclusions(db_path, capsys):
    code, out, _ = run_cli(db_path, capsys, "--start", "2024-01", "--end", "2026-10")
    assert code == 0
    assert "amostra insuficiente: nenhuma conclusão é apresentada" in out
    reading = out[out.index("## Leitura"):]
    assert "nenhuma conclusão é apresentada" in reading
    assert "Spearman médio" not in reading and "retorno anualizado do modelo" not in reading


def test_alternative_config_with_split_and_sufficient_sample(db_path, tmp_path, capsys):
    folder = alt_config(tmp_path, **{"min_assets = 8": "min_assets = 2", "min_months = 24": "min_months = 6",
                                     'test_start = "2024-01"': 'test_start = "2026-01"'})
    code, out, _ = run_cli(db_path, capsys, "--config", str(folder), "--start", "2024-01", "--end", "2026-10")
    assert code == 0
    conn = db.connect(db_path)
    run = engine.load_run(conn, conn.execute("SELECT MAX(id) FROM backtest_runs").fetchone()[0])
    files = {f["role"]: f for f in run["params"]["files"]}
    assert files["backtest"]["alternative"] and not files["allocation"]["alternative"]
    cal, test = run["metrics"]["periods"]["calibration"], run["metrics"]["periods"]["test"]
    assert (cal["start"], cal["end"], test["start"], test["end"]) == ("2024-01", "2025-12", "2026-01", "2026-10")
    assert cal["sufficient"] and test["sufficient"]
    # Seed statements start in 2023: growth needs the prior-year TTM, so stocks are rated only once DFP 2024
    # is public (10/04/2025). Calibration 6m windows must end by 12/2025 -> Apr..Jun 2025 = 3 dates;
    # no 12m window fits; test 6m windows end by 10/2026 -> Jan..Apr 2026, but on 28/02 and 31/03 the
    # latest public statement (ITR 3T25) is older than the stock max_age_days (150): stale, not rated.
    assert cal["rank"]["stock"]["6"]["spearman"]["n"] == 3
    assert cal["rank"]["stock"]["12"]["spearman"] is None
    assert test["rank"]["stock"]["6"]["spearman"]["n"] == 2
    assert test["rank"]["fii"]["6"]["spearman"] is None      # only 2 FIIs: no rank correlation
    assert set(cal["simulation"]) == set(engine.STRATEGIES)
    reading = out[out.index("## Leitura"):]
    assert "Calibração, Ações, 6 meses: Spearman médio" in reading
    assert "Teste: retorno anualizado do modelo" in reading
    conn.close()


@pytest.mark.parametrize("argv,fragment", [
    (["--start", "2024-13"], "AAAA-MM"),
    (["--start", "2025-01", "--end", "2024-01"], "posterior"),
    (["--config", "/nao/existe"], "não encontrada"),
])
def test_bad_arguments(db_path, capsys, argv, fragment):
    code, _, err = run_cli(db_path, capsys, *argv)
    assert code == 1 and fragment in err


def test_invalid_alternative_config_is_rejected(db_path, tmp_path, capsys):
    folder = alt_config(tmp_path, **{"itr_days = 60": "itr_days = -1"})
    code, _, err = run_cli(db_path, capsys, "--config", str(folder))
    assert code == 1 and "lags.itr_days" in err


def test_no_prices_is_an_error(tmp_path, capsys):
    code, _, err = run_cli(tmp_path / "empty.db", capsys)
    assert code == 1 and "carteira update" in err


def test_backtest_list(db_path, capsys):
    code, out, _ = run_cli(db_path, capsys, "list")
    assert code == 0 and "Nenhum backtest" in out
    run_cli(db_path, capsys, "--start", "2024-01", "--end", "2026-10")
    code, out, _ = run_cli(db_path, capsys, "list")
    assert code == 0
    assert "2024-01 a 2026-10" in out and "amostra insuficiente" in out and "sem meses" in out


def test_default_period_from_prices(db_path, capsys):
    code, _, _ = run_cli(db_path, capsys)
    assert code == 0
    conn = db.connect(db_path)
    row = conn.execute("SELECT start_month, end_month FROM backtest_runs").fetchone()
    assert (row[0], row[1]) == ("2024-01", "2026-11")       # last close 2026-12-01 -> last full month
    conn.close()


# --- dividend collector ---------------------------------------------------------------
class FakeDistributions:
    source = "fake"

    def __init__(self, data, fail=()):
        self.data, self.fail = data, set(fail)

    def fetch(self, ticker, start):
        if ticker in self.fail:
            raise ProviderError("falha de rede (simulada)")
        return [d for d in self.data.get(ticker, []) if d.ex_date >= start.isoformat()]


def test_distribution_collector_upserts_and_isolates_failures(tmp_path):
    conn = db.connect(tmp_path / "d.db")
    with conn:
        db.upsert_asset(conn, "AAAA3", "A", "stock", None)
        db.upsert_asset(conn, "FIIX11", "F", "fii", None)
        db.upsert_asset(conn, None, "CDB", "fixed_income", None)
    data = {"AAAA3": [distributions.Distribution("2015-05-01", 10.0),       # before start_date: ignored
                      distributions.Distribution("2024-05-02", 12.3456)],
            "FIIX11": [distributions.Distribution("2024-05-15", 80.0)]}
    sources = {"prices": {"ticker_suffix": ".SA"}, "distributions": {"start_date": "2016-01-01"}}
    r = distributions.collect(conn, sources, FakeDistributions(data))
    assert r.added == 2 and not r.failures
    assert distributions.collect(conn, sources, FakeDistributions(data)).added == 0      # idempotent
    rows = conn.execute("SELECT ex_date, amount_cents, source FROM distributions ORDER BY ex_date").fetchall()
    assert [tuple(r) for r in rows] == [("2024-05-02", 12.3456, "fake"), ("2024-05-15", 80.0, "fake")]
    r = distributions.collect(conn, sources, FakeDistributions(data, fail={"AAAA3"}))
    assert len(r.failures) == 1 and r.failures[0].startswith("AAAA3:")
    conn.close()


def test_analysts_never_read_distributions():
    src = (db.PROJECT_ROOT / "src" / "carteira" / "analysis")
    assert not [p for p in src.glob("*.py") if "distributions" in p.read_text(encoding="utf-8")]


def test_yfinance_distributions_none_is_a_per_ticker_failure(monkeypatch):
    """yfinance returns None (no exception) when the request fails: report it, do not crash."""
    import sys
    import types

    class Ticker:
        def __init__(self, symbol):
            self.dividends = None
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=Ticker))
    with pytest.raises(ProviderError):
        distributions.YFinanceDistributions().fetch("AAAA3", date(2016, 1, 1))
