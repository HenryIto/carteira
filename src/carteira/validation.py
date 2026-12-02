"""Deterministic validation of extracted indicators.

Only indicators with status 'valid' or 'approved' may feed the analysis engine
(see indicators_view). Limits live in config/validation.toml.
"""

from __future__ import annotations

import sqlite3
import tomllib
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import messages

CONFIG_FILE = Path(__file__).resolve().parents[2] / "config" / "validation.toml"

# Severity of each rule (fixed). Warning rules can be made non-blocking in the config.
SEVERITY = {"range": "error", "required": "error", "missing_source": "error",
            "month_mismatch": "error", "duplicate_conflict": "error",
            "jump": "warning", "cross_check": "warning"}


def load_config(path: Path | None = None) -> dict:
    path = CONFIG_FILE if path is None else path
    if not path.exists():
        return {}
    with path.open("rb") as fh:
        return tomllib.load(fh)


@dataclass
class Issue:
    rule: str
    message: str
    indicator_id: int | None = None

    @property
    def severity(self) -> str:
        return SEVERITY[self.rule]


@dataclass
class ValidateSummary:
    valid: int = 0
    needs_review: int = 0
    issues: int = 0


def _fmt(value: float) -> str:
    return messages.format_decimal(value, 4).rstrip("0").rstrip(",")


def _previous_month(month: str) -> str:
    year, mon = map(int, month.split("-"))
    return f"{year - 1}-12" if mon == 1 else f"{year}-{mon - 1:02d}"


# --- individual rules: each returns a list of Issue ---------------------------
def check_range(ind, config: dict) -> list[Issue]:
    limits = config.get("range", {}).get(ind["name"])
    if limits is None or ind["value"] is None:
        return []
    v, lo, hi = ind["value"], limits.get("min"), limits.get("max")
    below = lo is not None and (v <= lo if limits.get("exclusive_min") else v < lo)
    if below or (hi is not None and v > hi):
        return [Issue("range", messages.VAL_RANGE.format(
            value=_fmt(v), min=messages.VAL_OPEN if lo is None else _fmt(lo),
            max=messages.VAL_OPEN if hi is None else _fmt(hi)), ind["id"])]
    return []


def check_required(ind, asset_class: str, config: dict) -> list[Issue]:
    if ind["value"] is None and ind["name"] in config.get("required", {}).get(asset_class, []):
        return [Issue("required", messages.VAL_REQUIRED.format(name=_label(ind["name"])), ind["id"])]
    return []


def check_jump(ind, previous: float | None, config: dict) -> list[Issue]:
    if ind["value"] is None or previous is None or previous == 0:
        return []
    section = config.get("jump", {})
    limit = section.get(ind["name"], section.get("default"))
    if limit is None:
        return []
    change = abs(ind["value"] - previous) / abs(previous) * 100
    if change > limit:
        return [Issue("jump", messages.VAL_JUMP.format(
            change=messages.format_decimal(change, 1), previous=_fmt(previous),
            value=_fmt(ind["value"]), limit=_fmt(limit)), ind["id"])]
    return []


def check_consistency(ind, doc_month: str | None, conflicting: list[float]) -> list[Issue]:
    issues = []
    if ind["value"] is not None and (not ind["source_page"] or not ind["source_snippet"]):
        issues.append(Issue("missing_source", messages.VAL_MISSING_SOURCE, ind["id"]))
    if doc_month and ind["reference_month"] and doc_month != ind["reference_month"]:
        issues.append(Issue("month_mismatch", messages.VAL_MONTH_MISMATCH.format(
            indicator=ind["reference_month"], document=doc_month), ind["id"]))
    if ind["value"] is not None and conflicting:
        issues.append(Issue("duplicate_conflict", messages.VAL_DUPLICATE.format(
            value=_fmt(ind["value"]), others=", ".join(_fmt(c) for c in conflicting)), ind["id"]))
    return issues


def check_cross(ind, cvm_value: float | None, config: dict) -> list[Issue]:
    tol = config.get("cross_check", {}).get(ind["name"], {}).get("tolerance_pct")
    if tol is None or cvm_value is None or ind["value"] is None or cvm_value == 0:
        return []
    diff = abs(ind["value"] - cvm_value) / abs(cvm_value) * 100
    if diff > tol:
        return [Issue("cross_check", messages.VAL_CROSS.format(
            value=_fmt(ind["value"]), cvm=_fmt(cvm_value),
            diff=messages.format_decimal(diff, 1), tol=_fmt(tol)), ind["id"])]
    return []


def _label(name: str) -> str:
    return messages.INDICATOR_LABELS.get(name, name)


# --- data lookups -------------------------------------------------------------
def _previous_value(conn, ind) -> float | None:
    """Value of the same indicator in the closest earlier month (rejected ones ignored)."""
    if not ind["reference_month"]:
        return None
    row = conn.execute(
        "SELECT value FROM indicators WHERE asset_id = ? AND name = ? AND reference_month < ? "
        "AND value IS NOT NULL AND validation_status != 'rejected' "
        "ORDER BY reference_month DESC, id DESC LIMIT 1",
        (ind["asset_id"], ind["name"], ind["reference_month"])).fetchone()
    return row["value"] if row else None


def _cvm_value(conn, ind) -> float | None:
    """The same figure from CVM monthly FII data (BRL per share), when it exists."""
    if not ind["reference_month"] or ind["name"] not in ("dividend_per_share", "nav_per_share"):
        return None
    row = conn.execute(
        "SELECT dividend_per_share_cents, net_worth_cents, shares_outstanding FROM fii_monthly "
        "WHERE asset_id = ? AND substr(reference_date, 1, 7) = ?",
        (ind["asset_id"], ind["reference_month"])).fetchone()
    if row is None:
        return None
    if ind["name"] == "dividend_per_share":
        cents = row["dividend_per_share_cents"]
        return None if cents is None else cents / 100
    if row["net_worth_cents"] is None or not row["shares_outstanding"]:
        return None
    return float(Decimal(row["net_worth_cents"]) / 100 / Decimal(str(row["shares_outstanding"])))


def _conflicts(conn, ind) -> list[float]:
    """Different values for the same asset/month/indicator coming from other documents,
    or (defensively) from the same one."""
    if not ind["reference_month"] or ind["value"] is None:
        return []
    rows = conn.execute(
        "SELECT DISTINCT value FROM indicators WHERE asset_id = ? AND name = ? "
        "AND reference_month = ? AND id != ? AND value IS NOT NULL AND value != ? "
        "AND validation_status != 'rejected'",
        (ind["asset_id"], ind["name"], ind["reference_month"], ind["id"], ind["value"])).fetchall()
    return [r["value"] for r in rows]


# --- orchestration -------------------------------------------------------------
def validate_indicator(conn, ind, asset_class: str, doc_month: str | None, config: dict) -> list[Issue]:
    return (check_range(ind, config) + check_required(ind, asset_class, config)
            + check_jump(ind, _previous_value(conn, ind), config)
            + check_consistency(ind, doc_month, _conflicts(conn, ind))
            + check_cross(ind, _cvm_value(conn, ind), config))


def status_for(issues: list[Issue], config: dict) -> str:
    """needs_review on any error or blocking warning; valid otherwise."""
    non_blocking = set(config.get("blocking", {}).get("non_blocking", []))
    for issue in issues:
        if issue.severity == "error" or issue.rule not in non_blocking:
            return "needs_review"
    return "valid"


def validate_pending(conn: sqlite3.Connection, config: dict | None = None) -> ValidateSummary:
    """Run all rules on pending indicators and store status and issues."""
    config = load_config() if config is None else config
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    summary = ValidateSummary()
    pending = conn.execute(
        "SELECT i.*, a.asset_class, d.reference_month AS doc_month FROM indicators i "
        "JOIN assets a ON a.id = i.asset_id JOIN documents d ON d.id = i.document_id "
        "WHERE i.validation_status = 'pending' ORDER BY i.reference_month, i.id").fetchall()
    with conn:
        for ind in pending:
            conn.execute("DELETE FROM validation_issues WHERE indicator_id = ?", (ind["id"],))
            issues = validate_indicator(conn, ind, ind["asset_class"], ind["doc_month"], config)
            status = status_for(issues, config)
            conn.execute("UPDATE indicators SET validation_status = ? WHERE id = ?",
                         (status, ind["id"]))
            conn.executemany(
                "INSERT INTO validation_issues (indicator_id, document_id, rule, severity, "
                "message, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                [(ind["id"], ind["document_id"], i.rule, i.severity, i.message, now) for i in issues])
            summary.issues += len(issues)
            if status == "valid":
                summary.valid += 1
            else:
                summary.needs_review += 1
    return summary


# --- manual review -------------------------------------------------------------
class ReviewError(ValueError):
    """Invalid review action (message is pt-BR)."""


def _get(conn, indicator_id: int):
    row = conn.execute("SELECT * FROM indicators WHERE id = ?", (indicator_id,)).fetchone()
    if row is None:
        raise ReviewError(messages.REVIEW_NOT_FOUND.format(id=indicator_id))
    return row


def approve(conn, indicator_id: int) -> None:
    row = _get(conn, indicator_id)
    if row["value"] is None:
        raise ReviewError(messages.REVIEW_NO_VALUE.format(id=indicator_id))
    with conn:
        conn.execute("UPDATE indicators SET validation_status = 'approved' WHERE id = ?",
                     (indicator_id,))


def reject(conn, indicator_id: int) -> None:
    _get(conn, indicator_id)
    with conn:
        conn.execute("UPDATE indicators SET validation_status = 'rejected' WHERE id = ?",
                     (indicator_id,))


def set_value(conn, indicator_id: int, text: str) -> None:
    """Manual correction: stored as approved; the first extracted value is kept for audit."""
    row = _get(conn, indicator_id)
    try:
        value = Decimal(str(text).strip().replace(",", "."))
        if not value.is_finite():
            raise InvalidOperation
    except InvalidOperation:
        raise ReviewError(messages.REVIEW_INVALID_VALUE.format(value=text)) from None
    with conn:
        conn.execute(
            "UPDATE indicators SET value = ?, validation_status = 'approved', "
            "original_value = CASE WHEN manually_set = 0 THEN value ELSE original_value END, "
            "manually_set = 1 WHERE id = ?", (float(value), row["id"]))


def list_review(conn) -> list[sqlite3.Row]:
    """Indicators in needs_review with their issues joined into one text."""
    return conn.execute(
        "SELECT i.*, a.ticker, COALESCE(a.ticker, a.name) AS label, "
        "(SELECT group_concat(v.message, ' | ') FROM validation_issues v "
        " WHERE v.indicator_id = i.id) AS issues "
        "FROM indicators i JOIN assets a ON a.id = i.asset_id "
        "WHERE i.validation_status = 'needs_review' ORDER BY i.id").fetchall()
