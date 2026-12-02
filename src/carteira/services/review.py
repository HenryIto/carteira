"""Manual review of indicators in needs_review (same rules as `carteira review`)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pymupdf

from .. import inbox, messages, validation
from .common import Outcome

PAGE_ZOOM = 1.6                          # ~115 dpi: readable numbers, small PNG


@dataclass(frozen=True)
class ReviewItem:
    id: int
    label: str                           # ticker (or name)
    reference_month: str | None
    name: str                            # indicator key (labels in messages.INDICATOR_LABELS)
    value: float | None
    unit: str | None
    issues: tuple[str, ...]              # pt-BR validation messages
    document_id: int
    document: str | None                 # original file name
    stored_path: str | None              # relative to the data folder
    page: int | None                     # 1-based
    snippet: str | None


def pending(conn: sqlite3.Connection) -> list[ReviewItem]:
    """Indicators waiting for review, oldest first, with issues and source document."""
    rows = validation.list_review(conn)
    if not rows:
        return []
    issues: dict[int, list[str]] = {}
    for v in conn.execute("SELECT v.indicator_id, v.message FROM validation_issues v "
                          "JOIN indicators i ON i.id = v.indicator_id "
                          "WHERE i.validation_status = 'needs_review' ORDER BY v.id"):
        issues.setdefault(v["indicator_id"], []).append(v["message"])
    docs = {d["id"]: d for d in conn.execute("SELECT id, original_filename, stored_path FROM documents")}
    items = []
    for r in rows:
        doc = docs.get(r["document_id"])
        items.append(ReviewItem(r["id"], r["label"], r["reference_month"], r["name"], r["value"], r["unit"],
                                tuple(issues.get(r["id"], ())), r["document_id"],
                                doc["original_filename"] if doc else None, doc["stored_path"] if doc else None,
                                r["source_page"], r["source_snippet"]))
    return items


def approve(conn: sqlite3.Connection, indicator_id: int) -> Outcome:
    try:
        validation.approve(conn, indicator_id)
    except validation.ReviewError as exc:
        return Outcome(False, str(exc))
    return Outcome(True, messages.REVIEW_APPROVED.format(id=indicator_id))


def reject(conn: sqlite3.Connection, indicator_id: int) -> Outcome:
    try:
        validation.reject(conn, indicator_id)
    except validation.ReviewError as exc:
        return Outcome(False, str(exc))
    return Outcome(True, messages.REVIEW_REJECTED.format(id=indicator_id))


def correct(conn: sqlite3.Connection, indicator_id: int, text: str) -> Outcome:
    """Store a corrected value as approved; the first extracted value is kept as `original_value`."""
    try:
        validation.set_value(conn, indicator_id, text)
    except validation.ReviewError as exc:
        return Outcome(False, str(exc))
    row = conn.execute("SELECT value, original_value, unit FROM indicators WHERE id = ?",
                       (indicator_id,)).fetchone()
    return Outcome(True, messages.REVIEW_SET.format(
        id=indicator_id, value=messages.format_indicator(row["value"], row["unit"]),
        original=messages.format_indicator(row["original_value"], row["unit"])))


@lru_cache(maxsize=32)
def _render(path: str, page: int, mtime_ns: int, zoom: float) -> bytes | None:
    with pymupdf.open(path) as doc:
        if doc.needs_pass or not 1 <= page <= doc.page_count:
            return None
        return doc[page - 1].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("png")


def page_image(stored_path: str | None, page: int | None, data_dir: Path | None = None,
               zoom: float = PAGE_ZOOM) -> bytes | None:
    """PNG of one page of a stored PDF (cached per file version), or None if unavailable.

    Only files inside the data folder are read.
    """
    if not stored_path or not page:
        return None
    data_dir = inbox.DATA_DIR if data_dir is None else data_dir
    path = (data_dir / stored_path).resolve()
    if not path.is_relative_to(data_dir.resolve()) or not path.is_file() or path.suffix.lower() != ".pdf":
        return None
    try:
        return _render(str(path), int(page), path.stat().st_mtime_ns, zoom)
    except Exception:  # corrupted file: pymupdf raises several error types
        return None
