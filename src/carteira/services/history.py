"""Recommendation history: list, rebuild a stored report, render files, compare two recommendations.

Everything is read from stored data (recommendation row, its snapshot and lines); nothing is recomputed.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .. import messages as m, report

ReportError = report.ReportError
BUY_KINDS = report.BUY_KINDS


@dataclass(frozen=True)
class RecRow:
    id: int
    run_at: str
    contribution_cents: int
    line_count: int               # buy / class-value lines
    config_hash: str
    has_report: bool              # saved with a snapshot (older rows may lack it)


def list_recommendations(conn: sqlite3.Connection) -> list[RecRow]:
    """Newest first."""
    rows = conn.execute(
        "SELECT r.id, r.run_at, r.contribution_cents, r.config_hash, r.snapshot IS NOT NULL AS has_report, "
        "(SELECT COUNT(*) FROM recommendation_lines l WHERE l.recommendation_id = r.id "
        " AND l.kind IN ('buy', 'class_value')) AS n FROM recommendations r ORDER BY r.id DESC")
    return [RecRow(r["id"], r["run_at"], r["contribution_cents"], r["n"], r["config_hash"], bool(r["has_report"]))
            for r in rows]


@dataclass(frozen=True)
class RecDocument:
    id: int
    run_at: str
    title: str
    sections: list                # [(key, title, blocks)] as in report.build_document


def document(conn: sqlite3.Connection, rec_id: int) -> RecDocument:
    """The report content of a stored recommendation. Raises ReportError (pt-BR)."""
    data = report.load(conn, rec_id)
    title = m.REPORT_DOC_TITLE.format(id=data["id"],
                                                    date=m.format_date(data["run_at"]))
    return RecDocument(data["id"], data["run_at"], title, report.build_document(data))


@dataclass(frozen=True)
class Rendered:
    filename: str                 # without extension
    markdown: str
    html: str


def render(conn: sqlite3.Connection, rec_id: int) -> Rendered:
    """Markdown and HTML text of a stored recommendation (for download). Raises ReportError."""
    data = report.load(conn, rec_id)
    return Rendered(f"aporte_{data['run_at'][:10]}_{data['id']}", report.render_markdown(data),
                    report.render_html(data))


def write_report(conn: sqlite3.Connection, rec_id: int, out_dir: Path | None = None) -> tuple[Path, Path]:
    """Regenerate the report files (never overwrites). Raises ReportError."""
    return report.write_report(conn, rec_id, out_dir)


# --- comparison --------------------------------------------------------------------
@dataclass(frozen=True)
class ScoreChange:
    label: str
    before: float | None
    after: float | None


@dataclass(frozen=True)
class AmountChange:
    label: str
    before_cents: int
    after_cents: int

    @property
    def delta_cents(self) -> int:
        return self.after_cents - self.before_cents


@dataclass(frozen=True)
class Comparison:
    base_id: int
    other_id: int
    base_amount_cents: int
    other_amount_cents: int
    entered: list[str]            # recommended in `other` but not in `base`
    left: list[str]               # recommended in `base` but not in `other`
    scores: list[ScoreChange]     # assets in both, score changed
    amounts: list[AmountChange]   # every asset in either, amount changed


def _buys(conn: sqlite3.Connection, rec_id: int) -> dict[int, dict]:
    out: dict[int, dict] = {}
    for ln in report._lines_of(conn, rec_id):
        if ln["kind"] in BUY_KINDS and ln["asset_id"] is not None:
            item = out.setdefault(ln["asset_id"], {"label": ln["label"], "amount": 0, "score": ln["score"]})
            item["amount"] += ln["amount_cents"]
    return out


def compare(conn: sqlite3.Connection, base_id: int, other_id: int) -> Comparison:
    """What changed from `base_id` to `other_id`. Raises ReportError if either does not exist."""
    amounts = {}
    for rec_id in (base_id, other_id):
        row = conn.execute("SELECT contribution_cents FROM recommendations WHERE id = ?", (rec_id,)).fetchone()
        if row is None:
            raise ReportError(m.REPORT_NOT_FOUND.format(id=rec_id))
        amounts[rec_id] = row[0]
    before, after = _buys(conn, base_id), _buys(conn, other_id)
    label = {i: x["label"] for i, x in {**before, **after}.items()}
    both = sorted(before.keys() & after.keys(), key=lambda i: label[i])
    return Comparison(
        base_id, other_id, amounts[base_id], amounts[other_id],
        entered=sorted(label[i] for i in after.keys() - before.keys()),
        left=sorted(label[i] for i in before.keys() - after.keys()),
        scores=[ScoreChange(label[i], before[i]["score"], after[i]["score"]) for i in both
                if before[i]["score"] != after[i]["score"]],
        amounts=[AmountChange(label[i], before.get(i, {}).get("amount", 0), after.get(i, {}).get("amount", 0))
                 for i in sorted(label, key=lambda i: label[i])
                 if before.get(i, {}).get("amount", 0) != after.get(i, {}).get("amount", 0)])
