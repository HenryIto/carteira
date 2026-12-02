"""Run extractors over documents in status pending_extraction."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .. import inbox, messages
from . import IndicatorResult, LayoutNotRecognized, PdfPages, find_extractor


@dataclass
class ExtractSummary:
    extracted: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)  # (filename, reason)


def store_indicators(conn: sqlite3.Connection, document, results: list[IndicatorResult]) -> None:
    """Replace the indicators of a document and mark it extracted (one transaction)."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with conn:
        conn.execute("DELETE FROM validation_issues WHERE document_id = ?", (document["id"],))
        conn.execute("DELETE FROM indicators WHERE document_id = ?", (document["id"],))
        conn.executemany(
            "INSERT INTO indicators (asset_id, document_id, reference_month, name, value, unit, "
            "source_page, source_snippet, extracted_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(document["asset_id"], document["id"], document["reference_month"], r.name, r.value,
              r.unit, r.source_page, r.source_snippet, now) for r in results])
        conn.execute("UPDATE documents SET status = 'extracted', reason = NULL WHERE id = ?",
                     (document["id"],))


def _fail(conn: sqlite3.Connection, document, reason: str, summary: ExtractSummary) -> None:
    with conn:
        conn.execute("UPDATE documents SET status = 'extraction_failed', reason = ? WHERE id = ?",
                     (reason, document["id"]))
    summary.failed.append((document["original_filename"], reason))


def run_pending(conn: sqlite3.Connection, data_dir: Path | None = None,
                open_pdf: Callable[[Path], PdfPages] | None = None) -> ExtractSummary:
    data_dir = inbox.DATA_DIR if data_dir is None else data_dir
    open_pdf = open_pdf or PdfPages.from_path
    summary = ExtractSummary()
    for doc in inbox.list_documents(conn, "pending_extraction"):
        extractor = find_extractor(doc)
        if extractor is None:
            _fail(conn, doc, messages.EXTRACT_REASON_NO_EXTRACTOR, summary)
            continue
        try:
            results = extractor.extract(open_pdf(data_dir / doc["stored_path"]))
        except LayoutNotRecognized:
            _fail(conn, doc, messages.EXTRACT_REASON_LAYOUT.format(extractor=extractor.name), summary)
        except Exception as exc:  # unreadable PDF (pymupdf raises several types)
            _fail(conn, doc, messages.INBOX_REASON_UNREADABLE.format(detail=exc), summary)
        else:
            store_indicators(conn, doc, results)
            summary.extracted += 1
    return summary


def latest_indicators(conn: sqlite3.Connection, ticker: str) -> list[sqlite3.Row]:
    """Indicators of the asset's most recent document (by reference month, then id)."""
    return conn.execute(
        "SELECT i.* FROM indicators i JOIN assets a ON a.id = i.asset_id "
        "WHERE a.ticker = ? AND i.document_id = ("
        "  SELECT i2.document_id FROM indicators i2 WHERE i2.asset_id = i.asset_id "
        "  ORDER BY i2.reference_month DESC, i2.document_id DESC LIMIT 1) "
        "ORDER BY i.id", (ticker,)).fetchall()
