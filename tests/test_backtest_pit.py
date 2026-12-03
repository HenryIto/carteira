"""Backtest 10A: point-in-time visibility, live behaviour unchanged, criteria skipping, config."""

import json
import shutil
from datetime import date, timedelta

import pytest

import bt_seed
import bt_snapshot
from carteira import db
from carteira.analysis import runner, stock_inputs
from carteira.analysis.config import Analyst, load_analyst
from carteira.analysis.inputs import build_inputs as fii_build_inputs
from carteira.analysis.registry import ANALYST_ORDER
from carteira.analysis.scoring import Criterion
from carteira.backtest import config as btconfig
from carteira.backtest import scores
from carteira.pit import Lags, PointInTime, last_complete_month

LAGS = Lags(fii_monthly_days=30, itr_days=60, dfp_days=100, indicator_days=30,
            price_days=0, rates_days=1, treasury_days=0)


def pit(day: str) -> PointInTime:
    return PointInTime(date.fromisoformat(day), LAGS)


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    path = tmp_path_factory.mktemp("bt") / "seed.db"
    bt_seed.build(path).close()
    return path


@pytest.fixture
def conn(seeded, tmp_path):
    copy = tmp_path / "c.db"
    shutil.copy(seeded, copy)
    c = db.connect(copy)
    yield c
    c.close()


def asset(conn, ticker):
    return conn.execute("SELECT * FROM assets WHERE ticker = ? OR name = ?", (ticker, ticker)).fetchone()


# --- visibility rules, lag edges -------------------------------------------------------
@pytest.mark.parametrize("kind,reference,day,visible", [
    ("ITR", "2023-03-31", "2023-05-29", False),        # 31/03 + 60 days = 30/05
    ("ITR", "2023-03-31", "2023-05-30", True),
    ("DFP", "2023-12-31", "2024-04-08", False),        # 31/12 + 100 days = 09/04 (2024 is leap)
    ("DFP", "2023-12-31", "2024-04-09", True),
    ("ITR", "2023-12-31", "2024-03-01", True),         # same date as ITR would be visible sooner
    ("indicator", "2023-04", "2023-05-29", False),     # month end 30/04 + 30 = 30/05
    ("indicator", "2023-04", "2023-05-30", True),
    ("fii_monthly", "2023-04-01", "2023-05-29", False),
    ("fii_monthly", "2023-04-01", "2023-05-30", True),
    ("price", "2023-05-30", "2023-05-30", True),       # close of the day itself
    ("price", "2023-05-31", "2023-05-30", False),
    ("rates", "2023-05-30", "2023-05-30", False),      # published next business day
    ("rates", "2023-05-29", "2023-05-30", True),
    ("position", "2023-05-31", "2023-05-30", False),
])
def test_visibility_edges(kind, reference, day, visible):
    assert pit(day).is_visible(kind, reference) is visible


def test_last_complete_month():
    assert last_complete_month(date(2023, 4, 30)) == "2023-04"
    assert last_complete_month(date(2023, 4, 29)) == "2023-03"
    assert last_complete_month(date(2023, 1, 15)) == "2022-12"


# --- the analysts see only public data ------------------------------------------------
@pytest.mark.parametrize("day,latest", [
    ("2026-05-29", "2025-12-31"),      # ITR 1T26 not public yet: DFP 2025 is the latest
    ("2026-05-30", "2026-03-31"),      # ITR 1T26 public from 30/05
    ("2026-04-09", "2025-09-30"),      # DFP 2025 public only from 10/04 (ITR 3T25 is then 191 days old)
    ("2026-04-10", "2025-12-31"),
])
def test_stock_inputs_use_only_published_statements(conn, day, latest):
    settings = load_analyst("stock").settings
    inputs = stock_inputs.build_inputs(conn, asset(conn, "ACAO3"), settings, date.fromisoformat(day),
                                       pit=pit(day))
    if inputs.values["roe"].stale:     # older than max_age_days (150): stale, never a later statement
        assert inputs.stale == [("cvm", latest)]
    else:
        assert inputs.values["roe"].reference == latest


@pytest.mark.parametrize("day,month", [("2026-05-29", "2026-03"), ("2026-05-30", "2026-04")])
def test_fii_indicators_hidden_until_lag(conn, day, month):
    settings = load_analyst("fii").settings
    inputs = fii_build_inputs(conn, asset(conn, "FIIX11"), settings, date.fromisoformat(day), pit=pit(day))
    assert max(m for s in inputs.series.values() for m in s) == month
    assert inputs.values["nav_per_share"].reference == month


def test_price_after_as_of_is_never_used(conn):
    fiix = asset(conn, "FIIX11")
    with conn:     # an absurd close the day after: must not change anything on 31/05
        conn.execute("UPDATE prices SET close_cents = 1 WHERE asset_id = ? AND date = '2026-06-01'", (fiix["id"],))
    settings = load_analyst("fii").settings
    inputs = fii_build_inputs(conn, fiix, settings, date(2026, 5, 31), pit=pit("2026-05-31"))
    close = conn.execute("SELECT close_cents FROM prices WHERE asset_id = ? AND date = '2026-05-31'",
                         (fiix["id"],)).fetchone()[0]
    assert inputs.values["pvp"].value == pytest.approx(close / 100 / 100.0)
    assert "2026-05-31" in inputs.values["pvp"].note


def test_positions_after_as_of_are_ignored(conn):
    rows = {r["ticker"]: r for r in db.latest_positions(conn, "2026-01-01")}
    assert set(rows) == {"ACAO3"} and rows["ACAO3"]["quantity"] == 100
    cdb = asset(conn, "CDB Pre")
    out = runner.score_one(conn, load_analyst("fixed_income"), cdb, date(2026, 6, 30), pit=pit("2026-06-30"))
    assert out.status == "no_criteria_set"          # the position did not exist yet


def _truncate_by_hand(conn, day: date) -> None:
    """Delete every row not public on `day`, with the lag rules written out independently."""
    with conn:
        conn.execute("DELETE FROM prices WHERE date > ?", (day.isoformat(),))
        conn.execute("DELETE FROM rates WHERE date > ?", ((day - timedelta(days=1)).isoformat(),))
        conn.execute("DELETE FROM treasury_bonds WHERE date > ?", (day.isoformat(),))
        conn.execute("DELETE FROM positions WHERE as_of_date > ?", (day.isoformat(),))
        for row in conn.execute("SELECT rowid, reference_date, period_type FROM company_statements").fetchall():
            lag = 100 if row["period_type"] == "DFP" else 60
            if date.fromisoformat(row["reference_date"]) + timedelta(days=lag) > day:
                conn.execute("DELETE FROM company_statements WHERE rowid = ?", (row["rowid"],))
        for row in conn.execute("SELECT rowid, reference_date FROM fii_monthly").fetchall():
            ref = date.fromisoformat(row["reference_date"])
            month_end = date(ref.year + (ref.month == 12), ref.month % 12 + 1, 1) - timedelta(days=1)
            if month_end + timedelta(days=30) > day:
                conn.execute("DELETE FROM fii_monthly WHERE rowid = ?", (row["rowid"],))
        for row in conn.execute("SELECT id, reference_month FROM indicators").fetchall():
            first_next = date(int(row["reference_month"][:4]) + (row["reference_month"][5:] == "12"),
                              int(row["reference_month"][5:]) % 12 + 1, 1)
            if first_next - timedelta(days=1) + timedelta(days=30) > day:
                conn.execute("DELETE FROM indicators WHERE id = ?", (row["id"],))


@pytest.mark.parametrize("day", ["2025-12-31", "2026-04-09", "2026-04-10", "2026-05-29", "2026-05-30",
                                 "2026-11-30"])
def test_pit_on_full_db_equals_live_code_on_truncated_db(seeded, tmp_path, day):
    """No look-ahead: point-in-time mode must see exactly what was public, nothing more."""
    as_of = date.fromisoformat(day)
    full = db.connect(shutil.copy(seeded, tmp_path / "full.db"))
    cut = db.connect(shutil.copy(seeded, tmp_path / "cut.db"))
    _truncate_by_hand(cut, as_of)
    for name in ANALYST_ORDER:
        analyst = load_analyst(name)
        for a in runner.class_assets(full, analyst.name if name != "fixed_income" else "fixed_income"):
            got = runner.score_one(full, analyst, a, as_of, pit=PointInTime(as_of, LAGS))
            want = runner.score_one(cut, analyst, a, as_of)
            assert got == want, (name, a["id"], day)
    full.close()
    cut.close()


# --- live behaviour unchanged ---------------------------------------------------------
def test_live_analyze_and_allocation_unchanged_by_refactor(conn):
    golden = json.loads(bt_snapshot.GOLDEN.read_text(encoding="utf-8"))
    assert bt_snapshot.live_snapshot(conn, bt_seed.TODAY) == golden


# --- testable criteria, skipping and renormalization ----------------------------------
def test_restrict_renormalizes_over_remaining_criteria():
    a = Criterion("a", "a", "higher_is_better", 0, 10, weight=3)
    b = Criterion("b", "b", "higher_is_better", 0, 10, weight=1)
    c = Criterion("c", "c", "higher_is_better", 0, 10, weight=4)       # never has data
    analyst = Analyst("t", {"min_coverage": 0.6}, {}, {}, {"s": [a, b, c]}, "h")
    restricted = scores.restrict(analyst, {("t", "s", "c")})
    assert [x.name for x in restricted.criteria["s"]] == ["a", "b"]
    assert [x.name for x in analyst.criteria["s"]] == ["a", "b", "c"]     # original untouched
    from carteira.analysis.scoring import InputValue, score_asset
    values = {"a": InputValue("a", 10.0), "b": InputValue("b", 0.0)}
    full = score_asset(analyst.criteria["s"], values, 0.6)
    assert full.status == "not_rated" and full.coverage == pytest.approx(0.5)      # 4 of 8
    part = score_asset(restricted.criteria["s"], values, 0.6)
    assert part.status == "rated" and part.coverage == pytest.approx(1.0)
    assert part.total == pytest.approx(7.5)                                         # (10*3 + 0*1) / 4


def test_score_history_skips_untested_criteria(conn):
    analysts = {name: load_analyst(name) for name in ANALYST_ORDER}
    dates = scores.month_ends("2026-01", "2026-06")
    hist = scores.score_history(conn, analysts, dates, LAGS)
    untested = set(hist.untested)
    assert {("fii", "brick", "leverage"), ("fii", "brick", "wale_years"), ("fii", "paper", "leverage"),
            ("stock", "default", "pe"), ("stock", "default", "pb"),
            ("fixed_income", "pre", "benchmark_spread")} <= untested
    assert all(k[1] != "fof" or k in untested for k in hist.tested) and ("fii", "fof", "pvp") in untested
    assert hist.tested[("fii", "brick", "vacancy_financial")] == 6          # FIIX11 on 6 dates
    assert not untested & set(hist.tested)
    fiix = asset(conn, "FIIX11")["id"]
    june = hist.scores[date(2026, 6, 30)][fiix]
    assert june.status == "rated" and june.coverage == pytest.approx(1.0)
    assert "leverage" not in {r.criterion.name for r in june.result.criteria}
    live = runner.score_one(conn, analysts["fii"], asset(conn, "FIIX11"), date(2026, 6, 30),
                            pit=pit("2026-06-30"))
    assert live.coverage == pytest.approx(10 / 11)                         # leverage (w=1) missing
    assert june.total == pytest.approx(live.total)                         # same average, renormalized
    for table in ("analysis_runs", "analysis_scores", "analysis_criteria", "analysis_alerts"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0   # nothing written


def test_month_ends():
    assert scores.month_ends("2023-11", "2024-02") == [date(2023, 11, 30), date(2023, 12, 31),
                                                      date(2024, 1, 31), date(2024, 2, 29)]


# --- config -------------------------------------------------------------------------
def test_repo_backtest_config_loads():
    cfg = btconfig.load_config()
    assert cfg.lags.itr_days >= 45 and cfg.lags.dfp_days >= 90 and cfg.lags.fii_monthly_days >= 15
    assert cfg.horizons_months == (6, 12)


@pytest.mark.parametrize("old,new,fragment", [
    ("itr_days = 60", "", "lags.itr_days"),
    ('test_start = "2024-01"', 'test_start = "2024-13"', "AAAA-MM"),
    ("min_assets = 8", "min_assets = 0", "sample.min_assets"),
    ("horizons_months = [6, 12]", "horizons_months = []", "horizons_months"),
    ("[sample]", "[sample]\nfoo = 1", "foo"),
])
def test_backtest_config_validation(old, new, fragment):
    text = btconfig.CONFIG_FILE.read_text(encoding="utf-8")
    assert old in text
    with pytest.raises(btconfig.BacktestConfigError) as exc:
        btconfig.parse_config(text.replace(old, new))
    assert fragment in str(exc.value)
