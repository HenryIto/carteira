"""Contribution report (Markdown + self-contained HTML).

Deterministic and local. A report is built ONLY from stored data: the recommendation row, its snapshot
(taken when the recommendation was saved), its lines and the previous recommendation's lines. Nothing is
recomputed, so a past report can be regenerated identically. All user text comes from messages.py.
"""

from __future__ import annotations

import html
import json
import sqlite3
from decimal import Decimal
from pathlib import Path

from . import db, messages

REPORTS_DIR = db.PROJECT_ROOT / "data" / "reports"
SNAPSHOT_VERSION = 1
SCORE_CHANGE_MIN = Decimal("0.5")      # smallest score change listed under "changes since previous"
BUY_KINDS = ("buy", "class_value")
SECTION_ORDER = ("summary", "warnings", "lines", "detail", "changes", "method")


class ReportError(ValueError):
    """Recommendation missing or without report data (message is pt-BR)."""


# --- snapshot (written once, when the recommendation is saved) -------------------
def build_snapshot(conn: sqlite3.Connection, plan, cfg) -> dict:
    """Everything the report needs that is not in recommendation_lines, frozen at save time."""
    line_assets = {ln.asset_id for ln in plan.lines if ln.asset_id and ln.kind in BUY_KINDS}
    assets, details = [], {}
    for d in plan.decisions:
        a = d.asset
        score_id = None
        if a.run_id is not None:
            row = conn.execute("SELECT MAX(id) FROM analysis_scores WHERE run_id = ? AND asset_id = ?",
                               (a.run_id, a.asset_id)).fetchone()
            score_id = row[0]
        alerts = [{"code": r["code"], "message": r["message"]} for r in conn.execute(
            "SELECT code, message FROM analysis_alerts WHERE score_id = ? ORDER BY id", (score_id,))] \
            if score_id else []
        assets.append({
            "asset_id": a.asset_id, "label": a.label, "asset_class": a.asset_class,
            "has_position": a.has_position, "value_cents": a.value_cents, "approx": a.approx,
            "price_date": a.price_date, "score": a.score, "coverage": a.coverage, "status": a.status,
            "run_id": a.run_id, "stale": a.stale, "eligible": d.eligible,
            "reasons": [[code, params] for code, params in d.reasons], "alerts": alerts})
        if a.asset_id in line_assets and score_id:
            details[str(a.asset_id)] = _detail(conn, a, score_id)
    rates = []
    for name in ("selic", "cdi", "ipca"):
        r = conn.execute("SELECT name, date, value, source FROM rates WHERE name = ? ORDER BY date DESC LIMIT 1",
                         (name,)).fetchone()
        if r:
            rates.append(dict(r))
    return {
        "version": SNAPSHOT_VERSION,
        "portfolio_cents": plan.portfolio_cents,
        "classes": [{"asset_class": c.asset_class, "target_bp": c.target_bp, "value_cents": c.value_cents}
                    for c in plan.classes],
        "stale_warning": plan.stale_warning, "stale_share": float(plan.stale_share),
        "max_stale_pct": float(cfg.max_stale_share) * 100, "total_assets": len(plan.decisions),
        "assets": assets, "details": details, "rates": rates,
    }


def _detail(conn: sqlite3.Connection, asset, score_id: int) -> dict:
    head = conn.execute(
        "SELECT s.analyst, s.criteria_set, r.run_at FROM analysis_scores s "
        "JOIN analysis_runs r ON r.id = s.run_id WHERE s.id = ?", (score_id,)).fetchone()
    criteria = []
    for c in conn.execute(
            "SELECT c.*, d.original_filename AS document, i.validation_status, i.manually_set, "
            "i.original_value FROM analysis_criteria c "
            "LEFT JOIN indicators i ON i.id = c.indicator_id "
            "LEFT JOIN documents d ON d.id = i.document_id WHERE c.score_id = ? ORDER BY c.id", (score_id,)):
        criteria.append({
            "name": c["name"], "input_name": c["input_name"], "value": c["input_value"], "score": c["score"],
            "weight": c["weight"], "document": c["document"], "page": c["source_page"],
            "note": c["source_note"], "stale": bool(c["stale"]),
            "manual": ("corrected" if c["manually_set"] else
                       "approved" if c["validation_status"] == "approved" else None),
            "original_value": c["original_value"]})
    price = None
    if asset.asset_class != "fixed_income":
        p = conn.execute("SELECT date, close_cents, source FROM prices WHERE asset_id = ? "
                         "ORDER BY date DESC LIMIT 1", (asset.asset_id,)).fetchone()
        price = dict(p) if p else None
    return {"analyst": head["analyst"], "criteria_set": head["criteria_set"], "run_at": head["run_at"],
            "criteria": criteria, "price": price}


# --- loading (read only) -----------------------------------------------------------
def _lines_of(conn: sqlite3.Connection, rec_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT l.*, COALESCE(a.ticker, a.name) AS label FROM recommendation_lines l "
        "LEFT JOIN assets a ON a.id = l.asset_id WHERE l.recommendation_id = ? ORDER BY l.id", (rec_id,))
    return [{**dict(r), "reasons": json.loads(r["reasons"])} for r in rows]


def load(conn: sqlite3.Connection, rec_id: int) -> dict:
    rec = conn.execute("SELECT * FROM recommendations WHERE id = ?", (rec_id,)).fetchone()
    if rec is None:
        raise ReportError(messages.REPORT_NOT_FOUND.format(id=rec_id))
    if not rec["snapshot"]:
        raise ReportError(messages.REPORT_NO_SNAPSHOT.format(id=rec_id))
    prev = conn.execute("SELECT * FROM recommendations WHERE id < ? ORDER BY id DESC LIMIT 1",
                        (rec_id,)).fetchone()
    return {"id": rec["id"], "run_at": rec["run_at"], "contribution_cents": rec["contribution_cents"],
            "snapshot": json.loads(rec["snapshot"]), "lines": _lines_of(conn, rec_id),
            "previous": ({"id": prev["id"], "run_at": prev["run_at"], "lines": _lines_of(conn, prev["id"])}
                         if prev else None)}


# --- document model: list of (key, title, blocks) ---------------------------------
# blocks: ("p", text) | ("ul", [text]) | ("h", text) | ("table", headers, rows) | ("details", [(title, blocks)])
def build_document(data: dict) -> list[tuple[str, str, list]]:
    sections = [("summary", _summary(data)), ("warnings", _warnings(data)), ("lines", _lines(data)),
                ("detail", _detail_section(data)), ("changes", _changes(data)), ("method", _method())]
    return [(key, messages.REPORT_SECTION_TITLES[key], blocks) for key, blocks in sections if blocks]


def _summary(data: dict) -> list:
    snap, brl = data["snapshot"], messages.format_brl
    total, after = snap["portfolio_cents"], snap["portfolio_cents"] + data["contribution_cents"]
    lines = data["lines"]
    bought = {}
    for ln in lines:
        if ln["kind"] in BUY_KINDS:
            bought[ln["asset_class"]] = bought.get(ln["asset_class"], 0) + ln["amount_cents"]

    def pct(part: int, whole: int) -> str:
        return messages.format_pct(Decimal(part) * 100 / whole if whole else 0)

    rows = []
    for c in snap["classes"]:
        if not (c["target_bp"] or c["value_cents"] or bought.get(c["asset_class"])):
            continue
        cls = c["asset_class"]
        rows.append([messages.CLASS_LABELS[cls], messages.format_pct(Decimal(c["target_bp"]) / 100),
                     pct(c["value_cents"], total), pct(c["value_cents"] + bought.get(cls, 0), after),
                     brl(bought.get(cls, 0))])
    reserve = sum(ln["amount_cents"] for ln in lines if ln["kind"] == "reserve")
    leftover = sum(ln["amount_cents"] for ln in lines if ln["kind"] == "leftover")
    items = [messages.REPORT_SUMMARY_AMOUNT.format(amount=brl(data["contribution_cents"])),
             messages.REPORT_SUMMARY_DATE.format(date=messages.format_date(data["run_at"])),
             messages.REPORT_SUMMARY_PORTFOLIO.format(before=brl(total), after=brl(after)),
             messages.REPORT_SUMMARY_INVESTED.format(amount=brl(sum(bought.values()))),
             messages.REPORT_SUMMARY_RESERVE.format(amount=brl(reserve)),
             messages.REPORT_SUMMARY_LEFTOVER.format(amount=brl(leftover))]
    return [("ul", items), ("table", messages.REPORT_CLASS_HEADERS, rows),
            ("p", messages.REPORT_CLASS_NOTE.format(amount=brl(data["contribution_cents"])))]


def _warnings(data: dict) -> list:
    snap, blocks = data["snapshot"], []
    stale = [a for a in snap["assets"] if a["stale"]]
    if stale:
        items = []
        if snap["stale_warning"]:
            items.append(messages.REPORT_STALE_OVER_LIMIT.format(
                share=messages.format_pct(snap["stale_share"] * 100, 0), count=len(stale),
                total=snap["total_assets"], limit=messages.format_pct(snap["max_stale_pct"], 0)))
        for a in stale:
            text = (messages.REPORT_STALE_ITEM.format(label=a["label"], date=messages.format_date(a["price_date"]))
                    if a["price_date"] else messages.REPORT_STALE_NO_DATE.format(label=a["label"]))
            alert = next((x["message"] for x in a["alerts"] if x["code"] == "stale_data"), None)
            items.append(f"{text}; {alert}" if alert else text)
        blocks += [("h", messages.REPORT_STALE_TITLE), ("ul", items)]
    excluded = [a for a in snap["assets"] if not a["eligible"]]
    if excluded:
        blocks += [("h", messages.REPORT_EXCLUDED_TITLE), ("ul", [messages.REPORT_EXCLUDED_ITEM.format(
            label=a["label"], class_name=messages.CLASS_LABELS[a["asset_class"]],
            why="; ".join(messages.format_exclusion(code, params) for code, params in a["reasons"]))
            for a in excluded])]
    recommended = {ln["asset_id"] for ln in data["lines"] if ln["kind"] in BUY_KINDS}
    alerts = [messages.REPORT_ALERT_ITEM.format(label=a["label"], message=x["message"])
              for a in snap["assets"] if a["asset_id"] in recommended for x in a["alerts"]]
    if alerts:
        blocks += [("h", messages.REPORT_ALERTS_TITLE), ("ul", alerts)]
    return blocks


def _lines(data: dict) -> list:
    brl = messages.format_brl
    buys = [ln for ln in data["lines"] if ln["kind"] in BUY_KINDS]
    blocks: list = []
    if buys:
        blocks.append(("table", messages.REPORT_LINE_HEADERS, [
            [ln["label"], messages.CLASS_LABELS[ln["asset_class"]],
             messages.APORTE_CLASS_VALUE_NOTE if ln["kind"] == "class_value" else str(ln["units"]),
             brl(ln["amount_cents"]), messages.format_decimal(ln["score"], 1),
             messages.format_pct(ln["coverage"] * 100, 0),
             messages.format_line_reason(ln["kind"], ln["reasons"][0])] for ln in buys]))
    else:
        blocks.append(("p", messages.REPORT_NO_LINES))
    extra = []
    for ln in data["lines"]:
        cls = messages.CLASS_LABELS.get(ln["asset_class"], "")
        if ln["kind"] == "reserve":
            extra.append(messages.RESERVE_TEXTS[ln["reasons"][0]["code"]].format(
                class_name=cls, amount=brl(ln["amount_cents"])))
        elif ln["kind"] == "leftover":
            extra.append(messages.LEFTOVER_TEXT.format(class_name=cls, amount=brl(ln["amount_cents"])))
    if extra:
        blocks += [("h", messages.REPORT_RESERVE_TITLE), ("ul", extra)]
    if any(a["approx"] for a in data["snapshot"]["assets"]):
        blocks.append(("p", messages.APORTE_APPROX))
    return blocks


def _weight(value: float) -> str:
    return messages.format_decimal(value, 0 if float(value).is_integer() else 1)


def _source(c: dict) -> str:
    parts = []
    if c["document"]:
        parts.append((messages.REPORT_SRC_DOC if c["page"] else messages.REPORT_SRC_DOC_NO_PAGE)
                     .format(document=c["document"], page=c["page"]))
    if c["manual"] == "approved":
        parts.append(messages.REPORT_SRC_APPROVED)
    elif c["manual"] == "corrected":
        original = c["original_value"]
        parts.append(messages.REPORT_SRC_CORRECTED.format(
            original=messages.format_decimal(original) if original is not None else messages.STATUS_NOT_APPLICABLE))
    if c["note"]:
        parts.append(c["note"])
    return "; ".join(parts) or messages.STATUS_NOT_APPLICABLE


def _detail_section(data: dict) -> list:
    snap, items = data["snapshot"], []
    by_id = {str(a["asset_id"]): a for a in snap["assets"]}
    seen = []
    for ln in data["lines"]:
        key = str(ln["asset_id"])
        if ln["kind"] in BUY_KINDS and key in snap["details"] and key not in seen:
            seen.append(key)
    for key in seen:
        a, d = by_id[key], snap["details"][key]
        rows = []
        for c in d["criteria"]:
            if c["value"] is not None:
                value = messages.format_decimal(c["value"])
            else:
                value = messages.REPORT_CRIT_STALE if c["stale"] else messages.REPORT_CRIT_NO_DATA
            rows.append([c["name"], value, "—" if c["score"] is None else messages.format_decimal(c["score"], 1),
                         _weight(c["weight"]), _source(c)])
        blocks = [("p", messages.REPORT_DETAIL_ANALYSIS.format(
            run=a["run_id"], run_at=messages.format_date(d["run_at"]),
            criteria_set=d["criteria_set"] or messages.STATUS_NOT_APPLICABLE))]
        if d["price"]:
            blocks.append(("p", messages.REPORT_DETAIL_PRICE.format(
                price=messages.format_brl(d["price"]["close_cents"]),
                date=messages.format_date(d["price"]["date"]), source=d["price"]["source"])))
        elif a["asset_class"] == "fixed_income":
            blocks.append(("p", messages.REPORT_DETAIL_NO_PRICE))
        if rows:
            blocks.append(("table", messages.REPORT_CRIT_HEADERS, rows))
        title = messages.REPORT_DETAIL_SUMMARY.format(
            label=a["label"], score=messages.format_decimal(a["score"], 1),
            coverage=messages.format_pct(a["coverage"] * 100, 0))
        items.append((title, blocks))
    if not items:
        return []
    out: list = [("details", items)]
    if snap["rates"]:
        out += [("h", messages.REPORT_RATES_TITLE), ("ul", [messages.REPORT_RATE_ITEM.format(
            name=r["name"].upper(), value=messages.format_decimal(r["value"], 4 if r["name"] == "ipca" else 2),
            date=messages.format_date(r["date"]), source=r["source"]) for r in snap["rates"]])]
    return out


def _changes(data: dict) -> list:
    prev = data["previous"]
    if prev is None:
        return []
    labels = {}
    for ln in prev["lines"] + data["lines"]:
        if ln["asset_id"]:
            labels[ln["asset_id"]] = ln["label"]

    def buys(lines: list[dict]) -> dict:
        return {ln["asset_id"]: ln for ln in lines if ln["kind"] in BUY_KINDS}

    now, before = buys(data["lines"]), buys(prev["lines"])
    entered = sorted(labels[i] for i in now.keys() - before.keys())
    left = sorted(labels[i] for i in before.keys() - now.keys())
    moves = []
    for i in sorted(now.keys() & before.keys(), key=lambda i: labels[i]):
        delta = Decimal(str(now[i]["score"])) - Decimal(str(before[i]["score"]))
        if abs(delta) >= SCORE_CHANGE_MIN:
            sign = "+" if delta > 0 else "−"
            moves.append(messages.REPORT_CHANGES_SCORE.format(
                label=labels[i], before=messages.format_decimal(before[i]["score"], 1),
                after=messages.format_decimal(now[i]["score"], 1),
                delta=sign + messages.format_decimal(abs(delta), 1)))
    blocks: list = [("p", messages.REPORT_CHANGES_PREV.format(id=prev["id"], date=messages.format_date(prev["run_at"])))]
    if entered:
        blocks.append(("p", messages.REPORT_CHANGES_ENTERED.format(items=", ".join(entered))))
    if left:
        blocks.append(("p", messages.REPORT_CHANGES_LEFT.format(items=", ".join(left))))
    if moves:
        blocks += [("h", messages.REPORT_CHANGES_SCORE_TITLE.format(limit=messages.format_decimal(SCORE_CHANGE_MIN, 1))),
                   ("ul", moves)]
    if not (entered or left or moves):
        blocks.append(("p", messages.REPORT_CHANGES_NONE))
    return blocks


def _method() -> list:
    return [("p", text) for text in messages.REPORT_METHOD]


# --- renderers ---------------------------------------------------------------------
def _md_cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _md_blocks(blocks: list, level: int) -> list[str]:
    out: list[str] = []
    for block in blocks:
        kind = block[0]
        if kind == "p":
            out += [block[1], ""]
        elif kind == "h":
            out += [f"{'#' * (level + 1)} {block[1]}", ""]
        elif kind == "ul":
            out += [f"- {t}" for t in block[1]] + [""]
        elif kind == "table":
            out += ["| " + " | ".join(_md_cell(h) for h in block[1]) + " |",
                    "|" + "---|" * len(block[1])]
            out += ["| " + " | ".join(_md_cell(c) for c in row) + " |" for row in block[2]] + [""]
        elif kind == "details":
            for title, inner in block[1]:
                out += [f"{'#' * (level + 1)} {title}", ""] + _md_blocks(inner, level + 1)
    return out


def render_markdown(data: dict) -> str:
    out = [f"# {messages.REPORT_DOC_TITLE.format(id=data['id'], date=messages.format_date(data['run_at']))}", ""]
    for _, title, blocks in build_document(data):
        out += [f"## {title}", ""] + _md_blocks(blocks, 2)
    return "\n".join(out).rstrip() + "\n"


CSS = """
:root{color-scheme:light dark;--bg:#fff;--fg:#1c1f23;--muted:#5b6470;--line:#d5dae0;--soft:#f3f5f7;--accent:#0b5cad}
@media (prefers-color-scheme:dark){:root{--bg:#14171a;--fg:#e6e8ea;--muted:#9aa4af;--line:#323941;--soft:#1d2226;--accent:#6cb2ff}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:60rem;margin:0 auto;padding:1rem}
h1{font-size:1.5rem;margin:.5rem 0 1rem}
h2{font-size:1.2rem;margin:2rem 0 .5rem;border-bottom:1px solid var(--line);padding-bottom:.25rem}
h3{font-size:1rem;margin:1.25rem 0 .25rem;color:var(--accent)}
ul{padding-left:1.25rem}
.wrap{overflow-x:auto;margin:.5rem 0}
table{border-collapse:collapse;width:100%;font-size:.9rem}
th,td{border:1px solid var(--line);padding:.35rem .5rem;text-align:left;vertical-align:top}
th{background:var(--soft)}
details{border:1px solid var(--line);border-radius:.4rem;margin:.5rem 0;padding:.25rem .75rem;background:var(--soft)}
summary{cursor:pointer;font-weight:600;padding:.4rem 0}
.warnings{border-left:4px solid #c77700;padding-left:.75rem}
footer{color:var(--muted);font-size:.85rem;margin:2rem 0 1rem}
"""


def _html_blocks(blocks: list) -> str:
    esc, out = html.escape, []
    for block in blocks:
        kind = block[0]
        if kind == "p":
            out.append(f"<p>{esc(block[1])}</p>")
        elif kind == "h":
            out.append(f"<h3>{esc(block[1])}</h3>")
        elif kind == "ul":
            out.append("<ul>" + "".join(f"<li>{esc(t)}</li>" for t in block[1]) + "</ul>")
        elif kind == "table":
            head = "".join(f"<th>{esc(h)}</th>" for h in block[1])
            body = "".join("<tr>" + "".join(f"<td>{esc(str(c))}</td>" for c in row) + "</tr>" for row in block[2])
            out.append(f'<div class="wrap"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')
        elif kind == "details":
            out += [f"<details><summary>{esc(title)}</summary>{_html_blocks(inner)}</details>"
                    for title, inner in block[1]]
    return "\n".join(out)


def render_html(data: dict) -> str:
    title = html.escape(messages.REPORT_DOC_TITLE.format(id=data["id"], date=messages.format_date(data["run_at"])))
    sections = "\n".join(
        f'<section id="{key}"' + (' class="warnings"' if key == "warnings" else "") + ">"
        f"<h2>{html.escape(t)}</h2>\n{_html_blocks(blocks)}</section>"
        for key, t, blocks in build_document(data))
    return (f'<!doctype html>\n<html lang="pt-BR">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{title}</title>\n'
            f"<style>{CSS}</style>\n</head>\n<body>\n<main>\n<h1>{title}</h1>\n{sections}\n"
            f"<footer>{html.escape(messages.REPORT_HTML_FOOTER.format(id=data['id']))}</footer>\n"
            f"</main>\n</body>\n</html>\n")


# --- files ---------------------------------------------------------------------------
def write_report(conn: sqlite3.Connection, rec_id: int, out_dir: Path | None = None) -> tuple[Path, Path]:
    """Write <name>.md and <name>.html; never overwrites (adds _2, _3, ... on collision)."""
    data = load(conn, rec_id)
    out_dir = Path(out_dir or REPORTS_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    base = f"aporte_{data['run_at'][:10]}_{data['id']}"
    n, stem = 1, base
    while (out_dir / f"{stem}.md").exists() or (out_dir / f"{stem}.html").exists():
        n += 1
        stem = f"{base}_{n}"
    md, page = out_dir / f"{stem}.md", out_dir / f"{stem}.html"
    # "x" mode: fail instead of overwriting if another process created the file meanwhile
    with open(md, "x", encoding="utf-8", newline="\n") as f:
        f.write(render_markdown(data))
    with open(page, "x", encoding="utf-8", newline="\n") as f:
        f.write(render_html(data))
    return md, page


def history(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT r.id, r.run_at, r.contribution_cents, "
        "(SELECT COUNT(*) FROM recommendation_lines l WHERE l.recommendation_id = r.id "
        " AND l.kind IN ('buy', 'class_value')) AS n FROM recommendations r ORDER BY r.id")
    return [dict(r) for r in rows]
