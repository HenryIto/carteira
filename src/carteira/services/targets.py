"""Target allocation by asset class."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from decimal import Decimal

from .. import db, messages
from .common import Outcome


def get_targets(conn: sqlite3.Connection) -> dict[str, int]:
    """Targets in hundredths of a percent, by asset class."""
    return db.get_targets(conn)


def set_target(conn: sqlite3.Connection, asset_class: str, pct_text: str) -> Outcome:
    """Set one class target (sum may not exceed 100%)."""
    asset_class = asset_class.lower()
    if asset_class not in db.ASSET_CLASSES:
        return Outcome(False, messages.ERR_UNKNOWN_CLASS_CLI.format(
            value=asset_class, allowed=", ".join(db.ASSET_CLASSES)))
    try:
        pct = db.parse_pct(pct_text)
        db.set_target(conn, asset_class, pct)
    except db.TargetError as exc:
        return Outcome(False, str(exc))
    return Outcome(True, messages.TARGET_SET.format(
        label=messages.CLASS_LABELS[asset_class], pct=messages.format_decimal(Decimal(pct) / 100)))


@dataclass(frozen=True)
class TargetsOutcome:
    ok: bool
    errors: dict[str, str] = field(default_factory=dict)   # class -> pt-BR message
    total_error: str | None = None                          # sum != 100%


def parse_all(texts: dict[str, str]) -> tuple[dict[str, int], dict[str, str]]:
    """Parse one text per class (blank = 0) -> (hundredths by class, pt-BR errors by class)."""
    parsed, errors = {}, {}
    for asset_class in db.ASSET_CLASSES:
        text = (texts.get(asset_class) or "").strip() or "0"
        try:
            parsed[asset_class] = db.parse_pct(text)
        except db.TargetError as exc:
            errors[asset_class] = str(exc)
    return parsed, errors


def save_targets(conn: sqlite3.Connection, texts: dict[str, str]) -> TargetsOutcome:
    """Validate every class (blank = 0) and replace all targets; they must sum to exactly 100%."""
    parsed, errors = parse_all(texts)
    if errors:
        return TargetsOutcome(False, errors)
    try:
        db.set_targets(conn, parsed)
    except db.TargetError as exc:
        return TargetsOutcome(False, total_error=str(exc))
    return TargetsOutcome(True)
