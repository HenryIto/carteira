"""PDF inbox: hash, deduplicate, identify the asset and file each PDF. No indicator extraction."""

from __future__ import annotations

import hashlib
import re
import shutil
import sqlite3
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pymupdf

from . import db, messages

DATA_DIR = db.PROJECT_ROOT / "data"
DETECTION_FILE = db.PROJECT_ROOT / "config" / "detection.toml"
PAGES_READ = 2

MONTHS = {"janeiro": 1, "fevereiro": 2, "março": 3, "marco": 3, "abril": 4, "maio": 5,
          "junho": 6, "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10,
          "novembro": 11, "dezembro": 12}
CNPJ_RE = re.compile(r"(?<!\d)\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}(?!\d)")


class PdfReadError(Exception):
    """The PDF could not be read (message is pt-BR, stored as the review reason)."""


@dataclass
class Summary:
    identified: int = 0
    needs_review: int = 0
    duplicates: int = 0
    skipped: list[str] = field(default_factory=list)  # files that could not be moved (in use)

    @property
    def total(self) -> int:
        return self.identified + self.needs_review + self.duplicates


def load_detection(path: Path | None = None) -> dict:
    with open(DETECTION_FILE if path is None else path, "rb") as fh:
        return tomllib.load(fh)


# --- reading / detection -----------------------------------------------------
def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_text(path: Path) -> str:
    """Text of the first pages. Raises PdfReadError for corrupted, empty or protected PDFs."""
    try:
        with pymupdf.open(path) as doc:
            if doc.needs_pass:
                raise PdfReadError(messages.INBOX_REASON_ENCRYPTED)
            if doc.page_count == 0:
                raise PdfReadError(messages.INBOX_REASON_NO_PAGES)
            return "\n".join(doc[i].get_text() for i in range(min(PAGES_READ, doc.page_count)))
    except PdfReadError:
        raise
    except Exception as exc:  # pymupdf raises several error types for broken files
        raise PdfReadError(messages.INBOX_REASON_UNREADABLE.format(detail=exc)) from None


def find_assets(conn: sqlite3.Connection, text: str) -> list[sqlite3.Row]:
    """Assets whose ticker (as a whole word, upper case) or CNPJ appears in the text."""
    cnpjs = {re.sub(r"\D", "", m.group()) for m in CNPJ_RE.finditer(text)}
    found = []
    for a in conn.execute("SELECT id, ticker, cnpj FROM assets ORDER BY id"):
        by_ticker = a["ticker"] and re.search(
            rf"(?<![A-Za-z0-9]){re.escape(a['ticker'])}(?![A-Za-z0-9])", text)
        by_cnpj = a["cnpj"] and re.sub(r"\D", "", a["cnpj"]) in cnpjs
        if by_ticker or by_cnpj:
            found.append(a)
    return found


def detect_manager(text: str, rules: dict) -> str | None:
    for rule in rules.get("manager", []):
        if re.search(rule["pattern"], text, re.IGNORECASE):
            return rule["name"]
    return None


def detect_doc_type(text: str, rules: dict) -> str | None:
    for rule in rules.get("doc_type", []):
        if re.search(rule["pattern"], text, re.IGNORECASE):
            return rule["name"]
    return None


def detect_reference_month(text: str, rules: dict) -> str | None:
    """'YYYY-MM' from the first matching pattern, or None."""
    for pattern in rules.get("reference_month", {}).get("patterns", []):
        m = re.search(pattern, text, re.IGNORECASE)
        if not m:
            continue
        month = m.group("month").lower()
        number = int(month) if month.isdigit() else MONTHS.get(month)
        if number:
            return f"{int(m.group('year')):04d}-{number:02d}"
    return None


# --- filing ------------------------------------------------------------------
def safe_move(src: Path, dest_dir: Path, name: str) -> Path:
    """Move without ever overwriting: 'name.pdf', then 'name_2.pdf', 'name_3.pdf'..."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    stem, suffix = Path(name).stem, Path(name).suffix
    target, n = dest_dir / name, 1
    while target.exists():
        n += 1
        target = dest_dir / f"{stem}_{n}{suffix}"
    shutil.move(str(src), str(target))
    return target


def _safe_dirname(ticker: str) -> str:
    return re.sub(r'[<>:"/\\|?*]', "_", ticker)


def _insert(conn: sqlite3.Connection, **row) -> None:
    row.setdefault("first_seen_at", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    cols = list(row)
    with conn:
        conn.execute(f"INSERT INTO documents ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                     [row[c] for c in cols])


def process_file(conn: sqlite3.Connection, path: Path, data_dir: Path, rules: dict, summary: Summary) -> None:
    digest = sha256_of(path)
    rel = lambda p: p.relative_to(data_dir).as_posix()  # noqa: E731
    base = dict(sha256=digest, original_filename=path.name)

    known = conn.execute("SELECT 1 FROM documents WHERE sha256 = ? AND status != 'duplicate'",
                         (digest,)).fetchone()
    if known:
        moved = safe_move(path, data_dir / "processed" / "duplicates", path.name)
        _insert(conn, **base, status="duplicate", stored_path=rel(moved))
        summary.duplicates += 1
        return

    reason, assets, text = None, [], ""
    try:
        text = read_text(path)
    except PdfReadError as exc:
        reason = str(exc)
    if reason is None:
        assets = find_assets(conn, text)
        if not text.strip():
            reason = messages.INBOX_REASON_NO_TEXT
        elif not assets:
            reason = messages.INBOX_REASON_NO_MATCH
        elif len(assets) > 1:
            reason = messages.INBOX_REASON_MULTIPLE.format(
                tickers=", ".join(a["ticker"] or f"#{a['id']}" for a in assets))

    meta = dict(manager=detect_manager(text, rules), doc_type=detect_doc_type(text, rules),
                reference_month=detect_reference_month(text, rules))
    if reason is None:
        asset = assets[0]
        label = asset["ticker"] or f"asset_{asset['id']}"
        name = f"{meta['reference_month']}.pdf" if meta["reference_month"] else path.name
        moved = safe_move(path, data_dir / "processed" / _safe_dirname(label), name)
        _insert(conn, **base, **meta, asset_id=asset["id"], status="pending_extraction",
                stored_path=rel(moved))
        summary.identified += 1
    else:
        moved = safe_move(path, data_dir / "needs_review", path.name)
        _insert(conn, **base, **meta, status="needs_review", reason=reason, stored_path=rel(moved))
        summary.needs_review += 1


def process_inbox(conn: sqlite3.Connection, data_dir: Path | None = None,
                  rules: dict | None = None) -> Summary:
    """Process every PDF currently in <data_dir>/inbox once."""
    data_dir = DATA_DIR if data_dir is None else data_dir
    rules = load_detection() if rules is None else rules
    summary = Summary()
    inbox = data_dir / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    for path in sorted(inbox.iterdir()):
        if not path.is_file() or path.suffix.lower() != ".pdf":
            continue
        try:
            process_file(conn, path, data_dir, rules, summary)
        except OSError:  # file still being copied/locked (common on Windows): retry next run
            summary.skipped.append(path.name)
    return summary


def list_documents(conn: sqlite3.Connection, status: str | None = None) -> list[sqlite3.Row]:
    sql = ("SELECT d.*, a.ticker FROM documents d LEFT JOIN assets a ON a.id = d.asset_id "
           + ("WHERE d.status = ? " if status else "") + "ORDER BY d.id")
    return conn.execute(sql, (status,) if status else ()).fetchall()
