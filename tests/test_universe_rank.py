"""Market ranking of the universe (candidate search, step 3): config, filters, FII inputs, service, CLI."""

import argparse
from datetime import date, timedelta

import pytest

from carteira import cli, db, messages as m, needs, universe_rank
from carteira.analysis import derived
from carteira.analysis.universe_inputs import Close, build_fii_inputs
from carteira.collectors.prices import PriceBar, ProviderError
from carteira.services import universe_rank as rank_service

TODAY = date(2026, 12, 2)
SETTINGS = {"max_age_days": 75, "price_max_age_days": 10, "dy_window_months": 12, "trend_months": 6,
            "trend_min_points": 4, "cdi_min_observations": 230}
MONTHS = [f"2025-{m:02d}-01" for m in range(10, 13)] + [f"2026-{m:02d}-01" for m in range(1, 11)]   # 13 months


# --- configuration -----------------------------------------------------------------
def real_config_text():
    return needs.CONFIG_FILE.read_text(encoding="utf-8")


def test_real_config_parses_in_both_parsers():
    cfg = universe_rank.parse_config(real_config_text())
    assert cfg.target_public == ("INVESTIDORES EM GERAL",) and cfg.min_net_worth_cents == 200_000_000 * 100
    assert cfg.fiagro_name_keywords == ("FIAGRO",) and len(cfg.config_hash) == 64
    needs.parse_config(real_config_text())                       # the diagnosis ignores the ranking sections


@pytest.mark.parametrize("old,new,error", [
    ("include_fiagro = false", "include_fiagro = 0", "true ou false"),
    ('target_public = ["INVESTIDORES EM GERAL"]', 'target_public = ["TODOS"]', "público-alvo 'TODOS'"),
    ('target_public = ["INVESTIDORES EM GERAL"]', 'target_public = "INVESTIDORES EM GERAL"', "lista de textos"),
    ("shortlist_per_class = 20", "shortlist_per_class = 0", "entre 1 e 500"),
    ("min_coverage = 0.5", "min_coverage = 0.5\nextra = 1", "desconhecida 'universe_rank.extra'"),
    ("min_holders = 2000", "", "falta a chave 'universe_filters.min_holders'"),
])
def test_config_errors_are_pt_br(old, new, error):
    text = real_config_text()
    assert old in text
    with pytest.raises(universe_rank.RankConfigError, match=error):
        universe_rank.parse_config(text.replace(old, new))


# --- filters and shortlist -----------------------------------------------------------
CFG = universe_rank.parse_config(real_config_text())


def facts(**kw):
    base = dict(name="FUNDO X FII", target_public="INVESTIDORES EM GERAL", exclusive=False, last_report="2026-10-01",
                net_worth_cents=500_000_000_00, holders=10_000)
    base.update(kw)
    return universe_rank.FundFacts(**base)


@pytest.mark.parametrize("kw,reason", [
    ({}, None),
    ({"target_public": "INVESTIDOR QUALIFICADO"}, "target_public"),
    ({"exclusive": True}, "exclusive"),
    ({"name": "TANE FZMG FIAGRO"}, "fiagro"),
    ({"name": "ZAGROS RENDA IMOBILIÁRIA FII"}, None),          # "AGRO" inside a manager name is not a FIAGRO
    ({"last_report": None}, "no_report"),
    ({"last_report": "2026-07-01"}, None),                      # 3 months: still in
    ({"last_report": "2026-06-01"}, "old_report"),
    ({"net_worth_cents": 199_999_999_99}, "net_worth"),
    ({"holders": None}, "holders"),
])
def test_exclusion_reasons(kw, reason):
    assert universe_rank.exclusion(facts(**kw), "2026-10-01", CFG) == reason


def test_shortlist_best_pre_score_then_net_worth():
    entries = [("AAAA11", 5.0, 10), ("BBBB11", None, 99), ("CCCC11", 8.0, 1), ("DDDD11", 5.0, 50)]
    assert universe_rank.shortlist(entries, 3) == ["CCCC11", "DDDD11", "AAAA11"]
    assert universe_rank.shortlist(entries, 10)[-1] == "BBBB11"


# --- FII inputs ------------------------------------------------------------------------
def month_row(ref, dy=0.009, worth=500_000_000_00, shares=5_000_000, liabilities=10_000_000_00):
    return {"reference_date": ref, "net_worth_cents": worth, "shares_outstanding": shares,
            "dividend_yield_month": dy, "liabilities_cents": liabilities, "holders": 10_000,
            "source_file": "inf_mensal_fii_2026.zip", "source_rows": f"complemento#{ref[:7]}"}


def cdi_obs(rate=14.0, last=TODAY - timedelta(days=1)):
    return [((last - timedelta(days=i)).isoformat(), rate) for i in range(380, -1, -1)
            if (last - timedelta(days=i)).weekday() < 5]


def test_inputs_without_price_have_trend_and_leverage_only():
    out = build_fii_inputs([month_row(r) for r in MONTHS], None, cdi_obs(), SETTINGS, TODAY)
    assert out.values["nav_per_share"].value == pytest.approx(100.0)
    assert out.values["leverage"].value == pytest.approx(2.0)
    assert "passivo R$ 10.000.000,00" in out.values["leverage"].note
    assert out.values["dividend_trend"].value == pytest.approx(0.0)
    assert "ESTIMADO" in out.values["dividend_trend"].note
    assert "pvp" not in out.values and "dy_vs_cdi" not in out.values
    assert out.series["dividend_per_share"]["2026-10"] == pytest.approx(0.9)       # 0.9% x R$ 100


def test_inputs_with_price_have_pvp_and_dy_vs_cdi():
    price = Close("2026-12-01", 90_00, "yfinance")
    out = build_fii_inputs([month_row(r) for r in MONTHS], price, cdi_obs(), SETTINGS, TODAY)
    assert out.values["pvp"].value == pytest.approx(0.9)
    assert "R$ 90,00 em 2026-12-01" in out.values["pvp"].note
    dy = 12 * 0.9 / 90                                                               # 12% a year
    assert out.values["dy_vs_cdi"].value == pytest.approx(dy / derived.cdi_12m(cdi_obs(), 230))


def test_zero_dividend_yield_every_month_is_not_reported_not_zero():
    out = build_fii_inputs([month_row(r, dy=0.0) for r in MONTHS], Close("2026-12-01", 90_00, "x"), cdi_obs(),
                           SETTINGS, TODAY)
    assert out.values["dy_vs_cdi"].value is None and out.values["dividend_trend"].value is None
    assert "zero em todos os meses" in out.values["dy_vs_cdi"].note


def test_negative_yield_is_dropped_and_old_report_is_stale():
    rows = [month_row(r) for r in MONTHS]
    rows[-1]["dividend_yield_month"] = -0.001
    out = build_fii_inputs(rows, None, cdi_obs(), SETTINGS, TODAY)
    assert "2026-10" not in out.series["dividend_per_share"]
    old = build_fii_inputs([month_row(r) for r in MONTHS[:6]], None, cdi_obs(), SETTINGS, TODAY)   # ends 2026-03
    assert old.values["leverage"].stale and ("cvm", "2026-03") in old.stale


def test_stale_price_gives_no_pvp():
    out = build_fii_inputs([month_row(r) for r in MONTHS], Close("2026-11-01", 90_00, "x"), cdi_obs(), SETTINGS, TODAY)
    assert out.values["pvp"].value is None and "dy_vs_cdi" not in out.values


# --- service ----------------------------------------------------------------------------
@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "r.db")
    yield c
    c.close()


def add_fund(conn, ticker, cnpj, *, kind="brick", dy=0.009, worth=500_000_000_00, public="INVESTIDORES EM GERAL",
             months=MONTHS, liabilities=10_000_000_00):
    conn.execute("INSERT INTO universe_fii (cnpj, ticker, ticker_status, isin, name, segment, target_public, exclusive, "
                 "listed, reference_date, source, fetched_at, source_file, source_rows) "
                 "VALUES (?, ?, 'derived', ?, ?, 'Outros', ?, 0, 1, ?, 'cvm', 'now', 'f.zip', 'geral#1')",
                 (cnpj, ticker, f"BR{ticker[:4]}CTF000", f"FUNDO {ticker}", public, months[-1]))
    mix = {"brick": (100, 0, 0), "paper": (0, 100, 0), "fof": (0, 0, 100), "hybrid": (50, 50, 0)}[kind]
    for ref in months:
        conn.execute("INSERT INTO universe_fii_monthly (cnpj, reference_date, net_worth_cents, shares_outstanding, "
                     "dividend_yield_month, holders, total_assets_cents, liabilities_cents, invested_cents, "
                     "real_estate_cents, receivables_cents, fii_shares_cents, source, fetched_at, source_file, "
                     "source_rows) VALUES (?, ?, ?, 5000000, ?, 10000, ?, ?, 100, ?, ?, ?, 'cvm', 'now', "
                     "'inf_mensal_fii_2026.zip', 'complemento#1')",
                     (cnpj, ref, worth, dy, worth, liabilities, *mix))
    conn.commit()


def add_cdi(conn):
    conn.executemany("INSERT INTO rates (name, date, value, source, fetched_at) VALUES ('cdi', ?, ?, 'bcb', 'now')",
                     cdi_obs())
    conn.commit()


class FakeProvider:
    source = "fake"

    def __init__(self, closes, fail=()):
        self.closes, self.fail, self.calls = closes, fail, []

    def fetch(self, ticker, start, end):
        self.calls.append(ticker)
        if ticker in self.fail:
            raise ProviderError("sem rede")
        return [PriceBar(end.isoformat(), self.closes[ticker])] if ticker in self.closes else []


@pytest.fixture
def universe(conn):
    add_fund(conn, "GOOD11", "1" * 14, dy=0.010)                 # cheap after price, high yield
    add_fund(conn, "PAPR11", "2" * 14, kind="paper")
    add_fund(conn, "MIXD11", "3" * 14, kind="hybrid")             # no criteria set for hybrids
    add_fund(conn, "SMAL11", "4" * 14, worth=1_000_000_00)        # below minimum net worth
    add_fund(conn, "QUAL11", "5" * 14, public="INVESTIDOR QUALIFICADO")
    add_fund(conn, "LEVR11", "6" * 14, liabilities=400_000_000_00)  # heavy leverage: worst pre-score
    add_cdi(conn)
    return conn


def small_shortlist(monkeypatch, tmp_path, size):
    path = tmp_path / "candidates.toml"
    path.write_text(real_config_text().replace("shortlist_per_class = 20", f"shortlist_per_class = {size}"),
                    encoding="utf-8")
    monkeypatch.setattr(universe_rank, "CONFIG_FILE", path)


def test_run_filters_shortlists_prices_and_stores_separately(universe, monkeypatch, tmp_path):
    small_shortlist(monkeypatch, tmp_path, 2)
    provider = FakeProvider({"GOOD11": 90_00, "PAPR11": 100_00})
    run = rank_service.run_fii(universe, TODAY, provider)
    assert run.ranked == 4 and run.excluded["net_worth"] == 1 and run.excluded["target_public"] == 1
    assert sorted(provider.calls) == ["GOOD11", "PAPR11"]                       # prices for the shortlist only
    by = {a.ticker: a for a in run.assets}
    assert by["GOOD11"].shortlisted and by["GOOD11"].status == "rated" and by["GOOD11"].price_cents == 90_00
    assert by["LEVR11"].status == "pre_only" and by["LEVR11"].total is None and by["LEVR11"].pre_score is not None
    assert by["MIXD11"].status == "no_criteria_set" and by["MIXD11"].kind == "hybrid"
    assert [a.ticker for a in run.assets][:2] == ["GOOD11", "PAPR11"]           # rated first, best total first
    notes = {c.name: c.note for c in by["GOOD11"].criteria}
    assert "relatório gerencial" in notes["vacancy_financial"] and "yfinance" not in notes["pvp"]
    assert "fake" in notes["pvp"] and "2026-12-02" in notes["pvp"] and "inf_mensal_fii_2026.zip" in notes["leverage"]
    assert 0 < by["GOOD11"].coverage < 1                                          # lower coverage is shown
    assert universe.execute("SELECT COUNT(*) FROM analysis_scores").fetchone()[0] == 0
    assert universe.execute("SELECT COUNT(*) FROM universe_prices").fetchone()[0] == 2
    assert universe.execute("SELECT COUNT(*) FROM assets").fetchone()[0] == 0
    assert rank_service.latest(universe).id == run.id and len(run.config_hash) == 64


def test_held_asset_price_is_reused_and_holdings_are_marked(universe, monkeypatch, tmp_path):
    small_shortlist(monkeypatch, tmp_path, 1)
    asset_id = db.upsert_asset(universe, "GOOD11", "Good", "fii", "Tijolo")
    db.set_candidate(universe, asset_id, True)
    universe.execute("INSERT INTO prices VALUES (?, '2026-11-30', 95_00, 'yfinance', 'now')", (asset_id,))
    universe.commit()
    provider = FakeProvider({})
    run = rank_service.run_fii(universe, TODAY, provider)
    good = next(a for a in run.assets if a.ticker == "GOOD11")
    assert provider.calls == [] and good.price_cents == 95_00 and good.holding == "candidate"


def test_price_failure_is_reported_and_run_without_prices(universe, monkeypatch, tmp_path):
    small_shortlist(monkeypatch, tmp_path, 2)
    run = rank_service.run_fii(universe, TODAY, FakeProvider({"GOOD11": 90_00}, fail=("PAPR11",)))
    assert run.price_failures == ["PAPR11: sem rede"]
    papr = next(a for a in run.assets if a.ticker == "PAPR11")
    assert papr.shortlisted and papr.price_cents is None
    offline = rank_service.run_fii(universe, TODAY, fetch_prices=False)
    assert not any(a.shortlisted for a in offline.assets)
    assert {a.status for a in offline.assets} == {"pre_only", "no_criteria_set"}


def test_empty_universe_and_bad_config_raise_pt_br(conn, monkeypatch, tmp_path):
    with pytest.raises(rank_service.RankError, match="universo de mercado ainda não foi baixado"):
        rank_service.run_fii(conn, TODAY, fetch_prices=False)
    path = tmp_path / "candidates.toml"
    path.write_text(real_config_text().replace("min_holders = 2000", "min_holders = -1"), encoding="utf-8")
    monkeypatch.setattr(universe_rank, "CONFIG_FILE", path)
    add_fund(conn, "GOOD11", "1" * 14)
    with pytest.raises(rank_service.RankError, match="min_holders"):
        rank_service.run_fii(conn, TODAY, fetch_prices=False)
    assert rank_service.latest(conn) is None


# --- CLI -------------------------------------------------------------------------------
def rank_args(**kw):
    base = dict(last=False, no_prices=False, all=False, detail=False)
    base.update(kw)
    return argparse.Namespace(**base)


def test_cli_rank_shows_shortlist_numbers_and_sources(universe, monkeypatch, tmp_path, capsys):
    small_shortlist(monkeypatch, tmp_path, 2)
    monkeypatch.setattr(rank_service, "date", type("D", (), {"today": staticmethod(lambda: TODAY)}))
    assert cli.cmd_rank(rank_args(detail=True), universe, provider=FakeProvider({"GOOD11": 90_00})) == 0
    out = capsys.readouterr().out
    assert "Ranking do mercado: FIIs" in out and "1 patrimônio abaixo do mínimo" in out
    assert "GOOD11" in out and "PAPR11: " in out                          # PAPR11 had no close
    assert "P/VP" in out and "fonte fake" in out
    assert "LEVR11" not in out and "mais 2 ativo(s)" in out               # outside the shortlist: hidden
    assert cli.cmd_rank(rank_args(last=True, all=True), universe) == 0
    assert "LEVR11" in capsys.readouterr().out


def test_cli_rank_last_without_runs_and_errors(conn, capsys):
    assert cli.cmd_rank(rank_args(last=True), conn) == 0
    assert m.RANK_CLI_NONE.format(asset_class="fii") in capsys.readouterr().out
    assert cli.cmd_rank(rank_args(no_prices=True), conn) == 1
