"""Database access for the UI: one short-lived connection per script run."""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path

from .. import db

DB_ENV = "CARTEIRA_DB"


def db_path() -> Path:
    """$CARTEIRA_DB (set by `carteira ui`) or the configured default."""
    return Path(os.environ.get(DB_ENV) or db.get_db_path())


@contextmanager
def connection():
    conn = db.connect(db_path())
    try:
        yield conn
    finally:
        conn.close()
