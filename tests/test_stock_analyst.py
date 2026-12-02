"""Stock analyst: TTM construction, criteria, financial-sector exclusion, missing share count."""

from datetime import date

import pytest

from carteira import cli, db
from carteira.analysis import runner, ttm
from carteira.analysis.config import load_analyst
from carteira.analysis.stock_inputs import build_inputs

TODAY = date(2026, 12, 2)
QUARTER_ENDS = ((3, 31), (6, 30), (9, 30), (12, 31))


def seed(conn, asset_id, quarters, equity=400_000, debt=200_000, cash=100_000, skip=()):
    """Insert DFP/ITR rows (YTD) from {(year, q): (revenue, net_income, ebit)} quarter values."""
    years = sorted({y for y, _ in quarters})
    for year in years:
        ytd = [0, 0, 0]
        for q in (1, 2, 3, 4):
            if (year, q) not in quarters:
                break
            ytd = [a + b for a, b in zip(ytd, quarters[(year, q)])]
            if (year, q) in skip:
                continue
            month, day = QUARTER_ENDS[q - 1]
            conn.execute(
                "INSERT INTO company_statements (asset_id, reference_date, period_type, period_start, "
                "revenue_cents, net_income_cents, ebit_cents, equity_cents, gross_debt_cents, "
                "cash_cents, source, fetched_at, source_file, source_rows) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'cvm', 'x', 'itr_cia_aberta_2026.zip', '1')",
                (asset_id, date(year, month, day).isoformat(), "DFP" if q == 4 else "ITR",
                 f"{year}-01-01", *ytd, equity, debt, cash))
    conn.commit()


def quarters_table(rev26=110_000, loss=None):
    table = {}
    for year in (2024, 2025, 2026):
        for q in (1, 2, 3, 4):
            if year == 2026 and q == 4:
                continue
            rev = rev26 if year == 2026 else 100_000
            table[(year, q)] = (rev, 10_000, 15_000)
    if loss:
        table[loss] = (100_000, -5_000, 15_000)
    return table


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "s.db")
    yield c
    c.close()


def make_stock(conn, ticker="ACAO3", sector="Energia"):
    with conn:
        return db.upsert_asset(conn, ticker, ticker + " SA", "stock", sector)


def stmts(conn, asset_id):
    return ttm.index_statements(
        conn.execute("SELECT * FROM company_statements WHERE asset_id = ?", (asset_id,)).fetchall())


def test_ttm_is_built_from_dfp_plus_itr_difference(conn):
    asset = make_stock(conn)
    seed(conn, asset, quarters_table())
    s = stmts(conn, asset)
    # 12m to 2026-09-30 = DFP 2025 (400k) + YTD 2026 Q3 (330k) - YTD 2025 Q3 (300k)
    assert ttm.ttm_at(s, date(2026, 9, 30), "revenue_cents") == 430_000
    assert ttm.ttm_at(s, date(2025, 12, 31), "revenue_cents") == 400_000     # a DFP is its own TTM
    assert ttm.quarter_flow(s, date(2025, 12, 31), "net_income_cents") == 10_000   # Q4 = DFP - ITR Q3
    assert ttm.quarter_flow(s, date(2026, 3, 31), "revenue_cents") == 110_000      # Q1 = YTD


def test_ttm_is_none_when_a_component_is_missing_never_annualized(conn):
    asset = make_stock(conn)
    seed(conn, asset, quarters_table(), skip={(2025, 3)})      # prior-year ITR Q3 absent
    s = stmts(conn, asset)
    assert ttm.ttm_at(s, date(2026, 9, 30), "revenue_cents") is None
    assert ttm.quarter_flow(s, date(2025, 12, 31), "revenue_cents") is None   # Q4 needs ITR Q3


def test_stock_inputs_values_and_sources(conn):
    asset_id = make_stock(conn)
    seed(conn, asset_id, quarters_table(loss=(2025, 2)))
    asset = conn.execute("SELECT * FROM assets WHERE id = ?", (asset_id,)).fetchone()
    inputs = build_inputs(conn, asset, load_analyst("stock").settings, TODAY)
    v = inputs.values
    assert v["roe"].value == pytest.approx(10.0)          # TTM NI 40k / equity 400k
    assert v["net_margin"].value == pytest.approx(40_000 / 430_000 * 100)
    assert v["revenue_growth"].value == pytest.approx(7.5)
    assert v["net_debt_ebit"].value == pytest.approx(100_000 / 60_000)
    assert v["earnings_growth"].value == pytest.approx(60.0)     # TTM NI 40k vs 25k a year earlier
    assert v["earnings_consistency"].value == pytest.approx(87.5)
    assert "itr_cia_aberta_2026.zip" in v["roe"].note and "2026-09-30" in v["roe"].note


def test_earnings_consistency_counts_last_eight_quarters(conn):
    asset = make_stock(conn)
    seed(conn, asset, quarters_table(loss=(2025, 2)))
    share = ttm.positive_share(stmts(conn, asset), date(2026, 9, 30), 8)
    assert share == (7 / 8, 7)


def test_earnings_consistency_needs_all_quarters(conn):
    asset = make_stock(conn)
    seed(conn, asset, {k: v for k, v in quarters_table().items() if k[0] >= 2025})
    assert ttm.positive_share(stmts(conn, asset), date(2026, 9, 30), 8) is None


def test_non_positive_ebit_or_base_gives_no_value(conn):
    asset_id = make_stock(conn)
    table = {k: (v[0], v[1], -1_000) for k, v in quarters_table().items()}
    seed(conn, asset_id, table)
    asset = conn.execute("SELECT * FROM assets WHERE id = ?", (asset_id,)).fetchone()
    v = build_inputs(conn, asset, load_analyst("stock").settings, TODAY).values
    assert "net_debt_ebit" not in v and "roe" in v


def test_stale_statements_are_missing_and_alerted(conn):
    asset_id = make_stock(conn)
    seed(conn, asset_id, quarters_table())
    asset = conn.execute("SELECT * FROM assets WHERE id = ?", (asset_id,)).fetchone()
    inputs = build_inputs(conn, asset, load_analyst("stock").settings, date(2027, 6, 1))
    assert inputs.values["roe"].stale and inputs.values["roe"].value is None
    assert inputs.stale


def test_stock_is_rated_and_valuation_is_skipped_without_share_count(conn):
    asset_id = make_stock(conn)
    seed(conn, asset_id, quarters_table())
    analyst = load_analyst("stock")
    run_id, _ = runner.analyze(conn, analyst, today=TODAY)
    score = runner.run_scores(conn, run_id)[0]
    assert score["status"] == "rated" and score["coverage"] == pytest.approx(1.0)
    by_input = {c["input_name"]: c for c in runner.criteria_of(conn, score["id"])}
    assert by_input["pe"]["input_value"] is None and by_input["pb"]["score"] is None
    assert "quantidade de ações indisponível" in by_input["pe"]["source_note"]
    assert by_input["roe"]["score"] == pytest.approx(5.0)       # ROE 10% between worst 5 / best 15


@pytest.mark.parametrize("sector", ["Bancos", "Seguradoras", "Intermediários Financeiros", "Previdência"])
def test_financial_sector_is_never_scored(conn, sector):
    asset_id = make_stock(conn, "BANC3", sector)
    seed(conn, asset_id, quarters_table())
    run_id, _ = runner.analyze(conn, load_analyst("stock"), today=TODAY)
    score = runner.run_scores(conn, run_id)[0]
    assert score["status"] == "not_rated" and score["reason"] == "unsupported_sector"
    assert score["total_score"] is None
    assert runner.criteria_of(conn, score["id"]) == []


def test_unknown_sector_is_not_scored(conn):
    make_stock(conn, "SEMSET3", None)
    run_id, _ = runner.analyze(conn, load_analyst("stock"), today=TODAY)
    assert runner.run_scores(conn, run_id)[0]["status"] == "no_criteria_set"


def test_cli_explain_stock_shows_skipped_valuation(conn, capsys, monkeypatch):
    class FakeDate(date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(runner, "date", FakeDate)
    asset_id = make_stock(conn)
    seed(conn, asset_id, quarters_table())
    make_stock(conn, "BANC3", "Bancos")
    path = conn.execute("PRAGMA database_list").fetchone()["file"]
    assert cli.main(["--db", path, "analyze"]) == 0
    out = capsys.readouterr().out
    assert "Ranking de Ações" in out and "setor ainda não suportado" in out
    assert cli.main(["--db", path, "explain", "ACAO3"]) == 0
    out = capsys.readouterr().out
    assert "ROE 12m" in out and "quantidade de ações indisponível" in out and "CVM" in out
    assert cli.main(["--db", path, "explain", "BANC3"]) == 0
    assert "setor ainda não suportado" in capsys.readouterr().out
