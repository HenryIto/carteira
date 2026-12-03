"""Scoring framework, derived metrics, alerts, config and the analyze/explain flow."""

from datetime import date

import pytest

from carteira import cli, db
from carteira.analysis import alerts, derived, runner
from carteira.analysis.config import ConfigError, load_analyst, normalize_sector, parse_analyst
from carteira.analysis.inputs import AssetInputs, build_inputs
from carteira.analysis.scoring import Criterion, InputValue, score_asset, score_criterion

LOWER = Criterion("vac", "vacancy_financial", "lower_is_better", worst=15, best=3, weight=1)
HIGHER = Criterion("dy", "dy_vs_cdi", "higher_is_better", worst=0.6, best=1.0, weight=1)
TODAY = date(2025, 7, 1)


# --- criterion scoring -------------------------------------------------------
@pytest.mark.parametrize("value,expected", [(3, 10), (15, 0), (9, 5), (0, 10), (40, 0), (2.9, 10)])
def test_lower_is_better(value, expected):
    assert score_criterion(value, LOWER) == pytest.approx(expected)


@pytest.mark.parametrize("value,expected", [(1.0, 10), (0.6, 0), (0.8, 5), (2.0, 10), (0.1, 0)])
def test_higher_is_better(value, expected):
    assert score_criterion(value, HIGHER) == pytest.approx(expected)


def test_equal_thresholds_rejected():
    with pytest.raises(ValueError):
        score_criterion(1, Criterion("x", "x", "higher_is_better", 1, 1, 1))


# --- total, coverage, not rated ---------------------------------------------
def iv(name, value, stale=False):
    return InputValue(name, value, stale=stale)


def test_weighted_average_over_available_criteria():
    a = Criterion("a", "a", "higher_is_better", 0, 10, weight=3)
    b = Criterion("b", "b", "higher_is_better", 0, 10, weight=1)
    c = Criterion("c", "c", "higher_is_better", 0, 10, weight=4)
    res = score_asset([a, b, c], {"a": iv("a", 10), "b": iv("b", 0)}, min_coverage=0.5)
    assert res.status == "rated"
    assert res.total == pytest.approx(7.5)           # (10*3 + 0*1) / 4
    assert res.coverage == pytest.approx(0.5)        # 4 of 8


def test_not_rated_below_min_coverage():
    a = Criterion("a", "a", "higher_is_better", 0, 10, weight=1)
    b = Criterion("b", "b", "higher_is_better", 0, 10, weight=3)
    res = score_asset([a, b], {"a": iv("a", 10)}, min_coverage=0.5)
    assert res.status == "not_rated" and res.total is None
    assert res.coverage == pytest.approx(0.25)


def test_no_data_is_not_rated():
    res = score_asset([HIGHER], {}, min_coverage=0.0)
    assert res.status == "not_rated" and res.coverage == 0


def test_non_blocking_missing_leaves_denominator():
    a = Criterion("a", "a", "higher_is_better", 0, 10, weight=1)
    nb = Criterion("nb", "nb", "higher_is_better", 0, 10, weight=1, non_blocking=True)
    res = score_asset([a, nb], {"a": iv("a", 10)}, min_coverage=1.0)
    assert res.coverage == 1.0 and res.status == "rated"
    res = score_asset([a, nb], {"nb": iv("nb", 10)}, min_coverage=1.0)
    assert res.coverage == 0.5                       # blocking "a" missing; non-blocking present still counts


def test_stale_input_counts_as_missing():
    res = score_asset([HIGHER], {"dy_vs_cdi": iv("dy_vs_cdi", 1.0, stale=True)}, min_coverage=0.1)
    assert res.status == "not_rated"
    assert res.criteria[0].stale and res.criteria[0].score is None


# --- derived metrics ---------------------------------------------------------
def test_pvp():
    assert derived.pvp(10_000, 100.0) == pytest.approx(1.0)
    assert derived.pvp(9_000, 100.0) == pytest.approx(0.9)
    assert derived.pvp(9_000, 0) is None


def months(start_year, start_month, values):
    out = {}
    idx = start_year * 12 + start_month - 1
    for i, v in enumerate(values):
        out[f"{(idx + i) // 12:04d}-{(idx + i) % 12 + 1:02d}"] = v
    return out


def test_dy_12m_needs_all_months():
    divs = months(2024, 6, [1.0] * 12)                # 2024-06 .. 2025-05
    assert derived.dy_12m(divs, 10_000) == pytest.approx(0.12)
    del divs["2024-09"]
    assert derived.dy_12m(divs, 10_000) is None


def test_cdi_12m_compounds_daily():
    obs = [(f"2025-{m:02d}-{d:02d}", 10.0) for m in range(1, 7) for d in range(1, 29)]
    assert derived.cdi_12m(obs, min_observations=10) == pytest.approx(1.1 ** (len(obs) / 252) - 1)
    assert derived.cdi_12m(obs, min_observations=1000) is None
    assert derived.cdi_12m([], 1) is None


def test_dy_vs_cdi():
    assert derived.dy_vs_cdi(0.12, 0.10) == pytest.approx(1.2)
    assert derived.dy_vs_cdi(None, 0.10) is None and derived.dy_vs_cdi(0.1, 0) is None


def test_dividend_slope():
    assert derived.dividend_slope(months(2025, 1, [1.0] * 6)) == pytest.approx(0)
    assert derived.dividend_slope(months(2025, 1, [1, 2, 3, 4, 5, 6])) > 0
    falling = derived.dividend_slope(months(2025, 1, [1.0, 0.9, 0.8, 0.7, 0.6, 0.5]))
    assert falling == pytest.approx(-0.1 / 0.75 * 100)
    assert derived.dividend_slope(months(2025, 1, [1.0, 1.0, 1.0])) is None   # too few points


def test_trailing_run_requires_consecutive_months():
    assert derived.trailing_run(months(2025, 1, [4, 3, 2, 1]), rising=False) == 3
    assert derived.trailing_run(months(2025, 1, [1, 2, 3, 4]), rising=False) == 0
    gap = months(2025, 1, [4, 3, 2, 1])
    del gap["2025-02"]
    assert derived.trailing_run(gap, rising=False) == 1


# --- alerts ------------------------------------------------------------------
CFG = {"dividend_fall_months": 3, "vacancy_rise_months": 3, "delinquency_max": 3.0, "pvp_max": 1.25}


def codes(inputs):
    return [a.code for a in alerts.evaluate(inputs, CFG)]


def test_dividend_falling_alert():
    inputs = AssetInputs(series={"dividend_per_share": months(2025, 1, [1.0, 0.9, 0.8, 0.7])})
    assert "dividend_falling" in codes(inputs)
    inputs = AssetInputs(series={"dividend_per_share": months(2025, 1, [1.0, 0.9, 0.8, 0.9])})
    assert "dividend_falling" not in codes(inputs)


def test_vacancy_rising_alert():
    assert "vacancy_rising" in codes(AssetInputs(series={"vacancy_financial": months(2025, 1, [1, 2, 3, 4])}))
    assert "vacancy_rising" not in codes(AssetInputs(series={"vacancy_financial": months(2025, 1, [1, 2, 3, 3])}))


def test_delinquency_and_pvp_alerts():
    inputs = AssetInputs(values={"delinquency": iv("delinquency", 3.5), "pvp": iv("pvp", 1.3)})
    assert codes(inputs) == ["delinquency_high", "pvp_high"]
    inputs = AssetInputs(values={"delinquency": iv("delinquency", 3.0), "pvp": iv("pvp", 1.25)})
    assert codes(inputs) == []


def test_stale_alert():
    assert codes(AssetInputs(stale=[("vacancy_financial", "2024-01")])) == ["stale_data"]


# --- config ------------------------------------------------------------------
def test_real_config_loads_and_hash_is_stable():
    a = load_analyst("fii")
    assert set(a.criteria) == {"brick", "paper", "fof"}
    assert "vacancy_financial" not in {c.input for c in a.criteria["paper"]}
    assert a.criteria_set_for("Logística") == "brick" and a.criteria_set_for("Papel") == "paper"
    assert a.criteria_set_for("Bancos") is None
    assert load_analyst("fii").config_hash == a.config_hash
    assert normalize_sector("  Fundo  de FUNDOS ") == "fundo de fundos"


def test_config_rejects_bad_thresholds():
    base = ('[settings]\nmin_coverage=0.5\nmax_age_days=1\nprice_max_age_days=1\ndy_window_months=1\n'
            'trend_months=1\ntrend_min_points=1\ncdi_min_observations=1\n'
            '[alerts]\ndividend_fall_months=3\nvacancy_rise_months=3\ndelinquency_max=1\npvp_max=1\n'
            '[criteria.brick.x]\ninput="pvp"\n')
    bad = base + 'direction="lower_is_better"\nworst=0.9\nbest=1.2\nweight=1\n'
    with pytest.raises(ConfigError):
        parse_analyst("t", bad.encode())


# --- end to end with the DB --------------------------------------------------
@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "a.db")
    db.upsert_asset(c, "FIIX11", "Fundo X", "fii", "Logistica")
    db.upsert_asset(c, "FIIY11", "Fundo Y", "fii", "Bancos")
    c.commit()
    yield c
    c.close()


def add_indicator(conn, name, value, month, status="valid", page=4, ticker="FIIX11"):
    asset = conn.execute("SELECT id FROM assets WHERE ticker = ?", (ticker,)).fetchone()["id"]
    sha = f"{ticker}{month}"
    doc = conn.execute("SELECT id FROM documents WHERE sha256 = ?", (sha,)).fetchone()
    if doc is None:
        conn.execute("INSERT INTO documents (sha256, original_filename, asset_id, reference_month, "
                     "status, stored_path, first_seen_at) VALUES (?, ?, ?, ?, 'extracted', 'p', 't')",
                     (sha, f"{ticker}-{month}.pdf", asset, month))
        doc = conn.execute("SELECT id FROM documents WHERE sha256 = ?", (sha,)).fetchone()
    return conn.execute(
        "INSERT INTO indicators (asset_id, document_id, reference_month, name, value, unit, "
        "source_page, source_snippet, extracted_at, validation_status) "
        "VALUES (?, ?, ?, ?, ?, 'x', ?, 's', 't', ?)",
        (asset, doc["id"], month, name, value, page, status)).lastrowid


def add_market(conn, ticker="FIIX11", close_cents=10_000, price_date="2025-06-27"):
    asset = conn.execute("SELECT id FROM assets WHERE ticker = ?", (ticker,)).fetchone()["id"]
    conn.execute("INSERT INTO prices VALUES (?, ?, ?, 'test', 't')", (asset, price_date, close_cents))
    for i in range(260):
        d = date.fromordinal(date(2025, 6, 27).toordinal() - i).isoformat()
        conn.execute("INSERT OR IGNORE INTO rates VALUES ('cdi', ?, 10.0, 'test', 't')", (d,))


def populate(conn, month_values=None):
    for i, m in enumerate(["2024-07", "2024-08", "2024-09", "2024-10", "2024-11", "2024-12",
                           "2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06"]):
        add_indicator(conn, "dividend_per_share", 0.8, m)
    add_indicator(conn, "nav_per_share", 100.0, "2025-06", page=7)
    add_indicator(conn, "vacancy_financial", 3.0, "2025-06")
    add_indicator(conn, "delinquency", 0.0, "2025-06")
    add_indicator(conn, "leverage", 0.0, "2025-06")
    add_indicator(conn, "wale_years", 6.0, "2025-06")
    add_indicator(conn, "property_count", 15, "2025-06")
    add_market(conn)
    conn.commit()


def test_full_flow_scores_and_stores_history(conn):
    populate(conn)
    analyst = load_analyst("fii")
    run1, _ = runner.analyze(conn, analyst, "FIIX11", today=TODAY)
    run2, _ = runner.analyze(conn, analyst, "FIIX11", today=TODAY)
    assert run2 == run1 + 1
    assert conn.execute("SELECT COUNT(*) FROM analysis_runs").fetchone()[0] == 2
    assert conn.execute("SELECT config_hash FROM analysis_runs WHERE id = ?",
                        (run1,)).fetchone()[0] == analyst.config_hash
    score = runner.latest_score(conn, "FIIX11")
    assert score["run_id"] == run2 and score["status"] == "rated"
    assert score["coverage"] == pytest.approx(1.0)
    crit = {c["name"]: c for c in runner.criteria_of(conn, score["id"])}
    assert crit["pvp"]["input_value"] == pytest.approx(1.0)       # 100,00 / 100,00
    assert crit["pvp"]["document"] == "FIIX11-2025-06.pdf" and crit["pvp"]["source_page"] == 7
    assert "preço" in crit["pvp"]["source_note"]
    assert crit["vacancy_financial"]["score"] == pytest.approx(10)
    assert crit["dividend_trend"]["input_value"] == pytest.approx(0)
    assert crit["dy_vs_cdi"]["input_value"] > 0                    # 9.6% / ~10.5% CDI


def test_dy_dividends_fill_gaps_from_cvm_and_respect_pit(conn):
    from carteira.analysis import inputs as inputs_mod

    asset = conn.execute("SELECT id FROM assets WHERE ticker = 'FIIX11'").fetchone()["id"]
    for month, cents in [("2025-01", 10), ("2025-02", 11), ("2025-03", 12)]:
        conn.execute("INSERT INTO fii_monthly (asset_id, reference_date, dividend_per_share_cents, source, "
                     "fetched_at, source_file, source_rows) VALUES (?, ?, ?, 'test', 't', 'f', 'r')",
                     (asset, f"{month}-01", cents))

    class FakePit:                                  # only months up to 2025-02 are public
        def is_visible(self, kind, reference):
            return kind == "fii_monthly" and reference <= "2025-02"

    merged, added = inputs_mod._dy_dividends(conn, asset, {"2025-02": 0.5})
    assert merged == pytest.approx({"2025-01": 0.10, "2025-02": 0.5, "2025-03": 0.12})
    assert added == ["2025-01", "2025-03"]                 # the PDF value for 2025-02 wins

    merged, added = inputs_mod._dy_dividends(conn, asset, {"2025-02": 0.5}, FakePit())
    assert merged == pytest.approx({"2025-01": 0.10, "2025-02": 0.5})
    assert added == ["2025-01"]


def add_cvm_month(conn, month, worth_cents, liabilities_cents, ticker="FIIX11"):
    asset = conn.execute("SELECT id FROM assets WHERE ticker = ?", (ticker,)).fetchone()["id"]
    conn.execute("INSERT INTO fii_monthly (asset_id, reference_date, net_worth_cents, liabilities_cents, source, "
                 "fetched_at, source_file, source_rows) VALUES (?, ?, ?, ?, 'test', 't', 'inf.zip', 'ap#1')",
                 (asset, f"{month}-01", worth_cents, liabilities_cents))


def test_leverage_from_cvm_when_pdf_has_none(conn):
    asset = conn.execute("SELECT * FROM assets WHERE ticker = 'FIIX11'").fetchone()
    add_indicator(conn, "leverage", None, "2025-06")           # report published no number
    add_cvm_month(conn, "2025-05", 100_000, 5_000)
    add_cvm_month(conn, "2025-06", 100_000, 10_000)
    settings = load_analyst("fii").settings
    lev = build_inputs(conn, asset, settings, TODAY).values["leverage"]
    assert lev.value == pytest.approx(10.0) and lev.reference == "2025-06" and not lev.stale
    assert "passivo" in lev.note and "inf.zip" in lev.note


def test_pdf_leverage_wins_over_cvm(conn):
    asset = conn.execute("SELECT * FROM assets WHERE ticker = 'FIIX11'").fetchone()
    add_indicator(conn, "leverage", 4.0, "2025-06")
    add_cvm_month(conn, "2025-06", 100_000, 10_000)
    lev = build_inputs(conn, asset, load_analyst("fii").settings, TODAY).values["leverage"]
    assert lev.value == pytest.approx(4.0)


def test_stale_cvm_leverage_is_missing(conn):
    asset = conn.execute("SELECT * FROM assets WHERE ticker = 'FIIX11'").fetchone()
    add_cvm_month(conn, "2024-01", 100_000, 10_000)
    out = build_inputs(conn, asset, load_analyst("fii").settings, TODAY)
    assert out.values["leverage"].value is None and out.values["leverage"].stale
    assert ("leverage", "2024-01") in out.stale


def test_non_validated_indicators_never_used(conn):
    populate(conn)
    for status in ("pending", "needs_review", "rejected"):
        conn.execute("UPDATE indicators SET validation_status = ?", (status,))
        asset = conn.execute("SELECT * FROM assets WHERE ticker = 'FIIX11'").fetchone()
        inputs = build_inputs(conn, asset, load_analyst("fii").settings, TODAY)
        assert inputs.values == {} and inputs.series == {}
    conn.execute("UPDATE indicators SET validation_status = 'approved'")
    asset = conn.execute("SELECT * FROM assets WHERE ticker = 'FIIX11'").fetchone()
    assert "vacancy_financial" in build_inputs(conn, asset, load_analyst("fii").settings, TODAY).values


def test_stale_indicator_is_missing_and_flagged(conn):
    populate(conn)
    conn.execute("UPDATE indicators SET reference_month = '2024-01' WHERE name = 'vacancy_financial'")
    runner.analyze(conn, load_analyst("fii"), "FIIX11", today=TODAY)
    score = runner.latest_score(conn, "FIIX11")
    crit = {c["name"]: c for c in runner.criteria_of(conn, score["id"])}
    assert crit["vacancy_financial"]["score"] is None and crit["vacancy_financial"]["stale"] == 1
    assert score["coverage"] < 1.0
    assert any(a["code"] == "stale_data" for a in runner.alerts_of(conn, score["id"]))


def test_sector_without_criteria_set(conn):
    runner.analyze(conn, load_analyst("fii"), "FIIY11", today=TODAY)
    assert runner.latest_score(conn, "FIIY11")["status"] == "no_criteria_set"


def test_alerts_do_not_change_score(conn):
    populate(conn)
    analyst = load_analyst("fii")
    runner.analyze(conn, analyst, "FIIX11", today=TODAY)
    before = runner.latest_score(conn, "FIIX11")["total_score"]
    for m, v in (("2025-03", 0.8), ("2025-04", 0.7), ("2025-05", 0.6), ("2025-06", 0.5)):
        conn.execute("UPDATE indicators SET value = ? WHERE name = 'dividend_per_share' AND "
                     "reference_month = ?", (v, m))
    runner.analyze(conn, analyst, "FIIX11", today=TODAY)
    score = runner.latest_score(conn, "FIIX11")
    assert any(a["code"] == "dividend_falling" for a in runner.alerts_of(conn, score["id"]))
    assert score["total_score"] != before            # trend moved the score through its own criterion


def test_cli_analyze_and_explain(conn, tmp_path, capsys, monkeypatch):
    class FakeDate(date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(runner, "date", FakeDate)
    populate(conn)
    path = conn.execute("PRAGMA database_list").fetchone()["file"]
    assert cli.main(["--db", path, "analyze", "FIIX11"]) == 0
    out = capsys.readouterr().out
    assert "FIIX11" in out and "Cobertura" in out and "provisórios" in out
    assert cli.main(["--db", path, "explain", "FIIX11"]) == 0
    out = capsys.readouterr().out
    assert "P/VP" in out and "FIIX11-2025-06.pdf, p. 7" in out
    assert cli.main(["--db", path, "explain", "NOPE11"]) == 0
    assert "Nenhuma análise" in capsys.readouterr().out
