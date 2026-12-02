"""Service layer (shared by the CLI and the web UI): plain data in, plain data out."""

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from carteira import allocation, db, report
from carteira.services import alerts, candidates, contribution, data_status, importing, portfolio, targets
from test_allocation import CFG_TEXT, add_asset, seed

EXAMPLE = Path(__file__).resolve().parents[1] / "data" / "example_portfolio.csv"
TODAY = date.today()


@pytest.fixture
def conn(tmp_path, monkeypatch):
    cfg = tmp_path / "allocation.toml"
    cfg.write_text(CFG_TEXT, encoding="utf-8")
    monkeypatch.setattr(allocation, "CONFIG_FILE", cfg)
    monkeypatch.setattr(report, "REPORTS_DIR", tmp_path / "reports")
    connection = db.connect(tmp_path / "s.db")
    yield connection
    connection.close()


@pytest.fixture
def example(conn):
    assert importing.import_portfolio(conn, EXAMPLE).ok
    return conn


# --- portfolio ----------------------------------------------------------------
def test_holdings_empty(conn):
    h = portfolio.holdings(conn)
    assert h.total_cents == 0 and h.positions == [] and h.target_sum_bp == 0
    assert [c.asset_class for c in h.classes] == list(db.ASSET_CLASSES)


def test_holdings_example_cost_basis(example):
    db.set_target(example, "stock", 4000)
    h = portfolio.holdings(example)
    assert h.total_cents == 19_643_50
    stock = h.classes[0]
    assert stock.value_cents == 4_187_50 and stock.current_pct == Decimal("21.32") and stock.target_bp == 4000
    assert [p.ticker for p in stock.positions] == ["AAAA3", "BBBB4"]
    fixed = h.classes[3]
    assert fixed.target_bp is None and {p.value_cents for p in fixed.positions} == {5_000_00, 3_000_00}


def test_filter_positions(example):
    rows = portfolio.holdings(example).positions
    assert [p.label for p in portfolio.filter_positions(rows, ["fii"])] == ["FIIX11", "FIIY11"]
    assert [p.label for p in portfolio.filter_positions(rows, search="aaa")] == ["AAAA3"]
    assert {p.asset_class for p in portfolio.filter_positions(rows, search="exemplo")} == set(db.ASSET_CLASSES)
    assert portfolio.filter_positions(rows, ["stock"], "FIIX") == []


def test_overview_empty(conn):
    ov = portfolio.overview(conn)
    assert ov.empty and ov.total_cents == 0 and not ov.targets_ok


def test_overview_uses_last_close_and_flags_approx(conn):
    seed(conn)                     # AAAA3 100 x R$30 close, FIIX11 40 x R$90, CDB R$1.000 invested
    ov = portfolio.overview(conn, TODAY)
    assert ov.total_cents == 7_600_00 and ov.approx_cents == 1_000_00 and ov.position_count == 3
    assert ov.targets_ok
    by = {c.asset_class: c for c in ov.classes}
    assert by["stock"].current_pct == Decimal("39.47") and by["stock"].gap_pct == Decimal("0.53")
    assert by["fii"].gap_pct == Decimal("-7.37")
    assert by["fixed_income"].approx_cents == 1_000_00


# --- targets --------------------------------------------------------------------
def test_set_target_outcomes(conn):
    assert targets.set_target(conn, "STOCK", "40").ok
    assert targets.get_targets(conn) == {"stock": 4000}
    bad = targets.set_target(conn, "fii", "abc")
    assert not bad.ok and "abc" in bad.message
    over = targets.set_target(conn, "fii", "70")
    assert not over.ok and "110,00%" in over.message
    assert not targets.set_target(conn, "xx", "1").ok


def test_save_targets_validates_each_class_and_sum(conn):
    out = targets.save_targets(conn, {"stock": "40", "fii": "x", "fund": "101"})
    assert not out.ok and set(out.errors) == {"fii", "fund"}
    out = targets.save_targets(conn, {"stock": "40", "fii": "30,5"})
    assert not out.ok and "70,50%" in out.total_error
    assert targets.get_targets(conn) == {}
    out = targets.save_targets(conn, {"stock": "40", "fii": "30,5", "fund": "", "fixed_income": "29.5"})
    assert out.ok
    assert targets.get_targets(conn) == {"stock": 4000, "fii": 3050, "fund": 0, "fixed_income": 2950}


# --- import -----------------------------------------------------------------------
def test_import_outcomes(conn, tmp_path):
    assert importing.import_portfolio(conn, tmp_path / "nope.csv").fatal
    bad = tmp_path / "bad.csv"
    bad.write_text("ticker,name\nX,Y\n", encoding="utf-8")
    out = importing.import_portfolio(conn, bad)
    assert not out.ok and "asset_class" in out.fatal
    header = EXAMPLE.read_text(encoding="utf-8").splitlines()[0]
    data = (header + "\nZZZZ3,Z,stock,,abc,1,2026-11-30,,,,,\nYYYY3,Y,stock,,1,1,2026-11-30,,,,,\n").encode()
    out = importing.import_bytes(conn, data, "minha.csv")
    assert out.imported == 1 and out.errors == [(2, out.errors[0][1])] and "quantity" in out.errors[0][1]
    assert importing.import_bytes(conn, EXAMPLE.read_bytes()).ok


# --- candidates -------------------------------------------------------------------
def test_candidates_add_remove_create(example):
    assert candidates.list_candidates(example) == []
    assert candidates.add_candidate(example, "AAAA3").ok
    out = candidates.remove_candidate(example, "AAAA3")
    assert out.ok and "posição" in out.message
    assert not candidates.remove_candidate(example, "QQQ3").ok
    assert not candidates.add_candidate(example, "QQQ3").ok
    assert not candidates.add_candidate(example, "QQQ3", "bad").ok
    assert candidates.add_candidate(example, "qqq3", "stock", "Q", "S").ok
    assert candidates.add_candidate(example, "CDB Y", "fixed_income").ok
    got = [(c.label, c.asset_class, c.has_position) for c in candidates.list_candidates(example)]
    assert got == [("CDB Y", "fixed_income", False), ("QQQ3", "stock", False)]


# --- data status --------------------------------------------------------------------
def test_status_empty_and_stale(conn):
    assert data_status.status(conn).rows == ()
    add_asset(conn, "AAAA3", "stock", 10, 1000)                       # price today, no CVM report
    aid = db.upsert_asset(conn, "OLD11", "Old", "fii", None)
    old = (TODAY - timedelta(days=30)).isoformat()
    conn.execute("INSERT INTO prices VALUES (?, ?, 100, 'test', 'now')", (aid, old))
    add_asset(conn, None, "fixed_income", 1, 100, name="CDB", invested=100)
    st = data_status.status(conn, TODAY, 7, 120)
    by = {r.label: r for r in st.rows}
    assert not by["AAAA3"].price_stale and by["AAAA3"].cvm_stale
    assert by["OLD11"].price_stale and by["OLD11"].last_price == old
    assert not by["CDB"].stale and not by["CDB"].price_applicable
    assert st.stale_count == 2 and set(st.stale_labels) == {"AAAA3", "OLD11"}


# --- contribution -------------------------------------------------------------------
def test_compute_rejects_bad_value(conn):
    with pytest.raises(contribution.AllocationError):
        contribution.compute(conn, "mil")


def test_compute_empty_db(conn):
    assert contribution.compute(conn, "100").empty
    assert contribution.latest_recommendation(conn) is None


def test_compute_save_report_and_latest(conn, tmp_path):
    seed(conn)
    c = contribution.compute(conn, "1.000,00", TODAY)
    assert c.plan.contribution_cents == 1_000_00 and not c.empty and c.has_approx
    assert c.bought_cents + c.reserve_cents + c.leftover_cents == 1_000_00
    assert [ln.label for ln in c.lines("buy")] == ["AAAA3"]
    rec_id = contribution.save(conn, c)
    md, page = contribution.write_report(conn, rec_id, tmp_path / "out")
    assert md.exists() and page.read_text(encoding="utf-8").lower().startswith("<!doctype html>")
    latest = contribution.latest_recommendation(conn)
    assert latest.id == rec_id and latest.contribution_cents == 1_000_00
    assert [ln.label for ln in latest.buys] == ["AAAA3", "CDB Banco X"]
    with pytest.raises(contribution.ReportError):
        contribution.write_report(conn, 99)


# --- alerts ------------------------------------------------------------------------
def test_top_alerts_blocking_first_and_limited(conn):
    assert alerts.top_alerts(conn) == []
    add_asset(conn, "AAAA3", "stock", 10, 1000, score=5, alerts=("pvp_high",))
    add_asset(conn, "BBBB3", "stock", 10, 1000, score=5, alerts=("delinquency_high", "stale_data"))
    add_asset(conn, "ZZZZ3", "stock", score=5, alerts=("pvp_high",))   # no position, not candidate
    got = alerts.top_alerts(conn)
    assert [(a.label, a.code, a.blocking) for a in got] == [
        ("BBBB3", "delinquency_high", True), ("AAAA3", "pvp_high", False), ("BBBB3", "stale_data", False)]
    assert len(alerts.top_alerts(conn, limit=1)) == 1
