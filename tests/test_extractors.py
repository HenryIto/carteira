"""Extractor tests run against text fixtures of real reports (never the PDFs)."""

import sqlite3
from pathlib import Path

import pytest

from carteira import cli, db
from carteira.extractors import (FII_INDICATORS, REGISTRY, LayoutNotRecognized, PdfPages,
                                 find_extractor)
from carteira.extractors import runner
from carteira.extractors.zagros import ZagrosExtractor

FIXTURES = Path(__file__).parent / "fixtures"

# One real report per month available. Add (file, expected values, expected pages) per new month.
ZAGROS_MONTHS = {
    "2025-05": ("zagros_ggrc11_2025-05.txt",
                {"dividend_per_share": (0.10, 4), "nav_per_share": (11.23, 4),
                 "property_count": (33, 3), "wale_years": (5.53, 4)}),
    "2025-06": ("zagros_ggrc11_2025-06.txt",
                {"dividend_per_share": (0.105, 4), "nav_per_share": (11.18, 4),
                 "property_count": (33, 3), "wale_years": (5.89, 4)}),
    "2025-07": ("zagros_ggrc11_2025-07.txt",
                {"dividend_per_share": (0.10, 4), "nav_per_share": (11.05, 4),
                 "property_count": (33, 3), "wale_years": (5.92, 4)}),
    # 2026 layout: page 3 prints the value before the label.
    "2026-07": ("zagros_ggrc11_2026-07.txt",
                {"dividend_per_share": (0.10, 4), "nav_per_share": (11.09, 4),
                 "property_count": (42, 3), "wale_years": (4.47, 3)}),
    "2026-08": ("zagros_ggrc11_2026-08.txt",
                {"dividend_per_share": (0.10, 4), "nav_per_share": (10.92, 4),
                 "property_count": (42, 3), "wale_years": (4.47, 3)}),
    # 2026-09: the NAV label is footnoted to an earlier base date (31/08/2026), so it is not taken.
    "2026-09": ("zagros_ggrc11_2026-09.txt",
                {"dividend_per_share": (0.10, 4), "nav_per_share": (None, None),
                 "property_count": (42, 3), "wale_years": (4.47, 3)}),
    "2026-10": ("zagros_ggrc11_2026-10.txt",
                {"dividend_per_share": (0.10, 4), "nav_per_share": (11.33, 4),
                 "property_count": (42, 3), "wale_years": (4.47, 3)}),
}
NOT_PUBLISHED = {"vacancy_financial", "vacancy_physical", "delinquency", "leverage"}


def load(name: str) -> PdfPages:
    return PdfPages.from_marked_text((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("month", ZAGROS_MONTHS)
def test_zagros_values_pages_and_snippets(month):
    fixture, expected = ZAGROS_MONTHS[month]
    results = {r.name: r for r in ZagrosExtractor().extract(load(fixture))}
    assert set(results) == set(FII_INDICATORS)
    for name, (value, page) in expected.items():
        r = results[name]
        assert str(r.unit) == FII_INDICATORS[name]
        if value is None:
            assert (r.value, r.source_page, r.source_snippet) == (None, None, None)
            continue
        assert r.value == pytest.approx(value)
        assert r.source_page == page
        assert r.source_snippet
    assert results["dividend_per_share"].source_snippet.startswith("DIVIDENDO ")
    if month == "2025-05":
        assert results["dividend_per_share"].source_snippet == "DIVIDENDO MAI/25 R$ 0,10"


def test_footnote_number_is_not_read_as_wault():
    """'Cabreúva. 2WAULT é a média...' (footnote) must not give 2 years."""
    pdf = PdfPages({3: "terreno de Cabreúva. 2WAULT é a média ponderada dos vencimentos.\n"
                       "DIVIDENDO OUT/26\nR$ 0,10"})
    results = {r.name: r for r in ZagrosExtractor().extract(pdf)}
    assert results["wale_years"].value is None


def test_area_line_is_not_read_as_property_count():
    """2025 text '+605 mil m2 / ativos imobiliários' must not give 2 properties via the 2026 rule."""
    pdf = PdfPages({3: "+605 mil m2\nATIVOS IMOBILIÁRIOS\nDIVIDENDO OUT/26\nR$ 0,10"})
    results = {r.name: r for r in ZagrosExtractor().extract(pdf)}
    assert results["property_count"].value is None


@pytest.mark.parametrize("month", ZAGROS_MONTHS)
def test_missing_indicators_are_null_without_source(month):
    results = {r.name: r for r in ZagrosExtractor().extract(load(ZAGROS_MONTHS[month][0]))}
    for name in NOT_PUBLISHED:
        r = results[name]
        assert (r.value, r.source_page, r.source_snippet) == (None, None, None)
        assert r.unit == FII_INDICATORS[name]


def test_partial_page_gives_null_not_a_guess():
    pdf = PdfPages({4: "VALOR PATRIMONIAL DA COTA\nR$ 11,23\nWAULT2\nsem dados"})
    results = {r.name: r for r in ZagrosExtractor().extract(pdf)}
    assert results["nav_per_share"].value == pytest.approx(11.23)
    assert results["wale_years"].value is None
    assert results["dividend_per_share"].value is None


def test_unrecognized_layout_raises():
    with pytest.raises(LayoutNotRecognized):
        ZagrosExtractor().extract(PdfPages({1: "outro relatório qualquer"}))


def test_registry_matches_by_manager_or_ticker():
    assert isinstance(REGISTRY[0], ZagrosExtractor)
    assert find_extractor({"manager": "Zagros Capital", "ticker": "XXXX11"}).name == "zagros"
    assert find_extractor({"manager": None, "ticker": "GGRC11"}).name == "zagros"
    assert find_extractor({"manager": "Kinea", "ticker": "KNRI11"}) is None


# --- database / CLI ----------------------------------------------------------
@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.upsert_asset(c, "GGRC11", "GGR Covepi", "fii", None)
    db.upsert_asset(c, "KNRI11", "Kinea Renda", "fii", None)
    c.commit()
    yield c
    c.close()


def add_doc(conn, ticker, month, status="pending_extraction"):
    asset = conn.execute("SELECT id FROM assets WHERE ticker = ?", (ticker,)).fetchone()["id"]
    with conn:
        conn.execute(
            "INSERT INTO documents (sha256, original_filename, asset_id, reference_month, status, "
            "stored_path, first_seen_at) VALUES (?, ?, ?, ?, ?, ?, 'now')",
            (f"{ticker}{month}", f"{ticker}-{month}.pdf", asset, month, status, f"processed/{ticker}/{month}.pdf"))


def fake_open(path):
    return load("zagros_ggrc11_2025-05.txt")


def test_run_pending_stores_indicators_including_nulls(conn, tmp_path):
    add_doc(conn, "GGRC11", "2025-05")
    summary = runner.run_pending(conn, tmp_path, open_pdf=fake_open)
    assert summary.extracted == 1 and not summary.failed
    assert conn.execute("SELECT status FROM documents").fetchone()["status"] == "extracted"
    rows = {r["name"]: r for r in conn.execute("SELECT * FROM indicators")}
    assert set(rows) == set(FII_INDICATORS)
    assert rows["nav_per_share"]["value"] == pytest.approx(11.23)
    assert rows["nav_per_share"]["source_page"] == 4 and rows["nav_per_share"]["source_snippet"]
    assert rows["leverage"]["value"] is None


def test_rerun_does_not_duplicate_and_unique_constraint(conn, tmp_path):
    add_doc(conn, "GGRC11", "2025-05")
    runner.run_pending(conn, tmp_path, open_pdf=fake_open)
    doc = conn.execute("SELECT * FROM documents").fetchone()
    runner.store_indicators(conn, doc, ZagrosExtractor().extract(fake_open(None)))
    assert conn.execute("SELECT COUNT(*) FROM indicators").fetchone()[0] == len(FII_INDICATORS)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO indicators (asset_id, document_id, name, extracted_at) "
                     "VALUES (1, ?, 'nav_per_share', 'x')", (doc["id"],))


def test_no_extractor_and_bad_layout_fail_with_reason(conn, tmp_path):
    add_doc(conn, "KNRI11", "2025-05")
    add_doc(conn, "GGRC11", "2025-06")
    summary = runner.run_pending(conn, tmp_path, open_pdf=lambda p: PdfPages({1: "layout novo"}))
    assert summary.extracted == 0 and len(summary.failed) == 2
    rows = conn.execute("SELECT status, reason FROM documents ORDER BY id").fetchall()
    assert all(r["status"] == "extraction_failed" and r["reason"] for r in rows)
    assert "extrator" in rows[0]["reason"] and "layout" in rows[1]["reason"]
    assert conn.execute("SELECT COUNT(*) FROM indicators").fetchone()[0] == 0


def test_cli_extract_and_indicators_in_portuguese(conn, tmp_path, monkeypatch, capsys):
    add_doc(conn, "GGRC11", "2025-05")
    monkeypatch.setattr(runner.inbox, "DATA_DIR", tmp_path)
    monkeypatch.setattr(runner.PdfPages, "from_path", staticmethod(fake_open))
    assert cli.main(["--db", str(tmp_path / "t.db"), "extract"]) == 0
    assert "1 extraído(s), 0 com falha" in capsys.readouterr().out
    assert cli.main(["--db", str(tmp_path / "t.db"), "indicators", "GGRC11"]) == 0
    out = capsys.readouterr().out
    assert "Valor patrimonial por cota" in out and "R$ 11,23" in out
    assert "5,53 anos" in out and "não encontrado" in out
    assert cli.main(["--db", str(tmp_path / "t.db"), "indicators", "KNRI11"]) == 0
    assert "Nenhum indicador" in capsys.readouterr().out


def test_migration_keeps_documents_and_allows_new_statuses(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(
        "CREATE TABLE documents (id INTEGER PRIMARY KEY, sha256 TEXT NOT NULL, "
        "original_filename TEXT NOT NULL, asset_id INTEGER, manager TEXT, doc_type TEXT, "
        "reference_month TEXT, status TEXT NOT NULL CHECK (status IN "
        "('pending_extraction', 'needs_review', 'duplicate')), reason TEXT, "
        "stored_path TEXT NOT NULL, first_seen_at TEXT NOT NULL);"
        "INSERT INTO documents VALUES (7, 'h', 'a.pdf', NULL, 'Kinea', NULL, '2025-05', "
        "'pending_extraction', NULL, 'processed/x/a.pdf', 't');")
    old.commit()
    old.close()
    conn = db.connect(path)
    row = conn.execute("SELECT * FROM documents").fetchone()
    assert (row["id"], row["manager"], row["status"]) == (7, "Kinea", "pending_extraction")
    conn.execute("UPDATE documents SET status = 'extracted'")
    conn.execute("UPDATE documents SET status = 'extraction_failed'")
    assert conn.execute("SELECT COUNT(*) FROM indicators").fetchone()[0] == 0
    db.connect(path).close()  # second connect: no rebuild, no error
    conn.close()
