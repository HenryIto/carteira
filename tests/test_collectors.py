"""Collector tests: saved sample responses only, never the real network."""

import urllib.error
from datetime import date
from pathlib import Path

import pytest

from carteira import cli, collectors, db
from carteira.collectors import prices, rates, treasury
from carteira.collectors.common import CollectorResult, load_sources

FIX = Path(__file__).parent / "fixtures"
TODAY = date(2026, 11, 30)


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "t.db")
    yield connection
    connection.close()


@pytest.fixture
def sources():
    return load_sources()


def count(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


# --- sources / schema --------------------------------------------------------
def test_sources_config_has_urls(sources):
    assert sources["treasury"]["csv_url"].startswith("https://")
    assert "{code}" in sources["rates"]["url_template"]
    assert set(sources["rates"]["series"]) == {"selic", "cdi", "ipca"}


def test_migration_keeps_existing_data(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript("CREATE TABLE assets (id INTEGER PRIMARY KEY, ticker TEXT UNIQUE, "
                      "name TEXT NOT NULL, asset_class TEXT NOT NULL, sector TEXT);"
                      "INSERT INTO assets (ticker, name, asset_class) VALUES ('AAAA3','A','stock');")
    old.commit()
    old.close()
    conn = db.connect(path)
    assert count(conn, "assets") == 1
    assert count(conn, "prices") == count(conn, "rates") == count(conn, "treasury_bonds") == 0
    conn.close()


# --- rates -------------------------------------------------------------------
def test_parse_series():
    assert rates.parse_series((FIX / "sgs_selic.json").read_bytes()) == [
        ("2026-11-25", 13.75), ("2026-11-26", 13.75), ("2026-11-27", 13.5)]


def test_parse_series_error_payload():
    with pytest.raises(rates.CollectorError):
        rates.parse_series((FIX / "sgs_error.json").read_bytes())


def test_not_found_means_no_new_data(conn, sources):
    payload = (FIX / "sgs_not_found.json").read_bytes()
    assert rates.parse_series(payload) == []
    r = rates.collect(conn, sources, lambda u: payload, TODAY)
    assert r.added == 0 and not r.failures


def test_http_404_means_no_new_data(conn, sources):
    def fetch(url):
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)

    r = rates.collect(conn, sources, fetch, TODAY)
    assert r.added == 0 and not r.failures


def test_http_500_is_failure(conn, sources):
    def fetch(url):
        raise urllib.error.HTTPError(url, 500, "Server Error", {}, None)

    r = rates.collect(conn, sources, fetch, TODAY)
    assert len(r.failures) == 3


def test_rates_incremental_and_idempotent(conn, sources):
    urls = []

    def fetch(url):
        urls.append(url)
        return (FIX / "sgs_selic.json").read_bytes()

    r = rates.collect(conn, sources, fetch, TODAY)
    assert r.added == 9 and not r.failures  # 3 rows x 3 series
    assert count(conn, "rates") == 9
    assert "dataInicial=01/01/2016" in urls[0]
    assert "dataFinal=31/12/2024" in urls[0]  # 9-year window; the API rejects >10 years
    assert len(urls) == 3 * 2  # per series: 2016-2024 and 2025-2026

    urls.clear()
    rates.collect(conn, sources, fetch, TODAY)
    assert count(conn, "rates") == 9  # no duplicates
    assert "dataInicial=28/11/2026" in urls[0]  # day after the latest stored (2026-11-27)
    row = conn.execute("SELECT * FROM rates WHERE name='selic' AND date='2026-11-27'").fetchone()
    assert row["value"] == 13.5 and row["source"] == "bcb-sgs" and row["fetched_at"]


def test_windows_split_and_cover_range():
    w = rates._windows(date(2016, 1, 1), date(2026, 11, 30), 9)
    assert w == [(date(2016, 1, 1), date(2024, 12, 31)), (date(2025, 1, 1), date(2026, 11, 30))]
    assert rates._windows(date(2026, 11, 28), date(2026, 11, 30), 9) == [
        (date(2026, 11, 28), date(2026, 11, 30))]
    assert rates._windows(date(2020, 2, 29), date(2030, 1, 1), 9)[0][1] == date(2029, 2, 27)


def test_rates_skips_when_up_to_date(conn, sources):
    rates.collect(conn, sources, lambda u: (FIX / "sgs_selic.json").read_bytes(), TODAY)
    called = []
    rates.collect(conn, sources, lambda u: called.append(u) or b"[]", date(2026, 11, 27))
    assert called == []


def test_rates_one_series_fails_others_continue(conn, sources):
    def fetch(url):
        if "sgs.4389" in url:
            raise urllib.error.URLError("sem conexão")
        return (FIX / "sgs_selic.json").read_bytes()

    r = rates.collect(conn, sources, fetch, TODAY)
    assert len(r.failures) == 1 and r.failures[0].startswith("cdi:") and "rede" in r.failures[0]
    assert r.added == 6


def test_rates_bad_payload_reported(conn, sources):
    r = rates.collect(conn, sources, lambda u: (FIX / "sgs_error.json").read_bytes(), TODAY)
    assert len(r.failures) == 3 and r.added == 0


# --- treasury ----------------------------------------------------------------
def test_parse_treasury_csv():
    rows = treasury.parse_csv((FIX / "tesouro_sample.csv").read_bytes(), "2015-12-31")
    assert len(rows) == 4  # the 2015 row is not after `since`
    assert rows[0] == ("Tesouro Selic", "2027-03-01", "2026-11-30", 0.03, 0.04, 2040561, 2039467)
    assert rows[1][5] == 210433  # thousands dot + decimal comma
    assert rows[3][3:] == (None, None, None, None)  # empty fields stay NULL


def test_parse_treasury_missing_columns():
    with pytest.raises(treasury.CollectorError):
        treasury.parse_csv(b"a;b\n1;2\n", "2000-01-01")


def test_treasury_incremental_and_idempotent(conn, sources):
    payload = (FIX / "tesouro_sample.csv").read_bytes()
    r = treasury.collect(conn, sources, lambda u: payload, TODAY)
    assert r.added == 4 and count(conn, "treasury_bonds") == 4
    r = treasury.collect(conn, sources, lambda u: payload, TODAY)
    assert r.added == 0 and count(conn, "treasury_bonds") == 4
    row = conn.execute("SELECT * FROM treasury_bonds WHERE date='2026-11-30' "
                       "AND bond_name='Tesouro Selic'").fetchone()
    assert row["source"] == "tesouro-transparente" and row["fetched_at"]


def test_treasury_network_error(conn, sources):
    def boom(url):
        raise urllib.error.URLError("timeout")

    r = treasury.collect(conn, sources, boom, TODAY)
    assert r.added == 0 and len(r.failures) == 1 and "rede" in r.failures[0]


# --- prices ------------------------------------------------------------------
class FakeProvider:
    source = "fake"

    def __init__(self, data, fail=()):
        self.data, self.fail, self.calls = data, set(fail), []

    def fetch(self, ticker, start, end):
        self.calls.append((ticker, start))
        if ticker in self.fail:
            raise prices.ProviderError("falha de rede (simulada)")
        return [b for b in self.data.get(ticker, []) if b.date >= start.isoformat()]


def seed_assets(conn):
    db.upsert_asset(conn, "AAAA3", "Alfa", "stock", None)
    db.upsert_asset(conn, "FIIX11", "Fii X", "fii", None)
    db.upsert_asset(conn, None, "CDB Teste", "fixed_income", None)
    conn.commit()


BARS = {
    "AAAA3": [prices.PriceBar("2026-11-26", 3250), prices.PriceBar("2026-11-27", 3300)],
    "FIIX11": [prices.PriceBar("2026-11-27", 9520)],
}


def test_prices_only_tracked_tickers_and_idempotent(conn, sources):
    seed_assets(conn)
    prov = FakeProvider(BARS)
    r = prices.collect(conn, sources, prov, TODAY)
    assert r.added == 3 and not r.failures
    assert [c[0] for c in prov.calls] == ["AAAA3", "FIIX11"]  # fixed income skipped
    prices.collect(conn, sources, prov, TODAY)
    assert count(conn, "prices") == 3
    row = conn.execute("SELECT * FROM prices WHERE close_cents = 3300").fetchone()
    assert row["source"] == "fake" and row["fetched_at"]


def test_prices_incremental_start(conn, sources):
    seed_assets(conn)
    prov = FakeProvider(BARS)
    prices.collect(conn, sources, prov, TODAY)
    prov.calls.clear()
    prices.collect(conn, sources, prov, TODAY)
    assert prov.calls == [("AAAA3", date(2026, 11, 28)), ("FIIX11", date(2026, 11, 28))]
    prov.calls.clear()
    prices.collect(conn, sources, prov, date(2026, 11, 27))  # nothing newer can exist
    assert prov.calls == []


def test_prices_failure_does_not_stop_others(conn, sources):
    seed_assets(conn)
    r = prices.collect(conn, sources, FakeProvider(BARS, fail={"AAAA3"}), TODAY)
    assert r.added == 1 and len(r.failures) == 1 and r.failures[0].startswith("AAAA3:")


def test_prices_unknown_ticker_without_history_is_failure(conn, sources):
    seed_assets(conn)
    r = prices.collect(conn, sources, FakeProvider({"AAAA3": BARS["AAAA3"]}), TODAY)
    assert r.added == 2 and len(r.failures) == 1 and r.failures[0].startswith("FIIX11:")


def test_prices_no_new_data_with_history_is_not_failure(conn, sources):
    seed_assets(conn)
    prices.collect(conn, sources, FakeProvider(BARS), TODAY)
    r = prices.collect(conn, sources, FakeProvider({}), TODAY)
    assert r.added == 0 and not r.failures


def test_yfinance_provider_wraps_errors(monkeypatch):
    import yfinance

    class Boom:
        def __init__(self, *a): pass
        def history(self, **kw): raise RuntimeError("dns")

    monkeypatch.setattr(yfinance, "Ticker", Boom)
    with pytest.raises(prices.ProviderError):
        prices.YFinanceProvider().fetch("AAAA3", date(2026, 1, 1), TODAY)


# --- runner / CLI ------------------------------------------------------------
def test_run_isolates_unexpected_errors(conn, sources, monkeypatch):
    def boom(conn, sources):
        raise RuntimeError("bug")

    monkeypatch.setitem(collectors.COLLECTORS, "prices", boom)
    monkeypatch.setitem(collectors.COLLECTORS, "rates",
                        lambda c, s: CollectorResult("rates", added=2))
    monkeypatch.setitem(collectors.COLLECTORS, "treasury",
                        lambda c, s: CollectorResult("treasury"))
    results = {r.name: r for r in collectors.run(conn, sources=sources)}
    assert results["prices"].failures and results["rates"].added == 2


def test_cli_update_only_and_summary(tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(collectors.COLLECTORS, "rates",
                        lambda c, s: CollectorResult("rates", added=5))
    monkeypatch.setitem(collectors.COLLECTORS, "prices",
                        lambda c, s: pytest.fail("prices must not run"))
    code = cli.main(["--db", str(tmp_path / "c.db"), "update", "--only", "rates"])
    out = capsys.readouterr().out
    assert code == 0 and "5 registro(s) novo(s)" in out and "Tudo atualizado." in out


def test_cli_update_reports_failures_with_exit_code(tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(collectors.COLLECTORS, "rates",
                        lambda c, s: CollectorResult("rates", failures=["cdi: falha de rede (x)"]))
    code = cli.main(["--db", str(tmp_path / "c.db"), "update", "--only", "rates"])
    out = capsys.readouterr().out
    assert code == 1 and "cdi: falha de rede (x)" in out and "1 falha(s)" in out
