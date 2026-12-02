"""Fixed income analyst: benchmarks per index type, percentile, manual fields, alerts, migration."""

import sqlite3
from datetime import date, timedelta

import pytest

from carteira import cli, db
from carteira.analysis import alerts, runner
from carteira.analysis.config import load_analyst
from carteira.analysis.fi_inputs import build_inputs, percentile_rank, rating_value

TODAY = date(2026, 12, 2)
ASOF = "2026-11-30"


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "f.db")
    yield c
    c.close()


def add_position(conn, name, index, rate, maturity, issuer="Banco X", amount=1_000_000,
                 rating=None, fgc=None, liquidity=None):
    with conn:
        asset_id = db.upsert_asset(conn, None, name, "fixed_income", None)
        db.upsert_position(conn, asset_id, 1, amount, ASOF, issuer, index, rate, maturity, amount)
        db.set_fixed_income_fields(conn, asset_id, rating, fgc, liquidity)
    return asset_id


def add_bond(conn, bond, maturity, latest_rate, first_rate=None, days=300):
    """Daily quotes ending 2026-12-01, rising linearly from first_rate to latest_rate."""
    first_rate = latest_rate if first_rate is None else first_rate
    end = date(2026, 12, 1)
    rows = []
    for i in range(days):
        rate = first_rate + (latest_rate - first_rate) * i / (days - 1)
        rows.append((bond, maturity, (end - timedelta(days=days - 1 - i)).isoformat(), rate))
    with conn:
        conn.executemany("INSERT INTO treasury_bonds (bond_name, maturity_date, date, buy_rate, "
                         "source, fetched_at) VALUES (?, ?, ?, ?, 'tesouro', 'x')", rows)


def inputs_of(conn, asset_id):
    asset = conn.execute("SELECT * FROM assets WHERE id = ?", (asset_id,)).fetchone()
    return build_inputs(conn, asset, load_analyst("fixed_income").settings, TODAY)


# --- benchmark comparison per index type -----------------------------------------------
def test_fixed_rate_vs_treasury_prefixado_of_similar_maturity(conn):
    add_bond(conn, "Tesouro Prefixado", "2029-01-01", 12.0, 10.0)
    add_bond(conn, "Tesouro Prefixado", "2033-01-01", 14.0)          # far maturity, ignored
    a = add_position(conn, "CDB Pre", "PRE", 13.0, "2029-03-01")
    inputs = inputs_of(conn, a)
    assert inputs.values["benchmark_spread"].value == pytest.approx(1.0)
    assert "Tesouro Prefixado venc. 2029-01-01" in inputs.values["benchmark_spread"].note
    assert "treasury_bonds" in inputs.values["benchmark_spread"].note


def test_ipca_real_rate_vs_treasury_ipca_plus(conn):
    add_bond(conn, "Tesouro IPCA+", "2035-05-15", 7.5)
    add_bond(conn, "Tesouro Prefixado", "2035-05-15", 13.0)          # wrong family, ignored
    a = add_position(conn, "CRA IPCA", "IPCA", 8.1, "2035-08-15")
    assert inputs_of(conn, a).values["benchmark_spread"].value == pytest.approx(0.6)


def test_cdi_percentage_vs_configured_reference(conn):
    a = add_position(conn, "CDB CDI", "CDI", 112.0, "2028-01-01")
    inputs = inputs_of(conn, a)
    assert inputs.values["benchmark_spread"].value == pytest.approx(12.0)    # reference 100% of CDI
    assert "rate_percentile" not in inputs.values                           # no history for % of CDI


def test_no_comparable_treasury_bond_means_missing(conn):
    add_bond(conn, "Tesouro Prefixado", "2040-01-01", 12.0)
    a = add_position(conn, "CDB Pre", "PRE", 13.0, "2028-01-01")
    assert "benchmark_spread" not in inputs_of(conn, a).values


def test_stale_treasury_quote_is_missing_and_flagged(conn):
    add_bond(conn, "Tesouro Prefixado", "2029-01-01", 12.0)
    a = add_position(conn, "CDB Pre", "PRE", 13.0, "2029-01-01")
    asset = conn.execute("SELECT * FROM assets WHERE id = ?", (a,)).fetchone()
    inputs = build_inputs(conn, asset, load_analyst("fixed_income").settings, date(2027, 1, 20))
    assert inputs.values["benchmark_spread"].stale and inputs.stale


# --- percentile -------------------------------------------------------------------------
def test_percentile_rank():
    assert percentile_rank([1, 2, 3, 4], 3) == 75.0
    assert percentile_rank([1, 2, 3, 4], 0) == 0.0
    assert percentile_rank([1, 2, 3, 4], 9) == 100.0


def test_rate_percentile_uses_treasury_history(conn):
    add_bond(conn, "Tesouro Prefixado", "2029-01-01", 12.0, 8.0)     # history rises from 8 to 12
    a = add_position(conn, "CDB Pre", "PRE", 10.0, "2029-01-01")
    pct = inputs_of(conn, a).values["rate_percentile"].value
    assert 45 < pct < 55                                             # the middle of the history


def test_percentile_needs_enough_history(conn):
    add_bond(conn, "Tesouro Prefixado", "2029-01-01", 12.0, 8.0, days=50)
    a = add_position(conn, "CDB Pre", "PRE", 10.0, "2029-01-01")
    assert "rate_percentile" not in inputs_of(conn, a).values


# --- manual fields ---------------------------------------------------------------------------
def test_rating_normalization():
    scale = load_analyst("fixed_income").settings["rating_scale"]
    assert rating_value("AAA", scale) == 10 and rating_value("brAA+", scale) == 8.5
    assert rating_value("A-", scale) == 7 and rating_value("???", scale) is None
    assert rating_value(None, scale) is None


def test_missing_manual_fields_lower_coverage_without_bad_scores(conn):
    add_bond(conn, "Tesouro Prefixado", "2029-01-01", 12.0, 12.0)
    bare = add_position(conn, "CDB Bare", "PRE", 13.0, "2029-01-01", issuer="A")
    full = add_position(conn, "CDB Full", "PRE", 13.0, "2029-01-01", issuer="B",
                        rating="AAA", fgc=True, liquidity="daily")
    run_id, _ = runner.analyze(conn, load_analyst("fixed_income"), today=TODAY)
    by_name = {r["ticker"]: r for r in runner.run_scores(conn, run_id)}
    assert by_name["CDB Full"]["coverage"] == pytest.approx(1.0)
    assert by_name["CDB Bare"]["coverage"] < by_name["CDB Full"]["coverage"]
    missing = [c for c in runner.criteria_of(conn, by_name["CDB Bare"]["id"])
               if c["input_name"] in ("credit_rating", "fgc", "liquidity")]
    assert len(missing) == 3 and all(c["score"] is None and c["input_value"] is None for c in missing)
    assert bare != full and by_name["CDB Bare"]["status"] == "rated"


def test_too_little_data_is_not_rated(conn):
    add_position(conn, "CDB Nada", "PRE", 13.0, None)             # no maturity, no benchmark
    run_id, _ = runner.analyze(conn, load_analyst("fixed_income"), today=TODAY)
    score = runner.run_scores(conn, run_id)[0]
    assert score["status"] == "not_rated" and score["total_score"] is None


# --- alerts -------------------------------------------------------------------------------------
def codes(conn, asset_id):
    cfg = load_analyst("fixed_income").alerts
    return {a.code: a for a in alerts.evaluate_fixed_income(inputs_of(conn, asset_id), cfg)}


def test_issuer_concentration_alert_sums_positions_of_the_issuer(conn):
    a = add_position(conn, "CDB 1", "CDI", 110, "2030-01-01", issuer="Banco X", amount=15_000_000)
    add_position(conn, "CDB 2", "CDI", 110, "2031-01-01", issuer="banco  x", amount=15_000_000)
    add_position(conn, "CDB 3", "CDI", 110, "2031-01-01", issuer="Banco Y", amount=1_000_000)
    found = codes(conn, a)
    assert found["issuer_concentration"].params["exposure"] == 30_000_000
    other = conn.execute("SELECT id FROM assets WHERE name = 'CDB 3'").fetchone()["id"]
    assert "issuer_concentration" not in codes(conn, other)


def test_exempt_issuer_has_no_concentration_alert(conn):
    a = add_position(conn, "LFT", "SELIC", 100, "2030-01-01", issuer="Tesouro Nacional",
                     amount=90_000_000)
    assert "issuer_concentration" not in codes(conn, a)


def test_maturity_soon_alert(conn):
    soon = add_position(conn, "CDB Soon", "CDI", 110, (TODAY + timedelta(days=30)).isoformat(), issuer="S")
    later = add_position(conn, "CDB Later", "CDI", 110, (TODAY + timedelta(days=400)).isoformat(),
                         issuer="L")
    assert codes(conn, soon)["maturity_soon"].params["days"] == 30
    assert "maturity_soon" not in codes(conn, later)


def test_rate_below_benchmark_alert_for_each_index(conn):
    add_bond(conn, "Tesouro Prefixado", "2029-01-01", 12.0)
    add_bond(conn, "Tesouro IPCA+", "2035-05-15", 7.5)
    pre = add_position(conn, "Pre baixo", "PRE", 11.0, "2029-01-01", issuer="P")
    ipca = add_position(conn, "Ipca baixo", "IPCA", 7.0, "2035-05-15", issuer="I")
    cdi = add_position(conn, "Cdi baixo", "CDI", 95.0, "2030-01-01", issuer="C")
    ok = add_position(conn, "Pre ok", "PRE", 12.5, "2029-01-01", issuer="O")
    for asset in (pre, ipca, cdi):
        assert "rate_below_benchmark" in codes(conn, asset)
    assert "rate_below_benchmark" not in codes(conn, ok)


# --- migration + never-scored classes + CLI ----------------------------------------------------
def test_migration_keeps_existing_positions(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE assets (id INTEGER PRIMARY KEY, ticker TEXT UNIQUE, name TEXT NOT NULL,
            asset_class TEXT NOT NULL CHECK (asset_class IN ('stock','fii','fund','fixed_income')),
            sector TEXT);
        CREATE TABLE positions (id INTEGER PRIMARY KEY, asset_id INTEGER NOT NULL,
            quantity REAL NOT NULL, avg_price INTEGER NOT NULL, as_of_date TEXT NOT NULL,
            issuer TEXT, index_type TEXT, rate REAL, maturity_date TEXT, invested_amount INTEGER,
            UNIQUE (asset_id, as_of_date));
        INSERT INTO assets VALUES (1, NULL, 'CDB Velho', 'fixed_income', NULL);
        INSERT INTO positions VALUES (1, 1, 1, 500000, '2026-01-01', 'Banco Z', 'CDI', 110, '2028-01-01', 500000);
    """)
    old.commit()
    old.close()
    conn = db.connect(path)
    row = conn.execute("SELECT * FROM positions").fetchone()
    assert row["issuer"] == "Banco Z" and row["rate"] == 110 and row["invested_amount"] == 500000
    assert row["credit_rating"] is None and row["fgc_covered"] is None and row["liquidity"] is None
    assert db.set_fixed_income_fields(conn, 1, "AA", True, "daily")
    row = conn.execute("SELECT * FROM positions").fetchone()
    assert (row["credit_rating"], row["fgc_covered"], row["liquidity"]) == ("AA", 1, "daily")
    conn.close()


def test_funds_are_never_scored_and_output_says_so(conn, capsys, monkeypatch):
    class FakeDate(date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(runner, "date", FakeDate)
    with conn:
        db.upsert_asset(conn, "FUNDO1", "Fundo Um", "fund", "Multimercado")
    add_bond(conn, "Tesouro Prefixado", "2029-01-01", 12.0)
    add_position(conn, "CDB Pre", "PRE", 13.0, "2029-01-01", rating="AAA", fgc=True, liquidity="daily")
    path = conn.execute("PRAGMA database_list").fetchone()["file"]
    assert cli.main(["--db", path, "analyze"]) == 0
    out = capsys.readouterr().out
    assert "Ranking de Renda fixa" in out and "Fundos (1 ativo(s))" in out
    assert "não avaliado: tipo ainda não suportado" in out
    assert conn.execute("SELECT COUNT(*) FROM analysis_scores s JOIN assets a ON a.id = s.asset_id "
                        "WHERE a.asset_class = 'fund'").fetchone()[0] == 0
    assert cli.main(["--db", path, "analyze", "FUNDO1"]) == 0
    assert "tipo ainda não suportado" in capsys.readouterr().out
    assert conn.execute("SELECT COUNT(*) FROM analysis_scores s JOIN assets a ON a.id = s.asset_id "
                        "WHERE a.asset_class = 'fund'").fetchone()[0] == 0


def test_cli_explain_fixed_income_by_name_and_id_and_set_fi(conn, capsys, monkeypatch):
    class FakeDate(date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(runner, "date", FakeDate)
    add_bond(conn, "Tesouro Prefixado", "2029-01-01", 12.0, 10.0)
    asset_id = add_position(conn, "CDB Pre", "PRE", 13.0, "2029-01-01")
    path = conn.execute("PRAGMA database_list").fetchone()["file"]
    assert cli.main(["--db", path, "set-fi", "CDB Pre", "--rating", "AA", "--fgc", "sim",
                     "--liquidity", "daily"]) == 0
    assert cli.main(["--db", path, "set-fi", "CDB Pre", "--fgc", "talvez"]) == 1
    assert cli.main(["--db", path, "set-fi", "CDB Pre"]) == 1
    assert cli.main(["--db", path, "set-fi", "Inexistente", "--rating", "A"]) == 1
    capsys.readouterr()
    assert cli.main(["--db", path, "analyze", "CDB Pre"]) == 0
    assert "Ranking de Renda fixa" in capsys.readouterr().out
    for key in ("CDB Pre", str(asset_id)):
        assert cli.main(["--db", path, "explain", key]) == 0
        out = capsys.readouterr().out
        assert "Taxa contra a referência" in out and "Peso" in out and "treasury_bonds" in out
        assert "Rating de crédito" in out and "informado manualmente" in out
