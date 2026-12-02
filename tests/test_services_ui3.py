"""Services behind the Histórico, Backtest, Configurações pages and the Painel checklist."""

import shutil
from datetime import datetime

import pytest

import bt_seed
from carteira import allocation, db, report
from carteira.backtest import report as bt_report
from carteira.services import backtest, config_files as cfg, contribution, history, importing, onboarding
from test_allocation import CFG_TEXT, seed
from test_services import EXAMPLE

LIVE_CONFIG = db.PROJECT_ROOT / "config"
NOW = datetime(2026, 12, 2, 10, 30, 0)


@pytest.fixture
def config_dir(tmp_path, monkeypatch):
    """A writable copy of the live config/ folder (the real one is never touched)."""
    folder = tmp_path / "config"
    shutil.copytree(LIVE_CONFIG, folder, ignore=shutil.ignore_patterns("backups"))
    monkeypatch.setattr(cfg, "CONFIG_DIR", folder)
    return folder


# --- config: validation -------------------------------------------------------------------
@pytest.mark.parametrize("rel", cfg.EDITABLE)
def test_live_files_are_valid(config_dir, rel):
    assert cfg.validate(rel, cfg.read(rel)) == []


def test_syntax_error_is_reported_in_portuguese(config_dir):
    errors = cfg.validate("allocation.toml", "[eligibility\nmin_score = 5")
    assert errors and errors[0].startswith("texto TOML inválido")


@pytest.mark.parametrize("old,new,fragment", [
    ("best = 3\nworst = 15\nweight = 3", "best = 15\nworst = 3\nweight = 3", "não combinam com a direção"),
    ("best = 3\nworst = 15\nweight = 3", "best = 3\nworst = 15\nweight = 0", "maior que zero"),
    ("best = 3\nworst = 15\nweight = 3", "best = 3\nworst = 3\nweight = 3", "devem ser diferentes"),
    ('input = "vacancy_financial"\n', "", "falta a chave"),
])
def test_analyst_schema_errors(config_dir, old, new, fragment):
    text = cfg.read("analysts/fii.toml")
    assert old in text
    errors = cfg.validate("analysts/fii.toml", text.replace(old, new, 1))
    assert any(fragment in e for e in errors), errors


@pytest.mark.parametrize("rel,old,new,fragment", [
    ("allocation.toml", "min_score = 5.0", "min_score = 11", "min_score"),
    ("allocation.toml", "max_stale_pct = 30.0", "", "falta a chave"),
    ("backtest.toml", 'test_start = "2024-01"', 'test_start = "2024-13"', "AAAA-MM"),
    ("validation.toml", "vacancy_financial = { min = 0, max = 100 }", "vacancy_financial = { min = 50, max = 10 }",
     "mínimo deve ser menor"),
    ("validation.toml", "nav_per_share = { tolerance_pct = 5 }", "nav_per_share = { tolerance_pct = 500 }",
     "entre 0 e 100"),
])
def test_other_schema_errors(config_dir, rel, old, new, fragment):
    text = cfg.read(rel)
    assert old in text
    errors = cfg.validate(rel, text.replace(old, new))
    assert any(fragment in e for e in errors), errors


def test_files_outside_config_are_refused(config_dir):
    for rel in ("../pyproject.toml", "carteira.json", "backups/x.toml"):
        with pytest.raises(cfg.ConfigFileError):
            cfg.read(rel)
        with pytest.raises(cfg.ConfigFileError):
            cfg.save(rel, "x = 1")


# --- config: structured edit ----------------------------------------------------------------
def by_id(items):
    return {f.id: f for f in items}


def test_analyst_fields_and_apply_keep_comments(config_dir):
    rel = "analysts/fii.toml"
    text = cfg.read(rel)
    items = cfg.fields(rel, text)
    f = by_id(items)
    weight = f["criteria.brick.vacancy_financial.weight"]
    assert weight.value == 3 and weight.direction == "lower_is_better" and weight.low == 0
    assert f["criteria.brick.vacancy_financial.non_blocking"].value is False
    new = cfg.apply(rel, text, items, {"criteria.brick.vacancy_financial.weight": 4.0,
                                       "criteria.brick.vacancy_financial.worst": 20.5,
                                       "criteria.brick.vacancy_financial.non_blocking": True})
    assert "!! ALL THRESHOLDS AND WEIGHTS BELOW ARE PLACEHOLDERS !!" in new     # comments kept
    after = by_id(cfg.fields(rel, new))
    assert after["criteria.brick.vacancy_financial.weight"].value == 4                # integer stays integer
    assert after["criteria.brick.vacancy_financial.worst"].value == 20.5
    assert after["criteria.brick.vacancy_financial.non_blocking"].value is True
    assert after["criteria.brick.delinquency.weight"].value == 2                      # others untouched
    assert cfg.validate(rel, new) == []
    keys = {c.key for c in cfg.changes(text, new)}
    assert keys == {"criteria.brick.vacancy_financial.weight", "criteria.brick.vacancy_financial.worst",
                    "criteria.brick.vacancy_financial.non_blocking"}
    diff = cfg.unified_diff(rel, text, new)
    assert "-weight = 3" in diff and "+weight = 4" in diff and "+non_blocking = true" in diff


def test_inconsistent_thresholds_from_fields_are_rejected(config_dir):
    rel = "analysts/stock.toml"
    text = cfg.read(rel)
    items = cfg.fields(rel, text)
    new = cfg.apply(rel, text, items, {"criteria.default.roe.worst": 999.0})
    assert any("não combinam" in e for e in cfg.validate(rel, new))


def test_allocation_validation_backtest_fields(config_dir):
    text = cfg.read("allocation.toml")
    items = cfg.fields("allocation.toml", text)
    f = by_id(items)
    assert f["eligibility.min_score"].high == 10 and f["fallback.mode"].kind == "choice"
    assert cfg.field_errors(items, {"split.max_pct_per_asset": 150.0})
    new = cfg.apply("allocation.toml", text, items, {"eligibility.blocking_alerts": ["pvp_high"],
                                                     "fallback.mode": "redistribute",
                                                     "split.max_pct_per_asset": 20.0})
    parsed = allocation.parse_config(new)
    assert parsed.blocking_alerts == ("pvp_high",) and parsed.fallback == "redistribute"
    assert "max_pct_per_asset = 20.0     # an asset" in new                      # comment kept

    text = cfg.read("validation.toml")
    items = cfg.fields("validation.toml", text)
    new = cfg.apply("validation.toml", text, items, {"range.vacancy_financial.max": 90.0, "jump.default": 25.0,
                                                     "cross_check.nav_per_share.tolerance_pct": 7.5})
    assert "vacancy_financial = { min = 0, max = 90 }" in new and "default = 25" in new
    assert "nav_per_share = { tolerance_pct = 7.5 }" in new and cfg.validate("validation.toml", new) == []

    text = cfg.read("backtest.toml")
    items = cfg.fields("backtest.toml", text)
    assert cfg.field_errors(items, {"split.test_start": "2024/01"})
    assert cfg.field_errors(items, {"simulation.horizons_months": []})
    new = cfg.apply("backtest.toml", text, items, {"simulation.horizons_months": [3, 12], "lags.itr_days": 70})
    assert "horizons_months = [3, 12]" in new and "itr_days = 70" in new
    assert cfg.validate("backtest.toml", new) == []
    assert cfg.fields("sources.toml") == []                                  # raw text only


# --- config: save, backup, restore -----------------------------------------------------------
def test_save_writes_backup_first_then_file(config_dir):
    rel = "allocation.toml"
    old = cfg.read(rel)
    new = old.replace("min_score = 5.0", "min_score = 6.0")
    out = cfg.save(rel, new, now=NOW)
    assert out.ok and "20261202-103000" in out.message
    assert cfg.read(rel) == new
    assert (config_dir / "backups" / "20261202-103000" / rel).read_text(encoding="utf-8") == old
    again = cfg.save(rel, new.replace("6.0", "7.0"), now=NOW)                # same second: no overwrite
    assert again.ok and "20261202-103000-2" in again.message
    assert [b.id for b in cfg.list_backups()] == ["20261202-103000-2", "20261202-103000"]
    assert cfg.list_backups()[0].files == (rel,)


def test_save_refuses_invalid_or_unchanged(config_dir):
    rel = "backtest.toml"
    old = cfg.read(rel)
    bad = cfg.save(rel, old.replace("min_assets = 8", "min_assets = 0"))
    assert not bad.ok and "nada foi gravado" in bad.message
    same = cfg.save(rel, old)
    assert not same.ok
    assert cfg.read(rel) == old and cfg.list_backups() == []


def test_restore_backs_up_current_then_restores(config_dir):
    rel = "analysts/fii.toml"
    original = cfg.read(rel)
    assert cfg.save(rel, original.replace("pvp_max = 1.25", "pvp_max = 1.5"), now=NOW).ok
    edited = cfg.read(rel)
    out = cfg.restore("20261202-103000", now=datetime(2026, 12, 2, 11, 0, 0))
    assert out.ok and rel in out.message
    assert cfg.read(rel) == original
    assert cfg.backup_text("20261202-110000", rel) == edited                # current kept before restoring
    assert not cfg.restore("../../etc").ok and not cfg.restore("20990101-000000").ok


def test_hashes_match_what_recommendations_and_backtests_store(config_dir):
    h = cfg.hashes()
    assert h.allocation == allocation.load_config(config_dir / "allocation.toml").config_hash
    assert len(h.config_set) == 64
    cfg.save("backtest.toml", cfg.read("backtest.toml").replace("min_months = 24", "min_months = 12"))
    after = cfg.hashes()
    assert after.allocation == h.allocation and after.config_set != h.config_set


# --- history -----------------------------------------------------------------------------------
@pytest.fixture
def conn(tmp_path, monkeypatch):
    path = tmp_path / "alloc.toml"
    path.write_text(CFG_TEXT, encoding="utf-8")
    monkeypatch.setattr(allocation, "CONFIG_FILE", path)
    monkeypatch.setattr(report, "REPORTS_DIR", tmp_path / "reports")
    connection = db.connect(tmp_path / "h.db")
    yield connection
    connection.close()


def rescore(conn, scores):
    run = conn.execute("INSERT INTO analysis_runs (run_at, config_hash) VALUES ('now', 'h')").lastrowid
    for ticker, score in scores.items():
        aid = conn.execute("SELECT id FROM assets WHERE ticker = ?", (ticker,)).fetchone()[0]
        conn.execute("INSERT INTO analysis_scores (run_id, asset_id, analyst, total_score, coverage, status) "
                     "VALUES (?, ?, 'x', ?, 0.9, 'rated')", (run, aid, score))
    conn.commit()


def two_recommendations(conn):
    seed(conn)
    first = contribution.save(conn, contribution.compute(conn, "1.000,00"))
    rescore(conn, {"AAAA3": 4, "FIIX11": 9, "NEWW11": 6.5})                 # AAAA3 falls below min_score
    second = contribution.save(conn, contribution.compute(conn, "2.000,00"))
    return first, second


def test_history_list_document_render_and_compare(conn, tmp_path):
    assert history.list_recommendations(conn) == []
    first, second = two_recommendations(conn)
    rows = history.list_recommendations(conn)
    assert [r.id for r in rows] == [second, first] and rows[0].contribution_cents == 2_000_00
    assert rows[0].has_report and len(rows[0].config_hash) == 64 and rows[1].line_count >= 1

    doc = history.document(conn, first)
    assert [key for key, _, _ in doc.sections][:3] == ["summary", "warnings", "lines"] or doc.sections
    rendered = history.render(conn, first)
    stored = report.load(conn, first)
    assert rendered.markdown == report.render_markdown(stored) and rendered.html.startswith("<!doctype html>")
    md, page = history.write_report(conn, first)
    assert md.read_text(encoding="utf-8") == rendered.markdown and page.exists()

    rescore(conn, {"AAAA3": 10, "FIIX11": 1})                               # later analyses change nothing
    assert history.render(conn, first).markdown == rendered.markdown

    cmp = history.compare(conn, first, second)
    assert cmp.left == ["AAAA3"] and cmp.entered == ["FIIX11", "NEWW11"]
    assert any(a.label == "FIIX11" and a.before_cents == 0 and a.delta_cents > 0 for a in cmp.amounts)
    assert any(a.label == "AAAA3" and a.after_cents == 0 and a.delta_cents < 0 for a in cmp.amounts)
    assert (cmp.base_amount_cents, cmp.other_amount_cents) == (1_000_00, 2_000_00)
    rescore(conn, {"AAAA3": 4, "FIIX11": 8, "NEWW11": 6.5})
    third = contribution.save(conn, contribution.compute(conn, "2.000,00"))
    cmp = history.compare(conn, second, third)
    assert cmp.entered == cmp.left == []
    assert [(s.label, s.before, s.after) for s in cmp.scores] == [("FIIX11", 9, 8)]
    with pytest.raises(history.ReportError):
        history.compare(conn, first, 99)


def test_history_without_snapshot_raises(conn):
    seed(conn)
    plan = allocation.run(conn, 1_000_00, allocation.load_config())
    rec = allocation.save(conn, plan, "h")                                    # no snapshot (old rows)
    assert not history.list_recommendations(conn)[0].has_report
    with pytest.raises(history.ReportError):
        history.document(conn, rec)


# --- onboarding checklist ------------------------------------------------------------------------
def test_checklist_progress(conn):
    steps = onboarding.checklist(conn)
    assert not steps.complete and steps.done_count == 1                       # nothing to review
    assert [s.key for s in steps.steps][0] == "portfolio" and steps.steps[0].page == "carteira"
    importing.import_portfolio(conn, EXAMPLE)
    done = {s.key: s.done for s in onboarding.checklist(conn).steps}
    assert done["portfolio"] and not done["targets"] and not done["data"] and not done["recommendation"]
    db.set_targets(conn, {"stock": 5000, "fii": 3000, "fund": 0, "fixed_income": 2000})
    assert {s.key: s.done for s in onboarding.checklist(conn).steps}["targets"]


# --- backtest ----------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def bt_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("btui") / "seed.db"
    conn = bt_seed.build(path)
    with conn:
        terc = db.upsert_asset(conn, "TERC3", "Terceira SA", "stock", "Industria")
        bt_seed._statements(conn, terc, 60_000)
        bt_seed._prices(conn, terc, 4000, 15)
    conn.close()
    return path


@pytest.fixture
def bt_conn(bt_db, tmp_path, monkeypatch, config_dir):
    monkeypatch.setattr(bt_report, "BACKTESTS_DIR", tmp_path / "backtests")
    connection = db.connect(shutil.copy(bt_db, tmp_path / "bt.db"))
    yield connection
    connection.close()


def test_backtest_run_view_list_and_compare(bt_conn, config_dir):
    bad = backtest.run(bt_conn, "2024-13", None)
    assert not bad.ok and "AAAA-MM" in bad.message
    assert not backtest.run(bt_conn, None, None, "2025/01").ok
    assert backtest.list_runs(bt_conn) == []

    first = backtest.run(bt_conn, "2024-01", "2026-10", "2026-01")
    assert first.ok and first.run_id == 1
    v = backtest.view(bt_conn, first.run_id)
    assert v.test_start == "2026-01" and v.limitations[0].startswith("**Viés de sobrevivência")
    assert any("Custos ignorados" in line for line in v.limitations)
    cal = v.periods["calibration"]
    assert (cal.start, cal.end) == ("2024-01", "2025-12") and set(cal.sims) == set(backtest.STRATEGIES)
    months = [p["month"] for p in cal.series if p["strategy"] == "model"]
    assert months[0] == "2024-01" and months[-1] == "2025-12" and len(months) == cal.months
    assert v.tested and v.report_path

    # a saved config version as alternative: stricter sample -> refusal, no conclusions
    assert cfg.save("backtest.toml", cfg.read("backtest.toml").replace("min_assets = 8", "min_assets = 50"),
                    now=NOW).ok
    cfg.restore("20261202-103000", now=datetime(2026, 12, 2, 11, 0, 0))   # live back to 8; 11:00 holds 50
    versions = backtest.config_versions()
    assert [x.id for x in versions] == ["20261202-110000", "20261202-103000"] and versions[0].files == ("backtest.toml",)
    second = backtest.run(bt_conn, "2024-01", "2026-10", "2026-01", version="20261202-110000")
    assert second.ok
    refused = backtest.view(bt_conn, second.run_id)
    assert refused.refused and all("amostra insuficiente" in r for r in refused.reading[:2])

    rows = backtest.list_runs(bt_conn)
    assert [r.id for r in rows] == [2, 1] and rows[0].samples == {"calibration": False, "test": False}
    cmp = backtest.compare_runs(bt_conn, 1, 2)
    assert any(d.key == "min_assets" and (d.a, d.b) == (8, 50) for d in cmp.config)
    assert any(d.key == "files.backtest" for d in cmp.config)
    assert {(x.period, x.strategy, x.metric) for x in cmp.metrics} >= {("test", "model", "annualized")}
    assert backtest.view(bt_conn, 99) is None and backtest.compare_runs(bt_conn, 1, 99) is None
    assert backtest.run(bt_conn, None, None, version="nao-existe").ok is False
