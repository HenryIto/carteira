"""Services behind the Dados, Revisão and Análises pages (UI part 2)."""

from datetime import date

import pymupdf
import pytest

from carteira import cli, collectors, db, inbox, validation
from carteira.collectors.common import CollectorResult
from carteira.services import analysis, data_status, documents, identifiers, review, updates
from test_analysis import TODAY, populate

MB = 1024 * 1024


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "d.db")
    yield c
    c.close()


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / "data"
    (d / "inbox").mkdir(parents=True)
    monkeypatch.setattr(inbox, "DATA_DIR", d)
    return d


def pdf_bytes(*pages: str) -> bytes:
    doc = pymupdf.open()
    for text in pages or ("",):
        doc.new_page().insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


# --- updates -------------------------------------------------------------------------
def test_run_update_reports_each_source_and_progress(conn, monkeypatch):
    def ok(c, s):
        return CollectorResult("prices", added=3, warnings=["aviso"])

    def boom(c, s):
        raise RuntimeError("sem rede")

    monkeypatch.setattr(collectors, "COLLECTORS", {"prices": ok, "cvm": boom})
    seen = []
    out = updates.run_update(conn, progress=lambda name, i, n: seen.append((name, i, n)), source_config={})
    assert seen == [("prices", 0, 2), ("cvm", 1, 2)]
    assert [(r.name, r.added, r.ok) for r in out.results] == [("prices", 3, True), ("cvm", 0, False)]
    assert out.results[0].warnings == ("aviso",) and "sem rede" in out.results[1].failures[0]
    assert out.failure_count == 1 and not out.ok
    only = updates.run_update(conn, "prices", source_config={})
    assert only.ok and [r.name for r in only.results] == ["prices"]
    assert updates.run_update(conn, "nope", source_config={}).fatal


# --- data status / identifiers ----------------------------------------------------------------
def test_status_has_last_indicator_month_and_filters(conn):
    db.upsert_asset(conn, "FIIX11", "X", "fii", None)
    db.upsert_asset(conn, "AAAA3", "A", "stock", None)
    conn.execute("INSERT INTO documents (sha256, original_filename, asset_id, status, stored_path, first_seen_at) "
                 "VALUES ('h', 'a.pdf', 1, 'extracted', 'p', 't')")
    for month in ("2025-04", "2025-05"):
        conn.execute("INSERT INTO indicators (asset_id, document_id, reference_month, name, value, extracted_at) "
                     "VALUES (1, 1, ?, ?, 1, 't')", (month, f"n{month}"))
    conn.execute("INSERT INTO prices VALUES (2, ?, 100, 't', 't')", (date.today().isoformat(),))
    conn.commit()
    rows = data_status.status(conn).rows
    by = {r.label: r for r in rows}
    assert by["FIIX11"].last_indicator == "2025-05" and by["AAAA3"].last_indicator is None
    assert [r.label for r in data_status.filter_rows(rows, ["fii"])] == ["FIIX11"]
    assert {r.label for r in data_status.filter_rows(rows, stale_only=True)} == {"FIIX11", "AAAA3"}  # no CVM data
    assert data_status.filter_rows(rows, ["fixed_income"]) == []


def test_missing_ids_and_set_ids_validation(conn, capsys):
    db.upsert_asset(conn, "FIIX11", "X", "fii", None)
    db.upsert_asset(conn, "AAAA3", "A", "stock", None)
    db.upsert_asset(conn, "BBBB4", "B", "stock", None)
    db.upsert_asset(conn, None, "CDB", "fixed_income", None)
    conn.commit()
    db.set_asset_ids(conn, "BBBB4", None, "1234")
    assert [x.ticker for x in identifiers.missing_ids(conn)] == ["FIIX11", "AAAA3"]
    assert not identifiers.set_ids(conn, "FIIX11", None, None).ok
    bad = identifiers.set_ids(conn, "FIIX11", "123", None)
    assert not bad.ok and "CNPJ inválido" in bad.message
    assert "código CVM inválido" in identifiers.set_ids(conn, "AAAA3", None, "abc").message
    assert "não encontrado" in identifiers.set_ids(conn, "ZZZZ3", "00.332.266/0001-31", None).message
    assert identifiers.set_ids(conn, "FIIX11", "00.332.266/0001-31", None).ok
    assert identifiers.set_ids(conn, "AAAA3", None, "009512").ok
    assert identifiers.missing_ids(conn) == []
    assert conn.execute("SELECT cvm_code FROM assets WHERE ticker = 'AAAA3'").fetchone()[0] == "9512"
    # the CLI uses the same service and keeps its output
    assert cli.main(["--db", str(conn.execute("PRAGMA database_list").fetchone()[2]),
                     "set-id", "AAAA3", "--cnpj", "1"]) == 1
    assert capsys.readouterr().out.strip() == "Erro: CNPJ inválido: '1' (são 14 dígitos)"


# --- upload validation ------------------------------------------------------------------------
@pytest.mark.parametrize("name, expected", [
    ("relatorio.pdf", "relatorio.pdf"),
    ("Relatório Maio.PDF", "Relatório Maio.pdf"),
    ("../../etc/passwd.pdf", "passwd.pdf"),
    ("..\\..\\Windows\\evil.pdf", "evil.pdf"),
    ("/abs/path/x.pdf", "x.pdf"),
    ("..pdf", "documento.pdf"),
    ("a;rm -rf *.pdf", "a_rm -rf.pdf"),
    ("CON.pdf", "_CON.pdf"),
    ("evil.exe", None),
    ("x.pdf.exe", None),
    ("semextensao", None),
])
def test_sanitize_filename(name, expected):
    assert documents.sanitize_filename(name) == expected


def test_check_upload_rules():
    good = pdf_bytes("x")
    assert documents.check_upload("a.pdf", good, MB) is None
    assert "%PDF" in documents.check_upload("a.pdf", b"MZ\x90\x00 not a pdf", MB)
    assert "%PDF" in documents.check_upload("a.pdf", b"", MB)
    assert "limite de 1 MB" in documents.check_upload("a.pdf", b"%PDF-" + b"0" * MB, MB)
    assert ".pdf" in documents.check_upload("a.txt", good, MB)


def test_save_upload_never_overwrites_and_stays_in_inbox(tmp_path):
    folder = tmp_path / "inbox"
    first, _ = documents.save_upload(folder, "../r.pdf", b"%PDF-1", MB)
    second, _ = documents.save_upload(folder, "r.pdf", b"%PDF-2", MB)
    assert first == folder / "r.pdf" and second == folder / "r_2.pdf"
    assert first.read_bytes() == b"%PDF-1" and second.read_bytes() == b"%PDF-2"
    assert sorted(p.name for p in tmp_path.rglob("*") if p.is_file()) == ["r.pdf", "r_2.pdf"]
    path, error = documents.save_upload(folder, "x.pdf", b"<html>", MB)
    assert path is None and error and not (folder / "x.pdf").exists()


def test_upload_and_process_reports_each_file(conn, data_dir):
    db.upsert_asset(conn, "XPTO11", "Fundo XPTO", "fii", None)
    conn.commit()
    report = pdf_bytes("Relatório Gerencial XPTO11 maio de 2025")
    results = documents.upload_and_process(conn, [
        ("xpto.pdf", report), ("outro.pdf", pdf_bytes("nada aqui")), ("falso.pdf", b"MZ"),
        ("grande.pdf", b"%PDF-" + b"0" * MB), ("copia.pdf", report)], max_bytes=MB)
    by = {r.name: r for r in results}
    assert by["falso.pdf"].result == "rejected" and by["grande.pdf"].result == "rejected"
    assert {by["xpto.pdf"].result, by["copia.pdf"].result} == {"identified", "duplicate"}  # same content
    assert next(r for r in results if r.result == "identified").ticker == "XPTO11"
    assert by["outro.pdf"].result == "needs_review" and "nenhum ativo" in by["outro.pdf"].detail
    assert not (data_dir / "inbox" / "falso.pdf").exists() and list((data_dir / "inbox").iterdir()) == []
    assert documents.process_inbox(conn) == []
    assert [d.status for d in documents.list_documents(conn, "needs_review")] == ["needs_review"]


# --- manual assignment / extraction -----------------------------------------------------------
def test_assign_asset_moves_file_and_sets_pending(conn, data_dir):
    db.upsert_asset(conn, "XPTO11", "Fundo XPTO", "fii", None)
    conn.commit()
    documents.upload_and_process(conn, [("maio.pdf", pdf_bytes("sem ticker, maio de 2025"))])
    doc = documents.list_documents(conn, "needs_review")[0]
    assert doc.reference_month == "2025-05"
    out = documents.assign_asset(conn, doc.id, 1)
    assert out.ok and "XPTO11" in out.message
    moved = documents.list_documents(conn)[0]
    assert moved.status == "pending_extraction" and moved.ticker == "XPTO11" and moved.reason is None
    assert moved.stored_path == "processed/XPTO11/2025-05.pdf" and (data_dir / moved.stored_path).is_file()
    assert not (data_dir / doc.stored_path).exists()
    again = documents.assign_asset(conn, doc.id, 1)
    assert not again.ok and "não está em revisão" in again.message
    assert not documents.assign_asset(conn, 99, 1).ok
    ext = documents.run_extraction(conn)
    assert ext.extracted == 0 and ext.failed and "nenhum extrator" in ext.failed[0][1]
    assert documents.list_documents(conn)[0].status == "extraction_failed"


def test_assign_asset_requires_known_asset_and_file(conn, data_dir):
    documents.upload_and_process(conn, [("a.pdf", pdf_bytes("nada"))])
    doc = documents.list_documents(conn)[0]
    assert "Ativo não encontrado" in documents.assign_asset(conn, doc.id, 42).message
    db.upsert_asset(conn, "XPTO11", "X", "fii", None)
    conn.commit()
    (data_dir / doc.stored_path).unlink()
    assert "não encontrado" in documents.assign_asset(conn, doc.id, 1).message


# --- review -----------------------------------------------------------------------------------
@pytest.fixture
def review_db(conn, data_dir):
    db.upsert_asset(conn, "GGRC11", "GGR", "fii", None)
    path = data_dir / "processed" / "GGRC11" / "2025-05.pdf"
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
    return conn


def test_review_pending_items(review_db):
    items = review.pending(review_db)
    assert [i.name for i in items] == ["vacancy_financial", "delinquency"]
    vac = items[0]
    assert vac.label == "GGRC11" and vac.reference_month == "2025-05" and vac.value == 150.0
    assert vac.document == "ggrc.pdf" and vac.page == 2 and "150%" in vac.snippet
    assert len(vac.issues) == 1 and "fora da faixa" in vac.issues[0]


def test_review_actions_follow_cli_rules(review_db):
    vac, deli = review.pending(review_db)
    assert not review.approve(review_db, deli.id).ok                  # no value: approve refused
    bad = review.correct(review_db, vac.id, "abc")
    assert not bad.ok and "Valor inválido" in bad.message
    out = review.correct(review_db, vac.id, "12,5")
    assert out.ok and "12,50%" in out.message and "150,00%" in out.message
    row = review_db.execute("SELECT value, original_value, validation_status FROM indicators WHERE id = ?",
                            (vac.id,)).fetchone()
    assert tuple(row) == (12.5, 150.0, "approved")
    assert review.correct(review_db, vac.id, "13").ok                 # audit keeps the first extracted value
    assert review_db.execute("SELECT original_value FROM indicators WHERE id = ?", (vac.id,)).fetchone()[0] == 150.0
    assert review.reject(review_db, deli.id).ok
    assert review.pending(review_db) == []
    assert not review.reject(review_db, 999).ok


def test_page_image_renders_and_caches(review_db, data_dir):
    review._render.cache_clear()
    png = review.page_image("processed/GGRC11/2025-05.pdf", 2)
    assert png and png.startswith(b"\x89PNG")
    assert review.page_image("processed/GGRC11/2025-05.pdf", 2) == png
    assert review._render.cache_info().hits == 1
    assert review.page_image("processed/GGRC11/2025-05.pdf", 3) is None         # page out of range
    assert review.page_image("processed/GGRC11/missing.pdf", 1) is None
    assert review.page_image(None, 1) is None
    outside = data_dir.parent / "secret.pdf"
    outside.write_bytes(pdf_bytes("x"))
    assert review.page_image("../secret.pdf", 1) is None                         # never outside data/
    (data_dir / "broken.pdf").write_bytes(b"%PDF-broken")
    assert review.page_image("broken.pdf", 1) is None


# --- analysis ---------------------------------------------------------------------------------
@pytest.fixture
def analysis_db(conn):
    db.upsert_asset(conn, "FIIX11", "Fundo X", "fii", "Logistica")
    db.upsert_asset(conn, "FIIY11", "Fundo Y", "fii", "Bancos")
    db.upsert_asset(conn, "FUND1", "Fundo multi", "fund", None)
    db.upsert_asset(conn, "AAAA3", "A", "stock", None)
    cdb = db.upsert_asset(conn, None, "CDB Banco X", "fixed_income", None)
    db.upsert_position(conn, cdb, 1, 100000, "2025-06-01", issuer="Banco X", index_type="CDI", rate=110,
                       maturity_date="2027-06-01", invested_amount=100000)
    conn.commit()
    populate(conn)
    return conn


def test_rankings_before_and_after_runs(analysis_db):
    before = {c.asset_class: c for c in analysis.rankings(analysis_db)}
    assert list(before) == ["stock", "fii", "fixed_income", "fund"]
    assert before["fund"].rows[0].status == "unsupported_class"
    assert all(r.status == "not_analyzed" for r in before["fii"].rows)
    out = analysis.run_all(analysis_db, today=TODAY)
    assert out.ok and set(out.runs) == {"stock", "fii", "fixed_income"} and out.scored == 4
    ranks = {c.asset_class: c for c in analysis.rankings(analysis_db)}
    fii = ranks["fii"].rows
    assert fii[0].label == "FIIX11" and fii[0].rated and fii[0].score is not None and fii[0].coverage > 0.9
    assert fii[1].label == "FIIY11" and not fii[1].rated and fii[1].score is None
    assert fii[1].status in ("no_criteria_set", "unsupported_sector")
    assert ranks["stock"].rows[0].status in ("not_rated", "no_criteria_set")


def test_explain_has_sources_alerts_and_history(analysis_db):
    assert analysis.explain(analysis_db, 1) is None                   # never analyzed
    analysis.run_all(analysis_db, today=TODAY)
    analysis.run_all(analysis_db, today=TODAY)
    ex = analysis.explain(analysis_db, 1)
    assert ex.label == "FIIX11" and ex.status == "rated" and ex.criteria_set
    crit = {c.input_name: c for c in ex.criteria}
    assert crit["pvp"].document == "FIIX11-2025-06.pdf" and crit["pvp"].page == 7 and "preço" in crit["pvp"].note
    assert [p.run_id for p in ex.history] == sorted(p.run_id for p in ex.history) and len(ex.history) == 2
    assert all(p.score == ex.score for p in ex.history)


def test_fixed_income_fields_validation(analysis_db):
    [fi] = analysis.fixed_income_positions(analysis_db)
    assert fi.name == "CDB Banco X" and fi.credit_rating is None and fi.fgc_covered is None
    assert not analysis.set_fixed_income(analysis_db, fi.asset_id).ok                         # nothing to change
    bad = analysis.set_fixed_income(analysis_db, fi.asset_id, rating="XYZ")
    assert not bad.ok and "AAA" in bad.message
    assert not analysis.set_fixed_income(analysis_db, fi.asset_id, liquidity="weekly").ok
    assert not analysis.set_fixed_income(analysis_db, 1, rating="AAA").ok                      # not fixed income
    assert analysis.set_fixed_income(analysis_db, fi.asset_id, rating=" brAA+ ", fgc_covered=True,
                                     liquidity="daily").ok
    [fi] = analysis.fixed_income_positions(analysis_db)
    assert (fi.credit_rating, fi.fgc_covered, fi.liquidity) == ("brAA+", True, "daily")
    assert analysis.set_fixed_income(analysis_db, fi.asset_id, fgc_covered=False).ok
    assert analysis.fixed_income_positions(analysis_db)[0].credit_rating == "brAA+"           # others unchanged
