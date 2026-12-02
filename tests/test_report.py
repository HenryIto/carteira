"""Contribution report: sections, warnings, sources, changes, regeneration, collisions, HTML, formatting."""

import re
from datetime import date, timedelta

import pytest

from carteira import allocation, cli, db, messages, report
from test_allocation import CFG_TEXT, add_asset, run_cli


@pytest.fixture
def env(tmp_path, monkeypatch):
    path = tmp_path / "r.db"
    conn = db.connect(path)
    today = date.today().isoformat()
    # stock with criteria + a manually corrected indicator, and a document source
    stock = add_asset(conn, "AAAA3", "stock", 10, 3000, score=8)
    fii = add_asset(conn, "FIIX11", "fii", 4, 9000, score=7, alerts=("pvp_high",))
    add_asset(conn, None, "fixed_income", 1, 100000, score=7, name="CDB Banco X", invested=100000)
    add_asset(conn, "LOWW3", "stock", 10, 1000, score=2)                       # excluded: score too low
    db.set_targets(conn, {"stock": 4000, "fii": 4000, "fixed_income": 2000, "fund": 0})
    doc = conn.execute(
        "INSERT INTO documents (sha256, original_filename, asset_id, doc_type, status, stored_path, first_seen_at) "
        "VALUES ('x', 'relatorio_gerencial_2026-10.pdf', ?, 'report', 'extracted', 'p', 'now')", (fii,)).lastrowid
    ind = conn.execute(
        "INSERT INTO indicators (asset_id, document_id, name, value, unit, source_page, extracted_at, "
        "validation_status, original_value, manually_set) VALUES (?, ?, 'vacancy', 4.5, '%', 7, 'now', "
        "'approved', 9.0, 1)", (fii, doc)).lastrowid
    sid = conn.execute("SELECT MAX(id) FROM analysis_scores WHERE asset_id = ?", (fii,)).fetchone()[0]
    conn.execute("INSERT INTO analysis_criteria (score_id, name, input_name, input_value, score, weight, "
                 "indicator_id, source_page, source_note, stale) VALUES (?, 'Vacância', 'vacancy', 4.5, 8, 20, ?, 7, "
                 "'vacância 4,5% (ref. 2026-10)', 0)", (sid, ind))
    sid2 = conn.execute("SELECT MAX(id) FROM analysis_scores WHERE asset_id = ?", (stock,)).fetchone()[0]
    conn.execute("INSERT INTO analysis_criteria (score_id, name, input_name, input_value, score, weight, "
                 "source_note, stale) VALUES (?, 'ROE', 'roe', 12.5, 7, 10, 'CVM DFP de 2025-12, arquivo dfp.csv', 0)",
                 (sid2,))
    conn.execute("INSERT INTO rates VALUES ('cdi', ?, 10.65, 'bcb-sgs', 'now')", (today,))
    conn.commit()
    cfg_file = tmp_path / "allocation.toml"
    cfg_file.write_text(CFG_TEXT, encoding="utf-8")
    monkeypatch.setattr(allocation, "CONFIG_FILE", cfg_file)
    monkeypatch.setattr(report, "REPORTS_DIR", tmp_path / "reports")
    conn.close()
    return path


def make_rec(path, value="1.000,00"):
    conn = db.connect(path)
    cfg = allocation.load_config()
    plan = allocation.run(conn, allocation.parse_brl(value), cfg)
    rec = allocation.save(conn, plan, cfg.config_hash, snapshot=report.build_snapshot(conn, plan, cfg))
    return conn, rec


def section(text, n):
    return re.split(r"^## ", text, flags=re.M)[n]


def headings(text):
    return re.findall(r"^## (.+)$", text, re.M)


def test_sections_present_and_in_order(env):
    conn, rec = make_rec(env)
    make_rec(env)                                                    # second one -> "changes" exists
    md = report.render_markdown(report.load(conn, rec + 1))
    titles = messages.REPORT_SECTION_TITLES
    assert headings(md) == [titles[k] for k in ("summary", "warnings", "lines", "detail", "changes", "method")]
    page = report.render_html(report.load(conn, rec + 1))
    ids = re.findall(r'<section id="(\w+)"', page)
    assert ids == ["summary", "warnings", "lines", "detail", "changes", "method"]
    assert "<details>" in page and "## " not in page


def test_no_changes_section_without_previous(env):
    conn, rec = make_rec(env)
    md = report.render_markdown(report.load(conn, rec))
    assert messages.REPORT_SECTION_TITLES["changes"] not in headings(md)
    assert "não é recomendação de investimento" in md and "notícias" in md


def test_warnings_for_stale_excluded_and_alerts(env):
    conn = db.connect(env)
    conn.execute("UPDATE prices SET date = ? WHERE asset_id = (SELECT id FROM assets WHERE ticker = 'FIIX11')",
                 ((date.today() - timedelta(days=60)).isoformat(),))
    conn.commit()
    conn.close()
    conn, rec = make_rec(env)
    md = report.render_markdown(report.load(conn, rec))
    warn = section(md, 2)
    assert warn.startswith(messages.REPORT_SECTION_TITLES["warnings"])
    assert "FIIX11: último dado de preço em" in warn                  # stale asset with its last data date
    assert "LOWW3" in warn and "nota 2,0 abaixo do mínimo" in warn     # excluded and why


def test_alert_on_recommended_asset_listed(env):
    conn, rec = make_rec(env)
    md = report.render_markdown(report.load(conn, rec))
    assert messages.REPORT_ALERTS_TITLE in md


def test_sources_for_every_criterion(env):
    conn, rec = make_rec(env)
    data = report.load(conn, rec)
    md = report.render_markdown(data)
    assert "relatorio_gerencial_2026-10.pdf, p. 7" in md
    assert "indicador corrigido manualmente (valor extraído: 9,00)" in md
    assert "CVM DFP de 2025-12, arquivo dfp.csv" in md
    assert "provedor: test" in md and "CDI: 10,65" in md and "bcb-sgs" in md
    for detail in data["snapshot"]["details"].values():
        for c in detail["criteria"]:
            assert c["document"] or c["note"]                          # every criterion carries a source


def test_changes_since_previous(env):
    conn, first = make_rec(env, "1.000,00")
    conn.execute("UPDATE analysis_scores SET total_score = 9.0 WHERE asset_id = "
                 "(SELECT id FROM assets WHERE ticker = 'AAAA3')")
    add_asset(conn, "NEWW11", "fii", price=5000, score=9.5, candidate=True)
    conn.commit()
    conn, second = make_rec(env, "1.000,00")
    md = report.render_markdown(report.load(conn, second))
    changes = section(md, -2)
    assert f"recomendação #{first}" in changes
    assert "NEWW11" in changes.split("Entraram na lista:")[1].splitlines()[0]
    assert "AAAA3: nota 8,0 → 9,0 (+1,0)" in changes


def test_regeneration_does_not_recompute(env):
    conn, rec = make_rec(env)
    before = report.render_markdown(report.load(conn, rec)), report.render_html(report.load(conn, rec))
    conn.execute("UPDATE analysis_scores SET total_score = 1.0")       # data changes after the recommendation
    conn.execute("UPDATE prices SET close_cents = 1")
    conn.execute("UPDATE indicators SET value = 99, manually_set = 0")
    conn.commit()
    after = report.render_markdown(report.load(conn, rec)), report.render_html(report.load(conn, rec))
    assert before == after


def test_never_overwrites(env, tmp_path):
    conn, rec = make_rec(env)
    first = report.write_report(conn, rec)
    second = report.write_report(conn, rec)
    third = report.write_report(conn, rec)
    names = {p.name for p in (*first, *second, *third)}
    assert len(names) == 6 and first[0].name == f"aporte_{date.today().isoformat()}_{rec}.md"
    assert first[0].read_text(encoding="utf-8").replace("\r", "") == second[0].read_text(encoding="utf-8")


def test_html_is_self_contained(env):
    conn, rec = make_rec(env)
    page = report.render_html(report.load(conn, rec))
    assert "http://" not in page and "https://" not in page
    assert not re.search(r"<(script|link|img|iframe)\b|@import|url\(", page)
    assert "prefers-color-scheme:dark" in page and 'name="viewport"' in page and 'lang="pt-BR"' in page


def test_brazilian_number_formatting(env):
    assert messages.format_brl(123456) == "R$ 1.234,56"
    assert messages.format_pct(12.5) == "12,5%"
    conn, rec = make_rec(env, "1.234,56")
    md = report.render_markdown(report.load(conn, rec))
    assert "R$ 1.234,56" in md and re.search(r"\d+,\d%", md)
    assert not re.search(r"R\$ \d+\.\d{2}\b", md)                      # no US-style decimals


def test_legacy_recommendation_without_snapshot(env):
    conn = db.connect(env)
    rec = conn.execute("INSERT INTO recommendations (run_at, contribution_cents, config_hash) "
                       "VALUES ('2026-01-01T00:00:00', 100, 'h')").lastrowid
    with pytest.raises(report.ReportError):
        report.load(conn, rec)


def test_cli_report_relatorio_and_historico(env, capsys):
    code, out = run_cli(env, "aporte", "1.000,00", "--report", capsys=capsys)
    assert code == 0 and "Relatório gravado" in out and ".md" in out and ".html" in out
    path = re.search(r"^\s+(\S+\.md)$", out, re.M).group(1)
    code, out = run_cli(env, "relatorio", "1", capsys=capsys)
    assert code == 0 and "_2.md" in out
    code, out = run_cli(env, "historico", capsys=capsys)
    assert "R$ 1.000,00" in out and out.splitlines()[0].split()[:2] == ["Id", "Data"]
    code, out = run_cli(env, "historico", "1", capsys=capsys)
    assert code == 0 and messages.REPORT_SECTION_TITLES["summary"] in out
    code, out = run_cli(env, "relatorio", "99", capsys=capsys)
    assert code == 1 and path
