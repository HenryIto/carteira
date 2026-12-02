"""Smoke tests of the web UI pages (Streamlit AppTest) and of the `carteira ui` launcher."""

import tomllib
from datetime import date
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from carteira import allocation, cli, db, messages as m, report
from carteira.services import importing
from carteira.ui import context, style
from test_allocation import CFG_TEXT, add_asset, seed

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "src" / "carteira" / "ui" / "app.py"
EXAMPLE = ROOT / "data" / "example_portfolio.csv"
PLACEHOLDERS = ("dados", "revisao", "analises", "historico", "backtest", "configuracoes")


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "ui.db"
    monkeypatch.setenv(context.DB_ENV, str(path))
    cfg = tmp_path / "allocation.toml"
    cfg.write_text(CFG_TEXT, encoding="utf-8")
    monkeypatch.setattr(allocation, "CONFIG_FILE", cfg)
    monkeypatch.setattr(report, "REPORTS_DIR", tmp_path / "reports")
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


# --- placeholders ----------------------------------------------------------------------
@pytest.mark.parametrize("page", PLACEHOLDERS)
def test_placeholder_pages(db_path, page):
    at = open_page(page)
    assert at.title[0].value == m.UI_PAGE_TITLES[page]
    assert "próximas etapas" in at.info[0].value


# --- theme / launcher -------------------------------------------------------------------
def test_streamlit_config_is_local_and_matches_style():
    cfg = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert cfg["server"]["address"] == "127.0.0.1"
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
