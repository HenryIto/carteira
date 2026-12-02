"""Smoke tests of the web UI pages (Streamlit AppTest) and of the `carteira ui` launcher."""

import ast
import shutil
import tomllib
from datetime import date
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import bt_seed
from carteira import allocation, cli, collectors, db, inbox, messages as m, report, validation
from carteira.backtest import report as bt_report
from carteira.collectors import prices
from carteira.collectors.common import CollectorResult
from carteira.services import analysis, config_files, contribution, documents, importing
from carteira.ui import context, style
from test_allocation import CFG_TEXT, add_asset, seed
from test_analysis import TODAY, populate
from test_services_data import pdf_bytes
from test_universe import fill_universe
from test_universe_rank import FakeProvider, add_cdi, add_fund
from test_universe_rank_stock import BIG, ON, add_company

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "src" / "carteira" / "ui" / "app.py"
EXAMPLE = ROOT / "data" / "example_portfolio.csv"
PAGES = ("painel", "tutorial", "carteira", "dados", "revisao", "analises", "aporte", "historico", "backtest", "configuracoes",
         "ajuda")


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "ui.db"
    monkeypatch.setenv(context.DB_ENV, str(path))
    cfg = tmp_path / "allocation.toml"
    cfg.write_text(CFG_TEXT, encoding="utf-8")
    monkeypatch.setattr(allocation, "CONFIG_FILE", cfg)
    monkeypatch.setattr(report, "REPORTS_DIR", tmp_path / "reports")
    monkeypatch.setattr(inbox, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(bt_report, "BACKTESTS_DIR", tmp_path / "backtests")
    config = tmp_path / "config"                     # the real config/ folder is never written by tests
    shutil.copytree(ROOT / "config", config, ignore=shutil.ignore_patterns("backups"))
    monkeypatch.setattr(config_files, "CONFIG_DIR", config)
    return path


def fill(path, how):
    conn = db.connect(path)
    how(conn)
    conn.close()


def example(conn):
    importing.import_portfolio(conn, EXAMPLE)


def fresh(conn):
    """Seeded portfolio with every price and CVM report up to date."""
    seed(conn)
    for (aid,) in conn.execute("SELECT id FROM assets WHERE asset_class IN ('stock', 'fii')").fetchall():
        conn.execute("INSERT INTO fii_monthly (asset_id, reference_date, source, fetched_at, source_file, source_rows) "
                     "VALUES (?, ?, 'test', 'now', 'f', '[]')",
                     (aid, date.today().isoformat()))
    conn.commit()


def open_page(page=None):
    at = AppTest.from_file(str(APP), default_timeout=30)
    at.run()
    if page:
        at.switch_page(f"views/{page}.py")
        at.run()
    assert not at.exception, at.exception
    return at


def texts(at):
    parts = [*at.markdown, *at.caption, *at.info, *at.warning, *at.error, *at.success, *at.title, *at.subheader]
    return "\n".join(str(p.value) for p in parts)


# --- Painel -----------------------------------------------------------------------
def test_painel_empty_db(db_path):
    at = open_page()
    body = texts(at)
    assert m.UI_EMPTY_PORTFOLIO in body and m.UI_LAST_REC_NONE in body
    assert not at.warning                                   # nothing stale in an empty DB


def test_painel_example_portfolio_is_stale(db_path):
    fill(db_path, example)
    at = open_page()
    body = texts(at)
    assert "Dados desatualizados" in body                   # no prices / CVM reports yet
    values = [x.value for x in at.metric]
    assert values[0].startswith("≈ R$ ")                    # fixed income -> approximate
    assert values[1] == "7"


def test_painel_fresh_data_and_latest_recommendation(db_path):
    fill(db_path, lambda conn: add_asset(conn, "BAD3", "stock", 1, 100, score=4, alerts=("delinquency_high",)))
    fill(db_path, fresh)
    conn = db.connect(db_path)
    plan = allocation.run(conn, 1_000_00, allocation.load_config())
    allocation.save(conn, plan, "h")
    conn.close()
    at = open_page()
    body = texts(at)
    assert "Dados desatualizados" not in body
    assert "⛔" in body and "BAD3" in body
    assert m.UI_LAST_REC_SUMMARY.split("{")[0] in body and "R$ 1.000,00" in body


# --- Carteira ------------------------------------------------------------------------
def test_carteira_empty_db(db_path):
    at = open_page("carteira")
    assert m.UI_EMPTY_PORTFOLIO in texts(at)


def test_carteira_positions_filter_and_search(db_path):
    fill(db_path, example)
    at = open_page("carteira")
    assert len(at.dataframe) >= 4                           # one table per class (+ candidates list absent)
    at.text_input[0].set_value("FIIX").run()
    assert "FIIs" in texts(at) and "Ações ·" not in texts(at)


def test_carteira_targets_validation_and_save(db_path):
    fill(db_path, example)
    at = open_page("carteira")
    inputs = {ti.label: ti for ti in at.text_input}
    inputs["Ações"].set_value("40")
    inputs["FIIs"].set_value("abc")
    at.run()
    assert any("FIIs" in e.value and "abc" in e.value for e in at.error)
    inputs = {ti.label: ti for ti in at.text_input}
    inputs["FIIs"].set_value("30")
    at.run()
    assert "faltam 30,0 p.p." in texts(at)
    save = next(b for b in at.button if b.label == m.UI_TARGETS_SAVE)
    save.click().run()
    assert any("100%" in e.value for e in at.error)         # sum must be 100%
    inputs = {ti.label: ti for ti in at.text_input}
    inputs["Renda Fixa"].set_value("30")
    at.run()
    next(b for b in at.button if b.label == m.UI_TARGETS_SAVE).click().run()
    assert not at.exception
    assert m.UI_TARGETS_SAVED in [s.value for s in at.success]
    conn = db.connect(db_path)
    assert db.get_targets(conn) == {"stock": 4000, "fii": 3000, "fund": 0, "fixed_income": 3000}
    conn.close()


def test_carteira_candidates_add_and_remove(db_path):
    fill(db_path, example)
    at = open_page("carteira")
    form_inputs = {ti.label: ti for ti in at.text_input}
    form_inputs[m.UI_CAND_KEY].set_value("NOVO3")
    next(s for s in at.selectbox if s.label == m.UI_CAND_CLASS).set_value("stock")
    next(b for b in at.button if b.label == m.UI_CAND_ADD).click().run()
    assert not at.exception
    assert any("NOVO3" in s.value for s in at.success)
    next(b for b in at.button if b.label == m.UI_CAND_REMOVE).click().run()
    assert any("não é mais candidato" in s.value for s in at.success)


def test_carteira_candidate_needs_per_class(db_path):
    fill(db_path, seed)                                  # stock, FII, fixed income + one FII candidate
    at = open_page("carteira")
    body = texts(at)
    assert m.NEEDS_TITLE in body
    for cls in ("stock", "fii", "fixed_income"):
        assert any(x.startswith(f"**{m.CLASS_LABELS[cls]} · ") for x in [str(p.value) for p in at.markdown]), cls
    assert m.NEEDS_LOOK_FOR_TITLE in body and "Fonte:" in body
    assert any(x.label == m.NEEDS_GROUPS_TITLE for x in at.expander)


def test_carteira_candidate_needs_without_targets(db_path):
    at = open_page("carteira")
    assert m.NEEDS_EMPTY in texts(at)


def test_carteira_candidate_needs_bad_config_is_shown_not_raised(db_path, monkeypatch, tmp_path):
    bad = tmp_path / "candidates.toml"
    bad.write_text("[diagnosis]\nmin_gap_pp = 2.0\n", encoding="utf-8")
    monkeypatch.setattr("carteira.needs.CONFIG_FILE", bad)
    fill(db_path, seed)
    at = open_page("carteira")
    assert any("config/candidates.toml" in e.value for e in at.error)
    assert m.UI_ERROR_GENERIC not in [e.value for e in at.error]


def test_carteira_universe_empty_points_to_dados(db_path):
    at = open_page("carteira")
    assert m.UNIVERSE_EMPTY in texts(at)


def test_carteira_universe_search_and_add_from_cvm(db_path, tmp_path):
    fill(db_path, lambda conn: fill_universe(conn, tmp_path / "raw"))
    at = open_page("carteira")
    assert "2 FIIs e 3 tickers de ações" in texts(at)
    table = next(d.value for d in at.dataframe if m.UI_UNIVERSE_COL_TYPE in d.value.columns)
    assert list(table[m.UI_COL_TICKER]) == ["HGLG11", "KNCR11", "BNKX11", "BNKX4", "WEGE3"]
    at.text_input(key="universe_search").set_value("papel").run()
    table = next(d.value for d in at.dataframe if m.UI_UNIVERSE_COL_TYPE in d.value.columns)
    assert list(table[m.UI_COL_TICKER]) == ["KNCR11"] and list(table[m.UI_UNIVERSE_COL_TYPE]) == ["Papel"]
    next(ti for ti in at.text_input if ti.label == m.UI_CAND_KEY).set_value("KNCR11")
    next(b for b in at.button if b.label == m.UI_CAND_ADD).click().run()
    assert not at.exception and any("KNCR11 cadastrado como candidato" in x.value for x in at.success)


def test_carteira_market_ranking_with_and_without_prices(db_path, monkeypatch):
    def universe(conn):
        add_fund(conn, "GOOD11", "1" * 14, dy=0.010)
        add_fund(conn, "PAPR11", "2" * 14, kind="paper")
        add_cdi(conn)
    fill(db_path, universe)
    monkeypatch.setattr(prices, "YFinanceProvider", lambda suffix: FakeProvider({"GOOD11": 90_00}))
    at = open_page("carteira")
    assert m.UI_RANK_NONE in texts(at)
    next(b for b in at.button if b.label == m.UI_RANK_RUN_NO_PRICES).click().run()
    assert not at.exception
    table = next(d.value for d in at.dataframe if m.UI_RANK_COL_PRE in d.value.columns)
    assert sorted(table[m.UI_RANK_COL_TICKER]) == ["GOOD11", "PAPR11"]
    assert set(table[m.UI_RANK_COL_STATUS]) == {"… " + m.RANK_STATUS["pre_only"]}
    next(b for b in at.button if b.label == m.UI_RANK_RUN).click().run()
    assert not at.exception and "PAPR11: " in texts(at)                   # no close for PAPR11: shown, not hidden
    table = next(d.value for d in at.dataframe if m.UI_RANK_COL_PRE in d.value.columns)
    assert list(table[m.UI_RANK_COL_TICKER])[0] == "GOOD11" and "R$ 90,00" in list(table[m.UI_RANK_COL_PRICE])
    detail = next(d.value for d in at.dataframe if m.UI_RANK_COL_SOURCE in d.value.columns)
    assert any("relatório gerencial" in note for note in detail[m.UI_RANK_COL_SOURCE])


def test_carteira_market_ranking_of_stocks(db_path, monkeypatch):
    fill(db_path, lambda conn: (add_company(conn, "1" * 14, "BOA SA", [("BOAS3", ON)], equity=BIG),
                                add_company(conn, "4" * 14, "BANCO SA", [("BANC4", ON)], sector="Bancos", equity=BIG)))
    monkeypatch.setattr(prices, "YFinanceProvider", lambda suffix: FakeProvider({"BOAS3": 10_00}))
    at = open_page("carteira")
    at.radio(key="rank_class").set_value("stock").run()
    assert not at.exception and m.UI_RANK_NONE in texts(at)
    next(b for b in at.button if b.label == m.UI_RANK_RUN).click().run()
    assert not at.exception and "1 setor não avaliado pelo analista" in texts(at)
    table = next(d.value for d in at.dataframe if m.UI_RANK_COL_PRE in d.value.columns)
    assert list(table[m.UI_RANK_COL_TICKER]) == ["BOAS3"] and m.UI_RANK_COL_MARKET_CAP in table.columns
    assert list(table[m.UI_RANK_COL_SECTOR]) == ["Máquinas e Equipamentos"]
    detail = next(d.value for d in at.dataframe if m.UI_RANK_COL_SOURCE in d.value.columns)
    assert any("composição do capital" in note for note in detail[m.UI_RANK_COL_SOURCE])


# --- Aporte ---------------------------------------------------------------------------
def test_aporte_empty_db(db_path):
    at = open_page("aporte")
    at.text_input[0].set_value("1.000,00")
    at.button[0].click().run()
    assert m.APORTE_NO_ASSETS in texts(at)


def test_aporte_invalid_value(db_path):
    at = open_page("aporte")
    at.text_input[0].set_value("mil")
    at.button[0].click().run()
    assert any("valor inválido" in e.value for e in at.error)


def test_aporte_stale_example_portfolio(db_path):
    fill(db_path, example)
    fill(db_path, lambda conn: db.set_targets(conn, {"stock": 4000, "fii": 3000, "fund": 0, "fixed_income": 3000}))
    at = open_page("aporte")
    at.text_input[0].set_value("1.000,00")
    at.button[0].click().run()
    assert not at.exception
    assert any("desatualizados" in w.value for w in at.warning)


def test_aporte_calculate_save_and_report(db_path):
    fill(db_path, fresh)
    at = open_page("aporte")
    at.text_input[0].set_value("1.000,00")
    at.button[0].click().run()
    assert not at.exception
    assert [x.value for x in at.metric][0] == "R$ 1.000,00"
    assert "AAAA3" in at.dataframe[0].value.to_string()
    assert at.expander and at.expander[0].label == m.UI_EXPLAIN
    next(b for b in at.button if b.label == m.UI_REPORT).click().run()
    assert not at.exception
    assert m.UI_SAVED.format(id=1) in [s.value for s in at.success]
    assert any("aporte_" in c.value and c.value.endswith(".html") for c in at.caption)
    conn = db.connect(db_path)
    assert conn.execute("SELECT COUNT(*) FROM recommendations").fetchone()[0] == 1
    conn.close()


# --- Dados ------------------------------------------------------------------------------
def button(at, label):
    return next(b for b in at.button if b.label == label)


def test_dados_empty_db(db_path):
    at = open_page("dados")
    body = texts(at)
    assert m.UI_STATUS_EMPTY in body and m.UI_DOCS_EMPTY in body and m.UI_IDS_NONE in body
    assert m.UI_EXTRACT_PENDING.format(count=0) in body
    assert button(at, m.UI_EXTRACT_BUTTON).disabled and button(at, m.UI_UPLOAD_BUTTON).disabled


def test_dados_example_status_filter_and_missing_ids(db_path):
    fill(db_path, example)
    at = open_page("dados")
    assert "desatualizado" in texts(at)
    table = at.dataframe[0].value.to_string()
    assert "AAAA3" in table and m.UI_STALE in table and m.UI_NOT_APPLICABLE in table
    next(c for c in at.checkbox if c.label == m.UI_STATUS_STALE_ONLY).check().run()
    assert m.UI_FRESH not in at.dataframe[0].value.to_string()           # fixed income (fresh) hidden
    button(at, m.UI_IDS_SAVE).click().run()                              # missing ids listed, nothing typed
    assert not at.exception and m.UI_IDS_NO_CHANGES in [w.value for w in at.warning]


def test_dados_update_runs_collectors_with_summary(db_path, monkeypatch):
    monkeypatch.setattr(collectors, "COLLECTORS", {
        "prices": lambda c, s: CollectorResult("prices", added=5),
        "cvm": lambda c, s: CollectorResult("cvm", failures=["arquivo.zip: falha de rede"])})
    monkeypatch.setattr(collectors, "load_sources", lambda: {})
    at = open_page("dados")
    button(at, m.UI_UPDATE_ALL).click().run()
    assert not at.exception
    assert any("concluída com 1 falha(s)" in w.value for w in at.warning)   # leading ⚠ becomes the alert icon
    table = at.dataframe[0].value.to_string()
    assert "Preços" in table and "falha de rede" in table and m.UI_UPDATE_RESULT_FAIL in table
    button(at, m.UI_UPDATE_ONE.format(label=m.UPDATE_LABELS["prices"])).click().run()
    assert any("concluída sem falhas" in s.value for s in at.success)


def test_dados_needs_review_document_assign_and_extract(db_path, tmp_path):
    fill(db_path, example)
    fill(db_path, lambda conn: documents.upload_and_process(conn, [("maio.pdf", pdf_bytes("maio de 2025"))]))
    at = open_page("dados")
    assert m.UI_DOC_STATUS_BADGES["needs_review"] in at.dataframe[-1].value.to_string()
    assert m.UI_ASSIGN_TITLE in texts(at)
    assert next(s for s in at.selectbox if s.label == m.UI_ASSIGN_ASSET).value      # first asset preselected
    button(at, m.UI_ASSIGN_BUTTON).click().run()
    assert not at.exception
    assert any("pendente de extração" in s.value for s in at.success)
    assert (tmp_path / "data" / "processed").is_dir()
    assert m.UI_EXTRACT_PENDING.format(count=1) in texts(at)
    button(at, m.UI_EXTRACT_BUTTON).click().run()
    assert not at.exception
    assert any("1 com falha" in w.value for w in at.warning)
    assert m.UI_DOC_STATUS_BADGES["extraction_failed"] in at.dataframe[-2].value.to_string()


# --- Revisão ------------------------------------------------------------------------------
def needs_review(conn):
    data = Path(inbox.DATA_DIR)
    db.upsert_asset(conn, "GGRC11", "GGR", "fii", None)
    path = data / "processed" / "GGRC11" / "2025-05.pdf"
    path.parent.mkdir(parents=True)
    path.write_bytes(pdf_bytes("página 1", "Vacância financeira 150%"))
    conn.execute("INSERT INTO documents (sha256, original_filename, asset_id, reference_month, status, "
                 "stored_path, first_seen_at) VALUES ('h', 'ggrc.pdf', 1, '2025-05', 'extracted', "
                 "'processed/GGRC11/2025-05.pdf', 't')")
    for name, value in (("vacancy_financial", 150.0), ("delinquency", None)):
        conn.execute("INSERT INTO indicators (asset_id, document_id, reference_month, name, value, unit, "
                     "source_page, source_snippet, extracted_at) VALUES (1, 1, '2025-05', ?, ?, '%', 2, "
                     "'Vacância financeira 150%', 't')", (name, value))
    conn.commit()
    validation.validate_pending(conn, {"range": {"vacancy_financial": {"min": 0, "max": 100}},
                                       "required": {"fii": ["delinquency"]}})


def test_revisao_empty_db(db_path):
    at = open_page("revisao")
    assert m.UI_REVIEW_NONE in [s.value for s in at.success]
    assert at.metric[0].value == "0"


def test_revisao_approve_correct_and_counter(db_path):
    fill(db_path, needs_review)
    at = open_page("revisao")
    assert at.metric[0].value == "2"
    assert "fora da faixa" in texts(at) and "ggrc.pdf" in texts(at)
    assert at.get("image"), "source page image should be rendered"
    button(at, m.UI_REVIEW_CORRECT).click().run()                       # empty value -> error, nothing saved
    assert m.UI_REVIEW_CORRECT_EMPTY in [e.value for e in at.error]
    button(at, m.UI_REVIEW_APPROVE).click().run()
    assert not at.exception
    assert m.REVIEW_APPROVED.format(id=1) in [s.value for s in at.success]
    assert at.metric[0].value == "1"
    assert button(at, m.UI_REVIEW_APPROVE).disabled                     # remaining one has no value
    at.text_input[0].set_value("abc")
    button(at, m.UI_REVIEW_CORRECT).click().run()
    assert any("Valor inválido" in e.value for e in at.error)
    at.text_input[0].set_value("1,5")
    button(at, m.UI_REVIEW_CORRECT).click().run()
    assert any("corrigido para 1,50%" in s.value for s in at.success)
    assert m.UI_REVIEW_NONE in [s.value for s in at.success] and at.metric[0].value == "0"


def test_revisao_reject(db_path):
    fill(db_path, needs_review)
    at = open_page("revisao")
    button(at, m.UI_REVIEW_REJECT).click().run()
    assert m.REVIEW_REJECTED.format(id=1) in [s.value for s in at.success] and at.metric[0].value == "1"


# --- Análises -----------------------------------------------------------------------------
def test_analises_empty_db(db_path):
    at = open_page("analises")
    body = texts(at)
    assert m.UI_RANKING_EMPTY in body and m.UI_DRILL_NONE in body and m.UI_FI_NONE in body
    button(at, m.UI_ANALYZE_BUTTON).click().run()
    assert not at.exception and m.UI_ANALYZE_NO_ASSETS in [s.value for s in at.success]


def test_analises_example_run_and_fixed_income_fields(db_path):
    fill(db_path, example)
    at = open_page("analises")
    assert m.UI_SCORE_STATUS["not_analyzed"] in at.dataframe[0].value.to_string()
    button(at, m.UI_ANALYZE_BUTTON).click().run()
    assert not at.exception
    assert any("Análise concluída" in s.value for s in at.success)
    body = texts(at)
    assert "Ações · 2 ativo(s)" in body and "Fundos" in body and m.UI_RANKING_NOTE in body
    assert "não avaliado" in at.dataframe[0].value.to_string()
    assert m.UI_SCORE_STATUS["unsupported_class"] in at.dataframe[3].value.to_string()
    rating = next(t for t in at.text_input if t.label == m.UI_FI_RATING)
    rating.set_value("XYZ")
    button(at, m.UI_FI_SAVE).click().run()
    assert any("não reconhecido" in e.value for e in at.error)
    rating = next(t for t in at.text_input if t.label == m.UI_FI_RATING)
    rating.set_value("AA+")
    next(s for s in at.selectbox if s.label == m.UI_FI_FGC).set_value(True)
    button(at, m.UI_FI_SAVE).click().run()
    assert not at.exception and any("atualizados" in s.value for s in at.success)
    conn = db.connect(db_path)
    assert conn.execute("SELECT COUNT(*) FROM positions WHERE credit_rating = 'AA+' AND fgc_covered = 1"
                        ).fetchone()[0] == 1
    conn.close()


def test_analises_drill_down_with_history(db_path):
    def fii(conn):
        db.upsert_asset(conn, "FIIX11", "Fundo X", "fii", "Logistica")
        conn.commit()
        populate(conn)
        analysis.run_all(conn, today=TODAY)                              # data is fresh on TODAY

    fill(db_path, fii)
    at = open_page("analises")
    assert m.UI_DRILL_HISTORY_ONE in texts(at)
    fill(db_path, lambda conn: analysis.run_all(conn, today=TODAY))
    at = open_page("analises")
    assert not at.exception
    criteria = at.dataframe[1].value
    sources = dict(zip(criteria[m.UI_COL_CRITERION], criteria[m.UI_COL_SOURCE_DOC]))
    assert sources[m.CRITERION_LABELS["pvp"]] == "FIIX11-2025-06.pdf, p. 7"
    assert len(at.get("vega_lite_chart")) == 2                          # criteria bars + score history
    assert [x.value for x in at.metric][2] == m.UI_SCORE_STATUS["rated"]
    button(at, m.UI_ANALYZE_BUTTON).click().run()                       # today: data is stale -> not rated
    assert not at.exception and m.UI_SCORE_STATUS["not_rated"] in at.dataframe[0].value.to_string()


# --- every page: empty DB, example data, error scenario --------------------------------------
NO_DB_PAGES = ("configuracoes", "ajuda", "tutorial")


@pytest.mark.parametrize("scenario", ["empty", "example", "error"])
@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders_without_raw_errors(db_path, monkeypatch, tmp_path, page, scenario):
    if scenario == "example":
        fill(db_path, example)
    elif scenario == "error":
        broken = tmp_path / "not_a_db"
        broken.mkdir()                                       # a folder: SQLite cannot open it
        monkeypatch.setenv(context.DB_ENV, str(broken))
        (config_files.CONFIG_DIR / config_files.EDITABLE[0]).write_text("[criteria\n", encoding="utf-8")
    at = open_page(None if page == "painel" else page)
    assert at.title[0].value == m.UI_PAGE_TITLES[page] or scenario == "error"
    assert "Traceback" not in texts(at)
    if scenario == "error" and page not in NO_DB_PAGES:
        assert m.UI_ERROR_GENERIC in [e.value for e in at.error]
        assert any(x.label == m.UI_ERROR_DETAILS for x in at.expander)
    else:
        assert m.UI_ERROR_GENERIC not in [e.value for e in at.error]
    if scenario == "error" and page == "configuracoes":
        assert any("texto TOML inválido" in e.value for e in at.error)


def test_no_page_imports_the_db_layer():
    """Pages talk to services only (plus messages and the ui helpers)."""
    allowed = ("streamlit", "carteira.messages", "carteira.services", "carteira.ui", "decimal", "pathlib")
    for path in sorted((APP.parent / "views").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module] if node.module != "carteira" else [f"carteira.{a.name}" for a in node.names]
            else:
                continue
            for name in names:
                assert name.startswith(allowed), f"{path.name} imports {name}"
                assert "sqlite3" not in name and name != "carteira.db"


def test_painel_first_steps_checklist(db_path):
    at = open_page()
    body = texts(at)
    assert m.UI_STEPS_TITLE in body and m.UI_STEPS_CAPTION.format(done=1, total=7) in body
    assert m.UI_STEP_LABELS["portfolio"] in body and m.UI_STEP_TODO in body
    fill(db_path, example)
    assert m.UI_STEPS_CAPTION.format(done=2, total=7) in texts(open_page())


# --- Histórico --------------------------------------------------------------------------------
def two_recommendations(conn):
    fresh(conn)
    contribution.save(conn, contribution.compute(conn, "1.000,00"))
    contribution.save(conn, contribution.compute(conn, "2.500,00"))


def test_historico_empty(db_path):
    at = open_page("historico")
    assert m.UI_HIST_EMPTY in texts(at)


def test_historico_open_download_regenerate_and_compare(db_path, tmp_path):
    fill(db_path, two_recommendations)
    at = open_page("historico")
    table = at.dataframe[0].value.to_string()
    assert "R$ 2.500,00" in table and "R$ 1.000,00" in table and m.UI_HIST_HAS_REPORT in table
    body = texts(at)
    assert "Recomendação de aporte #2" in body or "#2" in body
    assert m.REPORT_SECTION_TITLES["summary"] in body and m.REPORT_SECTION_TITLES["method"] in body
    assert len(at.get("download_button")) == 2
    at.selectbox(key="hist_rec").set_value(1).run()
    assert "R$ 1.000,00" in texts(at)
    button(at, m.UI_HIST_REGENERATE).click().run()
    assert not at.exception and any(".html" in s.value for s in at.success)
    assert list((tmp_path / "reports").glob("aporte_*_1.md"))
    body = texts(at)
    assert m.UI_HIST_TOTALS.format(a="R$ 1.000,00", b="R$ 2.500,00") in body
    assert m.UI_HIST_AMOUNTS in body
    at.selectbox(key="hist_base").set_value(2).run()
    assert m.UI_HIST_COMPARE_SAME in [w.value for w in at.warning]


# --- Backtest ---------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def bt_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("btui") / "seed.db"
    bt_seed.build(path).close()
    return path


def test_backtest_empty_db_run_shows_friendly_error(db_path):
    at = open_page("backtest")
    assert m.UI_BT_EMPTY in texts(at) and m.UI_BT_COMPARE_NEED_TWO in texts(at)
    button(at, m.UI_BT_RUN).click().run()
    assert not at.exception
    assert any("cotações" in e.value for e in at.error)


def test_backtest_run_limitations_first_list_and_compare(db_path, bt_db):
    shutil.copy(bt_db, db_path)
    at = open_page("backtest")
    inputs = {t.label: t for t in at.text_input}
    inputs[m.UI_BT_START].set_value("2024-01")
    inputs[m.UI_BT_END].set_value("2026-10")
    inputs[m.UI_BT_SPLIT].set_value("2026-01")
    button(at, m.UI_BT_RUN).click().run()
    assert not at.exception
    assert any("Backtest #1 gravado" in s.value for s in at.success)
    md = [x.value for x in at.markdown]
    limits = next(i for i, v in enumerate(md) if m.UI_BT_LIMITS in v)
    first_number = next(i for i, v in enumerate(md) if m.UI_BT_METRICS in v or "amostra insuficiente" in v
                        or m.UI_BT_PERIOD_HEAD.split(":")[0] in v)
    assert limits < first_number                                     # limitations come first
    assert "Viés de sobrevivência" in md[limits + 1]
    assert m.UI_BT_CRITERIA in texts(at)
    # the seed has too few assets for the default sample: the service refuses conclusions
    assert m.UI_BT_REFUSED in [w.value for w in at.warning]
    assert m.UI_BT_READING not in texts(at)
    # second run with an alternative split, then compare
    inputs = {t.label: t for t in at.text_input}
    inputs[m.UI_BT_SPLIT].set_value("2025-06")
    button(at, m.UI_BT_RUN).click().run()
    assert any("Backtest #2 gravado" in s.value for s in at.success)
    body = texts(at)
    assert m.UI_BT_COMPARE_METRICS in body and m.UI_BT_COMPARE_CONFIG in body
    compare = at.dataframe[-1].value.to_string()
    assert "test_start" in compare and "2026-01" in compare and "2025-06" in compare


def test_backtest_chart_when_sample_is_sufficient(db_path, bt_db, monkeypatch):
    shutil.copy(bt_db, db_path)
    path = config_files.CONFIG_DIR / "backtest.toml"
    text = path.read_text(encoding="utf-8").replace("min_assets = 8", "min_assets = 1").replace(
        "min_months = 24", "min_months = 1")
    assert config_files.save("backtest.toml", text).ok
    version = config_files.list_backups()[0].id                       # holds the old (strict) file
    assert config_files.restore(version).ok                           # live is strict again ...
    alt = config_files.list_backups()[0].id                           # ... and this version is lenient
    at = open_page("backtest")
    next(s for s in at.selectbox if s.label == m.UI_BT_VERSION).set_value(alt)
    button(at, m.UI_BT_RUN).click().run()
    assert not at.exception
    assert m.UI_BT_REFUSED not in [w.value for w in at.warning]
    assert len(at.get("vega_lite_chart")) >= 1 and m.UI_BT_READING in texts(at)


# --- Configurações ------------------------------------------------------------------------------
def test_configuracoes_structured_edit_diff_save_and_restore(db_path):
    rel = "analysts/fii.toml"
    original = config_files.read(rel)
    at = open_page("configuracoes")
    at.selectbox(key="cfg_file").set_value(rel).run()
    body = texts(at)
    assert "provisórios" in body and config_files.hashes().allocation[:12] in body
    assert m.UI_CFG_WEIGHTS_WARNING in [i.value for i in at.info]
    key = f"cfg::{rel}::criteria.brick.vacancy_financial"
    at.number_input(key=f"{key}.worst").set_value(1.0)                # lower_is_better: worst must be > best
    button(at, m.UI_CFG_REVIEW).click().run()
    assert any("não combinam" in e.value for e in at.error)
    assert config_files.read(rel) == original
    at.number_input(key=f"{key}.worst").set_value(15.0)
    at.number_input(key=f"{key}.weight").set_value(4.0)
    button(at, m.UI_CFG_REVIEW).click().run()
    assert not at.exception
    assert m.UI_CFG_DIFF_TITLE in texts(at)
    assert "criteria.brick.vacancy_financial.weight" in at.dataframe[0].value.to_string()
    assert config_files.read(rel) == original                         # nothing saved before confirming
    button(at, m.UI_CFG_SAVE).click().run()
    assert not at.exception
    assert any("Cópia de segurança" in s.value for s in at.success)
    assert "weight = 4" in config_files.read(rel)
    backup = config_files.list_backups()[0]
    assert config_files.backup_text(backup.id, rel) == original
    button(at, m.UI_CFG_RESTORE).click().run()
    assert not at.exception and any("restaurada" in s.value for s in at.success)
    assert config_files.read(rel) == original and len(config_files.list_backups()) == 2


def test_configuracoes_raw_editor_and_sources(db_path):
    at = open_page("configuracoes")
    at.selectbox(key="cfg_file").set_value("allocation.toml").run()
    at.text_area(key="raw::allocation.toml").set_value("[eligibility\nmin_score = 5")
    button(at, m.UI_CFG_RAW_CHECK).click().run()
    assert any("texto TOML inválido" in e.value for e in at.error)
    text = config_files.read("allocation.toml").replace("min_score = 5.0", "min_score = 6.5")
    at.text_area(key="raw::allocation.toml").set_value(text)
    button(at, m.UI_CFG_RAW_CHECK).click().run()
    assert "eligibility.min_score" in at.dataframe[0].value.to_string()
    button(at, m.UI_CFG_SAVE).click().run()
    assert "min_score = 6.5" in config_files.read("allocation.toml")
    # sources: read-only table until the toggle is on
    assert "api.bcb.gov.br" in at.dataframe[-1].value.to_string()
    assert not any(t.key == "raw::sources.toml" for t in at.text_area)
    at.toggle(key="cfg_sources_edit").set_value(True).run()
    assert any(t.key == "raw::sources.toml" for t in at.text_area)


# --- Ajuda ----------------------------------------------------------------------------------------
def test_ajuda_has_disclaimer_and_rules(db_path):
    at = open_page("ajuda")
    body = texts(at)
    assert "não** é recomendação" in body and "notícias" in body and "Cobertura" in body


# --- Tutorial -------------------------------------------------------------------------------------
def test_tutorial_covers_every_page_and_links_to_real_pages(db_path):
    at = open_page("tutorial")
    body = texts(at)
    assert m.UI_TUTORIAL_ROUTINE_TITLE in body and m.UI_TUTORIAL_STUCK_TITLE in body
    assert set(m.UI_TUTORIAL_PAGES) == set(PAGES) - {"tutorial"}
    assert [x.label for x in at.expander] == [m.UI_PAGE_TITLES[p] for p in m.UI_TUTORIAL_PAGES]
    linked = ([p for p, _ in m.UI_TUTORIAL_FLOW] + [p for p, _ in m.UI_TUTORIAL_FIRST_STEPS]
              + [p for p, _ in m.UI_TUTORIAL_ROUTINE_STEPS] + [p for *_, p in m.UI_TUTORIAL_STUCK])
    for page in linked:
        assert (APP.parent / "views" / f"{page}.py").exists(), page
    # button/tab names the tutorial quotes must match the real labels
    for label in (m.UI_TAB_IMPORT, m.UI_TAB_TARGETS, m.UI_TARGETS_SAVE, m.UI_TAB_CANDIDATES, m.UI_TAB_IDS,
                  m.UI_TAB_UPDATE, m.UI_UPDATE_ALL, m.UI_TAB_UPLOAD, m.UI_UPLOAD_BUTTON, m.UI_REVIEW_APPROVE,
                  m.UI_REVIEW_CORRECT, m.UI_REVIEW_REJECT, m.UI_ANALYZE_BUTTON, m.UI_TAB_RANKING, m.UI_TAB_DRILL,
                  m.UI_APORTE_CALC, m.UI_LINES_TITLE, m.UI_SAVE, m.UI_TAB_DOCUMENTS, m.UI_EXTRACT_BUTTON):
        assert f"**{label}**" in body, label


def test_painel_links_to_tutorial_while_setup_is_incomplete(db_path):
    at = open_page()
    assert any(m.UI_STEPS_TUTORIAL_LINK in str(x.proto) for x in at.get("page_link"))


# --- theme / launcher -------------------------------------------------------------------
def test_streamlit_config_is_local_and_matches_style():
    cfg = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert "address" not in cfg["server"]          # branch `demo`: hosted preview; main keeps 127.0.0.1
    assert cfg["browser"]["gatherUsageStats"] is False
    for mode in ("light", "dark"):
        assert cfg["theme"][mode] == style.THEME[mode]


def test_ui_command_binds_localhost(tmp_path):
    calls = []

    class Done:
        returncode = 0

    def fake_run(cmd, cwd, env):
        calls.append((cmd, cwd, env))
        return Done()

    args = cli.build_parser().parse_args(["--db", str(tmp_path / "x.db"), "ui", "--port", "8765", "--no-browser"])
    conn = db.connect(tmp_path / "x.db")
    assert cli.cmd_ui(args, conn, run=fake_run) == 0
    conn.close()
    cmd, cwd, env = calls[0]
    joined = " ".join(cmd)
    assert "streamlit run" in joined and cmd[4].endswith("app.py")
    assert "--server.address 127.0.0.1" in joined and "--server.port 8765" in joined
    assert "--browser.gatherUsageStats false" in joined and "--server.headless true" in joined
    assert cwd == db.PROJECT_ROOT and env[context.DB_ENV] == str((tmp_path / "x.db").resolve())
