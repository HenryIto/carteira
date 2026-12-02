"""Market ranking of stocks (candidate search, step 3b): filters, market value, P/E and P/B, service, CLI."""

import argparse

import pytest

from carteira import cli, db, messages as m, universe_rank
from carteira.analysis import config as analyst_config
from carteira.analysis.universe_inputs import Close, build_stock_inputs, market_cap
from carteira.services import universe_rank as rank_service
from test_universe_rank import TODAY, FakeProvider, real_config_text, small_shortlist

SETTINGS = analyst_config.load_analyst("stock").settings
CFG = universe_rank.parse_config(real_config_text())


# --- configuration and filters ----------------------------------------------------------
def test_real_config_has_stock_filters():
    assert CFG.stock_registration == ("ATIVO",) and CFG.stock_issuer_status == ("FASE OPERACIONAL",)
    assert CFG.min_equity_cents == 500_000_000 * 100 and CFG.max_statement_age_months == 6
    assert SETTINGS["price_max_age_days"] == 10


def test_stock_filter_config_errors_are_pt_br():
    text = real_config_text()
    with pytest.raises(universe_rank.RankConfigError, match="falta a chave 'universe_stock_filters.min_equity_brl'"):
        universe_rank.parse_config(text.replace("min_equity_brl = 500000000", ""))
    with pytest.raises(universe_rank.RankConfigError, match="lista de textos"):
        universe_rank.parse_config(text.replace('issuer_status = ["Fase Operacional"]', 'issuer_status = "x"'))


def company(**kw):
    base = dict(registration_status="Ativo", issuer_status="Fase Operacional", unsupported_sector=False,
                has_shares=True, last_statement="2026-09-30", equity_cents=1_000_000_000_00)
    base.update(kw)
    return universe_rank.CompanyFacts(**base)


@pytest.mark.parametrize("kw,reason", [
    ({}, None),
    ({"registration_status": "Cancelado"}, "registration"),
    ({"issuer_status": "Recuperação Judicial"}, "issuer_status"),
    ({"issuer_status": "FASE OPERACIONAL"}, None),               # case and accents do not matter
    ({"unsupported_sector": True}, "unsupported_sector"),
    ({"has_shares": False}, "units_only"),
    ({"last_statement": None}, "no_statements"),
    ({"last_statement": "2026-03-31"}, None),                    # 6 months: still in
    ({"last_statement": "2025-12-31"}, "old_statements"),
    ({"equity_cents": -5}, "equity"),
    ({"equity_cents": 499_999_999_99}, "equity"),
])
def test_stock_exclusion_reasons(kw, reason):
    assert universe_rank.stock_exclusion(company(**kw), "2026-09-30", CFG) == reason


# --- market value, P/E and P/B -----------------------------------------------------------
def shares_row(ref="2026-09-30", on=1_000, pn=500, on_t=100, pn_t=0):
    return {"reference_date": ref, "period_type": "ITR", "ordinary": on, "preferred": pn, "total": on + pn,
            "ordinary_treasury": on_t, "preferred_treasury": pn_t, "treasury": on_t + pn_t,
            "source_file": "itr_cia_aberta_2026.zip", "source_rows": "itr_cia_aberta_composicao_capital_2026.csv#7"}


ON, PN = "Ações Ordinárias", "Ações Preferenciais"


def test_market_cap_uses_each_class_price_and_excludes_treasury():
    cap = market_cap(shares_row(), {"XPTO3": (ON, Close("2026-12-01", 10_00, "fake")),
                                    "XPTO4": (PN, Close("2026-12-01", 8_00, "fake")),
                                    "XPTO11": ("Units", Close("2026-12-01", 99_00, "fake"))})
    assert cap.cents == 900 * 10_00 + 500 * 8_00 and not cap.estimated
    assert "XPTO3 R$ 10,00 em 2026-12-01 (fonte fake) × 900 ações ON" in cap.note
    assert "composicao_capital_2026.csv#7" in cap.note and "XPTO11" not in cap.note


def test_market_cap_class_without_price_is_estimated_and_none_without_prices():
    cap = market_cap(shares_row(), {"XPTO3": (ON, Close("2026-12-01", 10_00, "fake"))})
    assert cap.cents == 1_400 * 10_00 and cap.estimated and "ESTIMADO" in cap.note
    assert market_cap(shares_row(), {}) is None
    assert market_cap(shares_row(on=0, pn=0, on_t=0), {"XPTO3": (ON, Close("2026-12-01", 1, "x"))}) is None


def statements(revenue_q=100_00, ni_q=20_00, equity=400_00, years=(2024, 2025, 2026), last_q=3):
    """Year-to-date DRE lines of quarterly ITRs and annual DFPs, the way the CVM files carry them."""
    rows = []
    for year in years:
        for q, end in ((1, "03-31"), (2, "06-30"), (3, "09-30"), (4, "12-31")):
            if year == years[-1] and q > last_q:
                break
            rows.append({"reference_date": f"{year}-{end}", "period_type": "DFP" if q == 4 else "ITR",
                         "period_start": f"{year}-01-01", "revenue_cents": revenue_q * q, "net_income_cents": ni_q * q,
                         "ebit_cents": 30_00 * q, "equity_cents": equity, "gross_debt_cents": 50_00, "cash_cents": 20_00,
                         "source_file": f"itr_cia_aberta_{year}.zip", "source_rows": "x"})
    return rows


def closes(on=10_00, pn=8_00, day="2026-12-01"):
    return {"XPTO3": (ON, Close(day, on, "fake")), "XPTO4": (PN, Close(day, pn, "fake"))}


def test_statement_inputs_without_price_leave_pe_pb_missing():
    out, cap = build_stock_inputs(statements(), [shares_row()], None, SETTINGS, TODAY)
    assert cap is None and out.values["roe"].value == pytest.approx(80_00 / 400_00 * 100)
    assert out.values["earnings_consistency"].value == 100.0 and out.values["revenue_growth"].value == 0.0
    assert out.values["pe"].value is None and "lista curta" in out.values["pe"].note


def test_pe_and_pb_from_market_value():
    out, cap = build_stock_inputs(statements(), [shares_row()], closes(), SETTINGS, TODAY)
    assert cap.cents == 13_000_00
    assert out.values["pe"].value == pytest.approx(13_000_00 / 80_00)              # TTM net income 4 x 20
    assert out.values["pb"].value == pytest.approx(13_000_00 / 400_00)
    assert "lucro líquido 12m R$ 80,00" in out.values["pe"].note and "XPTO4 R$ 8,00" in out.values["pb"].note


def test_loss_stale_price_and_missing_share_count():
    out, _ = build_stock_inputs(statements(ni_q=-5_00), [shares_row()], closes(), SETTINGS, TODAY)
    assert out.values["pe"].value is None and "não positivo" in out.values["pe"].note
    assert out.values["pb"].value is not None
    out, cap = build_stock_inputs(statements(), [shares_row()], closes(day="2026-11-01"), SETTINGS, TODAY)
    assert cap is None and out.values["pe"].value is None and ("price", "2026-11-01") in out.stale
    out, _ = build_stock_inputs(statements(), [shares_row(ref="2026-12-31")], closes(), SETTINGS, TODAY)
    assert "não informada" in out.values["pe"].note                              # count newer than statements


# --- service ------------------------------------------------------------------------------
@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "s.db")
    yield c
    c.close()


def add_company(conn, cnpj, name, tickers, *, sector="Máquinas e Equipamentos", issuer="Fase Operacional",
                rows=None, shares=True, **stmt):
    conn.execute("INSERT INTO universe_company VALUES (?, '1', ?, ?, 'Ativo', ?, '2026-01-01', 'cvm', 'now', "
                 "'fca_cia_aberta_2026.zip', 'geral#1')", (cnpj, name, sector, issuer))
    for ticker, security in tickers:
        conn.execute("INSERT INTO universe_ticker VALUES (?, ?, ?, 'Novo Mercado', '2026-01-01', 'cvm', 'now', "
                     "'fca_cia_aberta_2026.zip', 'vm#1')", (ticker, cnpj, security))
    for r in statements(**stmt) if rows is None else rows:
        conn.execute("INSERT INTO universe_company_statements VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'cvm', 'now', ?, ?)",
                     (cnpj, r["reference_date"], r["period_type"], r["period_start"], r["revenue_cents"],
                      r["net_income_cents"], r["ebit_cents"], r["equity_cents"], r["gross_debt_cents"],
                      r["cash_cents"], r["source_file"], r["source_rows"]))
    if shares:
        s = shares_row()
        conn.execute("INSERT INTO universe_company_shares VALUES (?, ?, 'ITR', ?, ?, ?, ?, ?, ?, 'cvm', 'now', ?, ?)",
                     (cnpj, s["reference_date"], s["ordinary"], s["preferred"], s["total"], s["ordinary_treasury"],
                      s["preferred_treasury"], s["treasury"], s["source_file"], s["source_rows"]))
    conn.commit()


BIG = 2_000_000_000_00          # equity above the R$ 500 million minimum


@pytest.fixture
def market(conn):
    add_company(conn, "1" * 14, "BOA SA", [("BOAS3", ON), ("BOAS4", PN), ("BOAS11", "Units")], equity=BIG)
    add_company(conn, "2" * 14, "MEDIA SA", [("MEDI3", ON)], equity=BIG, ni_q=5_00)
    add_company(conn, "3" * 14, "FECHADA SA", [("FECH3", ON)], equity=BIG, ni_q=19_00)   # no quotes any more
    add_company(conn, "4" * 14, "BANCO SA", [("BANC4", PN)], sector="Bancos", equity=BIG)
    add_company(conn, "5" * 14, "PEQUENA SA", [("PEQU3", ON)], equity=1_000_00)
    add_company(conn, "6" * 14, "UNIT SA", [("UNIT11", "Units")], equity=BIG)
    add_company(conn, "7" * 14, "ANTIGA SA", [("ANTI3", ON)], equity=BIG, years=(2024, 2025), last_q=1)
    add_company(conn, "8" * 14, "RJ SA", [("RJSA3", ON)], equity=BIG, issuer="Recuperação Judicial")
    return conn


def test_run_stock_filters_shortlists_and_prices_every_class(market, monkeypatch, tmp_path):
    small_shortlist(monkeypatch, tmp_path, 2)
    provider = FakeProvider({"BOAS3": 10_00, "BOAS4": 8_00})
    run = rank_service.run(market, "stock", TODAY, provider)
    assert run.ranked == 3 and run.asset_class == "stock" and run.universe_reference == "2026-09-30"
    assert {k: n for k, n in run.excluded.items() if n} == {
        "unsupported_sector": 1, "units_only": 1, "old_statements": 1, "equity": 1, "issuer_status": 1}
    assert sorted(provider.calls) == ["BOAS3", "BOAS4", "FECH3"]                  # shortlist only, no units
    by = {a.name: a for a in run.assets}
    boa = by["BOA SA"]
    assert boa.ticker == "BOAS3, BOAS4" and boa.tickers == ["BOAS3", "BOAS4"] and boa.status == "rated"
    assert boa.market_cap_cents == 900 * 10_00 + 500 * 8_00 and boa.kind == "Máquinas e Equipamentos"
    notes = {c.name: c.note for c in boa.criteria}
    assert "composicao_capital" in notes["pe"] and "itr_cia_aberta_2026.zip" in notes["roe"]
    assert by["FECHADA SA"].status == "no_price" and by["FECHADA SA"].total is None    # never rated without a price
    assert by["MEDIA SA"].status == "pre_only"
    assert run.assets[0].name == "BOA SA"
    assert run.price_failures == ["FECH3: " + m.UPDATE_NO_PRICE_DATA]                 # said, not hidden
    assert market.execute("SELECT COUNT(*) FROM analysis_scores").fetchone()[0] == 0
    assert market.execute("SELECT COUNT(*) FROM assets").fetchone()[0] == 0
    assert rank_service.latest(market, "stock").id == run.id and rank_service.latest(market, "fii") is None


def test_holding_marks_any_ticker_of_the_company(market, monkeypatch, tmp_path):
    small_shortlist(monkeypatch, tmp_path, 1)
    db.upsert_asset(market, "BOAS4", "Boa", "stock", None)
    market.commit()
    run = rank_service.run_stock(market, TODAY, fetch_prices=False)
    assert next(a for a in run.assets if a.name == "BOA SA").holding == "registered"
    assert not any(a.shortlisted for a in run.assets)


def test_stock_ranking_errors_are_pt_br(conn):
    with pytest.raises(rank_service.RankError, match="universo de mercado ainda não foi baixado"):
        rank_service.run_stock(conn, TODAY, fetch_prices=False)
    add_company(conn, "1" * 14, "BOA SA", [("BOAS3", ON)], rows=[])
    with pytest.raises(rank_service.RankError, match="demonstrações"):
        rank_service.run_stock(conn, TODAY, fetch_prices=False)


def test_old_rank_table_is_rebuilt_keeping_rows(tmp_path):
    path = tmp_path / "old.db"
    conn = db.connect(path)
    conn.execute("INSERT INTO universe_rank_runs VALUES (1, 'now', 'fii', 'h', NULL, 1, '{}', '[]')")
    conn.execute("DROP TABLE universe_rank_scores")
    conn.execute("CREATE TABLE universe_rank_scores (id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL, ticker TEXT "
                 "NOT NULL, cnpj TEXT NOT NULL, name TEXT NOT NULL, kind TEXT, criteria_set TEXT, net_worth_cents "
                 "INTEGER, pre_score REAL, shortlisted INTEGER NOT NULL, total_score REAL, coverage REAL NOT NULL, "
                 "status TEXT NOT NULL CHECK (status IN ('rated', 'not_rated', 'no_criteria_set', 'pre_only')), "
                 "price_cents INTEGER, price_date TEXT, price_source TEXT)")
    conn.execute("INSERT INTO universe_rank_scores (run_id, ticker, cnpj, name, shortlisted, coverage, status) "
                 "VALUES (1, 'GOOD11', '1', 'G', 0, 0.5, 'pre_only')")
    conn.commit()
    conn.close()
    conn = db.connect(path)
    row = conn.execute("SELECT ticker, market_cap_cents FROM universe_rank_scores").fetchone()
    assert tuple(row) == ("GOOD11", None)
    conn.execute("INSERT INTO universe_rank_scores (run_id, ticker, cnpj, name, shortlisted, coverage, status) "
                 "VALUES (1, 'X3', '1', 'X', 1, 1, 'no_price')")
    conn.close()


# --- CLI -----------------------------------------------------------------------------------
def test_cli_rank_stock(market, monkeypatch, tmp_path, capsys):
    small_shortlist(monkeypatch, tmp_path, 1)
    monkeypatch.setattr(rank_service, "date", type("D", (), {"today": staticmethod(lambda: TODAY)}))
    args = argparse.Namespace(asset_class="stock", last=False, no_prices=False, all=False, detail=True)
    assert cli.cmd_rank(args, market, provider=FakeProvider({"BOAS3": 10_00, "BOAS4": 8_00})) == 0
    out = capsys.readouterr().out
    assert "Ranking do mercado: Ações" in out and "config/analysts/stock.toml" in out
    assert "1 setor não avaliado pelo analista" in out and "BOAS3, BOAS4" in out
    assert "P/L" in out and "valor de mercado R$ 13.000,00" in out and "Máquinas e Equipamentos" in out
    assert "MEDI3" not in out
    args = argparse.Namespace(asset_class="stock", last=True, no_prices=False, all=True, detail=False)
    assert cli.cmd_rank(args, market) == 0 and "MEDI3" in capsys.readouterr().out
    parsed = cli.build_parser().parse_args(["rank", "--class", "stock", "--last"])
    assert parsed.asset_class == "stock"


def test_cli_rank_stock_without_runs(conn, capsys):
    args = argparse.Namespace(asset_class="stock", last=True, no_prices=False, all=False, detail=False)
    assert cli.cmd_rank(args, conn) == 0
    assert m.RANK_CLI_NONE.format(asset_class="stock") in capsys.readouterr().out
