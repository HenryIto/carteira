"""Portfolio CSV import."""

from __future__ import annotations

import sqlite3
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .. import importer, messages


@dataclass(frozen=True)
class ImportOutcome:
    imported: int = 0
    errors: list[tuple[int, str]] = field(default_factory=list)   # (line, pt-BR message)
    fatal: str | None = None                                      # whole file rejected

    @property
    def ok(self) -> bool:
        return self.fatal is None and not self.errors


def import_portfolio(conn: sqlite3.Connection, path: str | Path) -> ImportOutcome:
    path = Path(path)
    if not path.is_file():
        return ImportOutcome(fatal=messages.IMPORT_FILE_NOT_FOUND.format(path=path))
    try:
        result = importer.import_csv(conn, path)
    except importer.RowError as exc:
        return ImportOutcome(fatal=str(exc))
    return ImportOutcome(result.imported, list(result.errors))


def import_bytes(conn: sqlite3.Connection, data: bytes, filename: str = "upload.csv") -> ImportOutcome:
    """Import an uploaded file: written to a private temp dir, then imported like a path."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / (Path(filename).name or "upload.csv")
        path.write_bytes(data)
        return import_portfolio(conn, path)
