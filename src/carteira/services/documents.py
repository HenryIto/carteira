"""PDF documents: safe upload into the inbox, inbox processing, manual asset assignment, extraction."""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .. import db, inbox, messages, validation
from ..extractors import runner
from .common import Outcome


def upload_max_bytes() -> int:
    """Configured maximum size of one uploaded PDF."""
    return db.get_upload_max_bytes()

PDF_MAGIC = b"%PDF-"
MAX_STEM = 100
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                    *(f"LPT{i}" for i in range(1, 10))}
STATUSES = tuple(messages.DOC_STATUS_LABELS)


def _data_dir(data_dir: Path | None) -> Path:
    return inbox.DATA_DIR if data_dir is None else data_dir


def _inside(path: Path, folder: Path) -> bool:
    return path.resolve().is_relative_to(folder.resolve())


# --- upload ------------------------------------------------------------------
def sanitize_filename(name: str) -> str | None:
    """Plain file name ending in '.pdf' (no folders, no odd characters), or None if not a .pdf name."""
    base = re.split(r"[\\/]", unicodedata.normalize("NFKC", name or ""))[-1]
    stem, dot, ext = base.rpartition(".")
    if not dot or ext.lower() != "pdf":
        return None
    stem = re.sub(r"[^\w\- ]", "_", stem, flags=re.UNICODE).strip(" ._-")[:MAX_STEM].strip(" ._-")
    if not stem:
        stem = "documento"
    if stem.upper() in WINDOWS_RESERVED:
        stem = f"_{stem}"
    return f"{stem}.pdf"


def check_upload(name: str, data: bytes, max_bytes: int) -> str | None:
    """pt-BR reason why an upload is refused, or None when it is acceptable."""
    if sanitize_filename(name) is None:
        return messages.UI_UPLOAD_NOT_PDF_NAME
    if len(data) > max_bytes:
        return messages.UI_UPLOAD_TOO_BIG.format(limit=max_bytes // (1024 * 1024))
    if not data.startswith(PDF_MAGIC):
        return messages.UI_UPLOAD_BAD_MAGIC
    return None


def save_upload(inbox_dir: Path, name: str, data: bytes, max_bytes: int) -> tuple[Path | None, str | None]:
    """Write one validated PDF into the inbox under a new name (never overwrites). -> (path, error)."""
    error = check_upload(name, data, max_bytes)
    if error:
        return None, error
    inbox_dir.mkdir(parents=True, exist_ok=True)
    clean = sanitize_filename(name)
    stem, suffix = clean[:-4], clean[-4:]
    target, n = inbox_dir / clean, 1
    while True:
        if not _inside(target, inbox_dir) or target.resolve().parent != inbox_dir.resolve():
            return None, messages.UI_UPLOAD_NOT_PDF_NAME
        try:
            with open(target, "xb") as fh:   # exclusive create: an existing file is never replaced
                fh.write(data)
            return target, None
        except FileExistsError:
            n += 1
            target = inbox_dir / f"{stem}_{n}{suffix}"


@dataclass(frozen=True)
class FileResult:
    name: str                            # name as sent (or as found in the inbox)
    result: str                          # rejected | identified | needs_review | duplicate | skipped
    saved_as: str | None = None
    ticker: str | None = None
    detail: str | None = None            # pt-BR reason (rejection / needs review / skipped)


def _process(conn: sqlite3.Connection, data_dir: Path, rules: dict | None) -> list[FileResult]:
    """Run the inbox once and describe each file it handled."""
    before = conn.execute("SELECT COALESCE(MAX(id), 0) FROM documents").fetchone()[0]
    summary = inbox.process_inbox(conn, data_dir, rules)
    results = []
    for d in conn.execute("SELECT d.*, a.ticker FROM documents d LEFT JOIN assets a ON a.id = d.asset_id "
                          "WHERE d.id > ? ORDER BY d.id", (before,)):
        kind = {"pending_extraction": "identified"}.get(d["status"], d["status"])
        results.append(FileResult(d["original_filename"], kind, d["original_filename"], d["ticker"], d["reason"]))
    results += [FileResult(name, "skipped", name, detail=messages.UI_UPLOAD_SKIPPED) for name in summary.skipped]
    return results


def process_inbox(conn: sqlite3.Connection, data_dir: Path | None = None,
                  rules: dict | None = None) -> list[FileResult]:
    """Process whatever is in data/inbox (same as `carteira inbox`), one result per file."""
    return _process(conn, _data_dir(data_dir), rules)


def upload_and_process(conn: sqlite3.Connection, files: list[tuple[str, bytes]], data_dir: Path | None = None,
                       max_bytes: int | None = None, rules: dict | None = None) -> list[FileResult]:
    """Save the uploaded PDFs into data/inbox (refusing unsafe ones), then process the inbox.

    Only files named *.pdf whose content starts with %PDF- and that fit the size limit are written.
    Nothing is opened or executed here; the inbox reads the PDFs' text with pymupdf as usual.
    """
    data_dir = _data_dir(data_dir)
    max_bytes = db.get_upload_max_bytes() if max_bytes is None else max_bytes
    rejected, saved = [], {}
    for name, data in files:
        path, error = save_upload(data_dir / "inbox", name, data, max_bytes)
        if error:
            rejected.append(FileResult(name, "rejected", detail=error))
        else:
            saved[path.name] = name
    processed = [FileResult(saved.get(r.name, r.name), r.result, r.saved_as, r.ticker, r.detail)
                 for r in _process(conn, data_dir, rules)] if saved else []
    return rejected + processed


# --- documents list / manual assignment / extraction ------------------------------
@dataclass(frozen=True)
class DocumentRow:
    id: int
    filename: str
    ticker: str | None
    reference_month: str | None
    status: str
    reason: str | None
    stored_path: str
    first_seen_at: str


def list_documents(conn: sqlite3.Connection, status: str | None = None) -> list[DocumentRow]:
    return [DocumentRow(d["id"], d["original_filename"], d["ticker"], d["reference_month"], d["status"],
                        d["reason"], d["stored_path"], d["first_seen_at"])
            for d in inbox.list_documents(conn, status)]


@dataclass(frozen=True)
class AssetChoice:
    asset_id: int
    label: str
    asset_class: str


def asset_choices(conn: sqlite3.Connection) -> list[AssetChoice]:
    """Assets a document can be assigned to (those with a ticker: files go to processed/<TICKER>/)."""
    return [AssetChoice(r["id"], r["ticker"], r["asset_class"]) for r in conn.execute(
        "SELECT id, ticker, asset_class FROM assets WHERE ticker IS NOT NULL ORDER BY asset_class, ticker")]


def assign_asset(conn: sqlite3.Connection, document_id: int, asset_id: int,
                 data_dir: Path | None = None) -> Outcome:
    """Manually file a needs_review document under an asset.

    Moves the PDF to data/processed/<TICKER>/ (never overwriting) and sets status pending_extraction.
    """
    data_dir = _data_dir(data_dir)
    doc = conn.execute("SELECT * FROM documents WHERE id = ?", (document_id,)).fetchone()
    if doc is None:
        return Outcome(False, messages.UI_ASSIGN_DOC_NOT_FOUND.format(id=document_id))
    if doc["status"] != "needs_review":
        return Outcome(False, messages.UI_ASSIGN_NOT_REVIEW.format(
            id=document_id, status=messages.DOC_STATUS_LABELS[doc["status"]]))
    asset = conn.execute("SELECT id, ticker FROM assets WHERE id = ? AND ticker IS NOT NULL",
                         (asset_id,)).fetchone()
    if asset is None:
        return Outcome(False, messages.UI_ASSIGN_ASSET_NOT_FOUND)
    src = data_dir / doc["stored_path"]
    if not _inside(src, data_dir) or not src.is_file():
        return Outcome(False, messages.UI_ASSIGN_FILE_MISSING.format(path=doc["stored_path"]))
    name = (f"{doc['reference_month']}.pdf" if doc["reference_month"]
            else sanitize_filename(doc["original_filename"]) or "documento.pdf")
    moved = inbox.safe_move(src, data_dir / "processed" / inbox._safe_dirname(asset["ticker"]), name)
    with conn:
        conn.execute("UPDATE documents SET asset_id = ?, status = 'pending_extraction', reason = NULL, "
                     "stored_path = ? WHERE id = ?",
                     (asset["id"], moved.relative_to(data_dir).as_posix(), document_id))
    return Outcome(True, messages.UI_ASSIGN_DONE.format(name=doc["original_filename"], ticker=asset["ticker"]))


@dataclass(frozen=True)
class ExtractOutcome:
    extracted: int
    failed: tuple[tuple[str, str], ...]  # (file name, pt-BR reason)
    valid: int                           # indicators validated right after extraction
    needs_review: int

    @property
    def total(self) -> int:
        return self.extracted + len(self.failed)


def run_extraction(conn: sqlite3.Connection, data_dir: Path | None = None) -> ExtractOutcome:
    """Extract indicators of every pending document, then validate them (same as `carteira extract`)."""
    summary = runner.run_pending(conn, _data_dir(data_dir))
    checked = validation.validate_pending(conn)
    return ExtractOutcome(summary.extracted, tuple(summary.failed), checked.valid, checked.needs_review)
