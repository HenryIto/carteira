"""Inbox tests: tiny PDFs generated with pymupdf; never real documents."""

import pymupdf
import pytest

from carteira import cli, db, inbox

CNPJ = "00.332.266/0001-31"


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.upsert_asset(c, "XPTO11", "Fundo XPTO", "fii", None)
    db.upsert_asset(c, "ABCD11", "Fundo ABCD", "fii", None)
    db.upsert_asset(c, "CNPJ11", "Fundo por CNPJ", "fii", None)
    c.commit()
    db.set_asset_ids(c, "CNPJ11", CNPJ, None)
    yield c
    c.close()


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / "data"
    (d / "inbox").mkdir(parents=True)
    monkeypatch.setattr(inbox, "DATA_DIR", d)
    return d


@pytest.fixture
def rules():
    return inbox.load_detection()


def make_pdf(path, *pages):
    doc = pymupdf.open()
    for text in pages or ("",):
        doc.new_page().insert_text((72, 72), text)
    doc.save(path)
    doc.close()


def drop(data_dir, name, *pages):
    make_pdf(data_dir / "inbox" / name, *pages)
    return data_dir / "inbox" / name


def docs(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM documents ORDER BY id")]


# --- detection ---------------------------------------------------------------
def test_reference_month_rules(rules):
    f = inbox.detect_reference_month
    assert f("Relatório Gerencial - Outubro de 2026", rules) == "2026-10"
    assert f("Março/2025", rules) == "2025-03"
    assert f("competência 09/2026", rules) == "2026-09"
    assert f("2026-02", rules) == "2026-02"
    assert f("data 31/12/2025 apenas", rules) is None  # a full date is not a month reference
    assert f("sem data", rules) is None


def test_manager_and_doc_type(rules):
    text = "Kinea Investimentos - Relatório Gerencial"
    assert inbox.detect_manager(text, rules) == "Kinea"
    assert inbox.detect_doc_type(text, rules) == "management_report"
    assert inbox.detect_manager("texto qualquer", rules) is None


# --- processing --------------------------------------------------------------
def test_identified_asset_is_filed_by_month(conn, data_dir, rules):
    drop(data_dir, "rel.pdf", "XPTO11 Relatório Gerencial Outubro de 2026 Kinea")
    summary = inbox.process_inbox(conn, rules=rules)
    assert (summary.identified, summary.needs_review, summary.duplicates) == (1, 0, 0)
    assert (data_dir / "processed" / "XPTO11" / "2026-10.pdf").is_file()
    assert not (data_dir / "inbox" / "rel.pdf").exists()
    [d] = docs(conn)
    assert d["status"] == "pending_extraction" and d["reference_month"] == "2026-10"
    assert d["manager"] == "Kinea" and d["doc_type"] == "management_report"
    assert d["original_filename"] == "rel.pdf" and len(d["sha256"]) == 64
    assert d["stored_path"] == "processed/XPTO11/2026-10.pdf"
    assert d["asset_id"] == conn.execute("SELECT id FROM assets WHERE ticker='XPTO11'").fetchone()[0]


def test_keeps_original_name_without_month_and_matches_by_cnpj(conn, data_dir, rules):
    drop(data_dir, "informe.pdf", f"Fundo CNPJ {CNPJ}")
    inbox.process_inbox(conn, rules=rules)
    assert (data_dir / "processed" / "CNPJ11" / "informe.pdf").is_file()
    [d] = docs(conn)
    assert d["reference_month"] is None and d["manager"] is None


def test_only_first_two_pages_are_read(conn, data_dir, rules):
    drop(data_dir, "late.pdf", "nada", "nada", "XPTO11 aparece só na página 3")
    inbox.process_inbox(conn, rules=rules)
    assert docs(conn)[0]["status"] == "needs_review"


def test_no_match_goes_to_review_with_reason(conn, data_dir, rules):
    drop(data_dir, "x.pdf", "documento sem ativo conhecido ZZZZ11")
    summary = inbox.process_inbox(conn, rules=rules)
    assert summary.needs_review == 1
    assert (data_dir / "needs_review" / "x.pdf").is_file()
    [d] = docs(conn)
    assert d["status"] == "needs_review" and d["asset_id"] is None and "nenhum ativo" in d["reason"]


def test_multiple_matches_go_to_review(conn, data_dir, rules):
    drop(data_dir, "m.pdf", "XPTO11 e ABCD11 no mesmo documento")
    inbox.process_inbox(conn, rules=rules)
    [d] = docs(conn)
    assert d["status"] == "needs_review" and "XPTO11" in d["reason"] and "ABCD11" in d["reason"]
    assert (data_dir / "needs_review" / "m.pdf").is_file()


def test_ticker_must_be_a_whole_word(conn, data_dir, rules):
    drop(data_dir, "w.pdf", "XPTO111 e AXPTO11 não são o ativo")
    inbox.process_inbox(conn, rules=rules)
    assert docs(conn)[0]["status"] == "needs_review"


def test_duplicate_is_moved_and_marked(conn, data_dir, rules):
    drop(data_dir, "a.pdf", "XPTO11 Outubro 2026")
    inbox.process_inbox(conn, rules=rules)
    original = data_dir / "processed" / "XPTO11" / "2026-10.pdf"
    (data_dir / "inbox" / "copy.pdf").write_bytes(original.read_bytes())  # identical bytes -> same hash
    summary = inbox.process_inbox(conn, rules=rules)
    assert summary.duplicates == 1 and summary.identified == 0
    assert (data_dir / "processed" / "duplicates" / "copy.pdf").is_file()
    assert [d["status"] for d in docs(conn)] == ["pending_extraction", "duplicate"]
    assert (data_dir / "processed" / "XPTO11" / "2026-10.pdf").is_file()  # original untouched


def test_corrupted_pdf_goes_to_review(conn, data_dir, rules):
    (data_dir / "inbox" / "bad.pdf").write_bytes(b"this is not a pdf")
    summary = inbox.process_inbox(conn, rules=rules)
    assert summary.needs_review == 1
    assert (data_dir / "needs_review" / "bad.pdf").read_bytes() == b"this is not a pdf"
    assert "corrompido" in docs(conn)[0]["reason"]


def test_name_collision_never_overwrites(conn, data_dir, rules):
    drop(data_dir, "a.pdf", "XPTO11 Outubro 2026 versão A")
    inbox.process_inbox(conn, rules=rules)
    drop(data_dir, "b.pdf", "XPTO11 Outubro 2026 versão B")  # different content, same target name
    inbox.process_inbox(conn, rules=rules)
    folder = data_dir / "processed" / "XPTO11"
    assert sorted(p.name for p in folder.iterdir()) == ["2026-10.pdf", "2026-10_2.pdf"]
    assert {d["stored_path"] for d in docs(conn)} == {
        "processed/XPTO11/2026-10.pdf", "processed/XPTO11/2026-10_2.pdf"}


def test_idempotent_and_ignores_non_pdf(conn, data_dir, rules):
    drop(data_dir, "a.pdf", "XPTO11 Outubro 2026")
    (data_dir / "inbox" / "notes.txt").write_text("hi")
    first = inbox.process_inbox(conn, rules=rules)
    second = inbox.process_inbox(conn, rules=rules)
    assert first.total == 1 and second.total == 0
    assert len(docs(conn)) == 1
    assert (data_dir / "inbox" / "notes.txt").exists()


def test_locked_file_is_skipped_not_lost(conn, data_dir, rules, monkeypatch):
    drop(data_dir, "a.pdf", "XPTO11 Outubro 2026")

    def locked(path):
        raise PermissionError("em uso")

    monkeypatch.setattr(inbox, "sha256_of", locked)
    summary = inbox.process_inbox(conn, rules=rules)
    assert summary.skipped == ["a.pdf"] and (data_dir / "inbox" / "a.pdf").exists()
    assert docs(conn) == []


# --- CLI ---------------------------------------------------------------------
def test_cli_inbox_and_documents(conn, data_dir, capsys):
    drop(data_dir, "a.pdf", "XPTO11 Outubro 2026")
    drop(data_dir, "b.pdf", "nada conhecido")
    assert cli.cmd_inbox(None, conn) == 0
    out = capsys.readouterr().out
    assert "2 arquivo(s) processado(s): 1 identificado(s), 1 para revisão, 0 duplicado(s)." in out

    args = cli.build_parser().parse_args(["documents"])
    cli.cmd_documents(args, conn)
    out = capsys.readouterr().out
    assert "XPTO11" in out and "pendente de extração" in out and "revisão necessária" in out

    args = cli.build_parser().parse_args(["documents", "--status", "needs_review"])
    cli.cmd_documents(args, conn)
    out = capsys.readouterr().out
    assert "b.pdf" in out and "a.pdf" not in out

    cli.cmd_inbox(None, conn)
    assert "Nenhum PDF" in capsys.readouterr().out


def test_cli_watch_polls_until_ctrl_c(conn, data_dir, capsys):
    drop(data_dir, "a.pdf", "XPTO11 Outubro 2026")
    sleeps = []

    def fake_sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 2:
            raise KeyboardInterrupt

    assert cli.cmd_watch(None, conn, sleep=fake_sleep) == 0
    out = capsys.readouterr().out
    assert sleeps == [30, 30] and "1 arquivo(s) processado(s)" in out and "encerrado" in out


def test_poll_seconds_configurable(tmp_path):
    cfg = tmp_path / "c.json"
    assert db.get_poll_seconds(cfg) == 30
    cfg.write_text('{"inbox_poll_seconds": 5}')
    assert db.get_poll_seconds(cfg) == 5


def test_migration_creates_documents_table(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript("CREATE TABLE assets (id INTEGER PRIMARY KEY, ticker TEXT UNIQUE, name TEXT NOT NULL,"
                      " asset_class TEXT NOT NULL, sector TEXT);"
                      "INSERT INTO assets (ticker, name, asset_class) VALUES ('AAAA3','A','stock');")
    old.commit()
    old.close()
    c = db.connect(path)
    assert c.execute("SELECT COUNT(*) FROM assets").fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0
    c.close()
