"""Command line interface (argparse)."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

from . import allocation, collectors, db, inbox, messages, needs, report, validation
from .services import candidates, contribution, data_status, identifiers, importing, portfolio
from .services import needs as needs_service
from .services import universe as universe_service
from .services import universe_rank as rank_service
from .services import targets as targets_service
from .ui import context as ui_context
from .analysis import runner as analysis_runner
from .analysis.config import ConfigError, load_analyst
from .analysis.registry import ANALYST_ORDER, SPECS
from .backtest import engine as bt_engine
from .backtest import report as bt_report
from .extractors import runner


def _pct(part: int, total: int) -> Decimal:
    return portfolio.share_pct(part, total)


def _table(headers: list[str], rows: list[list[str]], indent: str = "  ") -> list[str]:
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]

    def fmt(cells: list[str]) -> str:
        return indent + "  ".join(c.ljust(w) for c, w in zip(cells, widths)).rstrip()

    return [fmt(headers)] + [fmt(r) for r in rows]


def cmd_import(args: argparse.Namespace, conn) -> int:
    path = Path(args.file)
    result = importing.import_portfolio(conn, path)
    if result.fatal:
        print(messages.ERR_PREFIX.format(message=result.fatal))
        return 1
    print(messages.IMPORT_DONE.format(count=result.imported, path=path))
    if result.errors:
        print(messages.IMPORT_ERRORS_HEADER.format(count=len(result.errors)))
        for line, message in result.errors:
            print(messages.IMPORT_ERROR_LINE.format(line=line, message=message))
        return 1
    return 0


def cmd_show(args: argparse.Namespace, conn) -> int:
    data = portfolio.holdings(conn)
    if not data.positions:
        print(messages.SHOW_EMPTY)
        return 0

    print(messages.SHOW_TITLE)
    for c in data.classes:
        print()
        print(messages.SHOW_CLASS_LINE.format(
            label=messages.CLASS_LABELS[c.asset_class],
            value=messages.format_brl(c.value_cents),
            current=messages.format_decimal(c.current_pct),
            target=messages.SHOW_TARGET_NOT_SET if c.target_bp is None
            else messages.format_decimal(Decimal(c.target_bp) / 100),
        ))
        if not c.positions:
            print(messages.SHOW_NO_POSITIONS)
        elif c.asset_class == "fixed_income":
            print("\n".join(_table(
                [messages.HDR_NAME, messages.HDR_ISSUER, messages.HDR_RATE,
                 messages.HDR_MATURITY, messages.HDR_INVESTED],
                [[p.name, p.issuer,
                  f"{messages.format_decimal(p.rate)}% {p.index_type}",
                  p.maturity_date, messages.format_brl(p.value_cents)] for p in c.positions])))
        else:
            print("\n".join(_table(
                [messages.HDR_TICKER, messages.HDR_NAME, messages.HDR_QUANTITY,
                 messages.HDR_AVG_PRICE, messages.HDR_VALUE],
                [[p.ticker, p.name, messages.format_quantity(p.quantity),
                  messages.format_brl(p.avg_price_cents), messages.format_brl(p.value_cents)]
                 for p in c.positions])))

    print()
    print(messages.SHOW_TOTAL.format(total=messages.format_brl(data.total_cents)))
    if data.target_sum_bp != 10000:
        print(messages.SHOW_TARGETS_SUM_WARNING.format(
            total=messages.format_decimal(Decimal(data.target_sum_bp) / 100)))
    return 0


def _print_outcome(outcome) -> int:
    print(outcome.message if outcome.ok else messages.ERR_PREFIX.format(message=outcome.message))
    return 0 if outcome.ok else 1


def cmd_set_target(args: argparse.Namespace, conn) -> int:
    if args.asset_class.lower() not in db.ASSET_CLASSES:
        print(messages.ERR_PREFIX.format(message=messages.ERR_UNKNOWN_CLASS_CLI.format(
            value=args.asset_class, allowed=", ".join(db.ASSET_CLASSES))))
        return 1
    return _print_outcome(targets_service.set_target(conn, args.asset_class, args.pct))


def cmd_update(args: argparse.Namespace, conn) -> int:
    print(messages.UPDATE_TITLE)
    failures = 0
    for result in collectors.run(conn, only=args.only):
        label = messages.UPDATE_LABELS[result.name]
        if result.failures:
            print(messages.UPDATE_FAIL_LINE.format(label=label, added=result.added))
            for detail in result.failures:
                print(messages.UPDATE_FAIL_DETAIL.format(detail=detail))
        else:
            print(messages.UPDATE_OK_LINE.format(label=label, added=result.added))
        for detail in result.warnings:
            print(messages.UPDATE_WARN_LINE.format(detail=detail))
        failures += len(result.failures)
    print(messages.UPDATE_SUMMARY_FAIL.format(count=failures) if failures
          else messages.UPDATE_SUMMARY_OK)
    return 1 if failures else 0


def cmd_set_id(args: argparse.Namespace, conn) -> int:
    return _print_outcome(identifiers.set_ids(conn, args.ticker, args.cnpj, args.cvm_code))


def status_rows(conn, today: date, price_days: int, cvm_days: int) -> list[list[str]]:
    """One row per asset: ticker, last price, last CVM report, flags."""
    def cell(day: str | None, applicable: bool) -> str:
        if not applicable:
            return messages.STATUS_NOT_APPLICABLE
        return day if day is not None else messages.STATUS_NO_DATA

    return [[r.label, cell(r.last_price, r.price_applicable), cell(r.last_cvm, r.cvm_applicable),
             messages.STATUS_STALE if r.stale else ""]
            for r in data_status.status(conn, today, price_days, cvm_days).rows]


def cmd_status(args: argparse.Namespace, conn, today: date | None = None) -> int:
    rows = status_rows(conn, today or date.today(), *db.get_stale_thresholds())
    if not rows:
        print(messages.STATUS_EMPTY)
        return 0
    price_days, cvm_days = db.get_stale_thresholds()
    print(messages.STATUS_TITLE.format(price_days=price_days, cvm_days=cvm_days))
    print("\n".join(_table([messages.HDR_TICKER, messages.HDR_LAST_PRICE, messages.HDR_LAST_CVM, ""], rows)))
    stale = sum(1 for r in rows if r[3])
    print(messages.STATUS_SUMMARY_STALE.format(count=stale) if stale else messages.STATUS_SUMMARY_OK)
    return 0


def _print_inbox_summary(summary: inbox.Summary) -> None:
    if summary.total == 0 and not summary.skipped:
        print(messages.INBOX_EMPTY)
        return
    if summary.total:
        print(messages.INBOX_SUMMARY.format(
            total=summary.total, identified=summary.identified,
            needs_review=summary.needs_review, duplicates=summary.duplicates))
    for name in summary.skipped:
        print(messages.INBOX_SKIPPED.format(name=name))


def cmd_inbox(args: argparse.Namespace, conn) -> int:
    _print_inbox_summary(inbox.process_inbox(conn))
    return 0


def cmd_watch(args: argparse.Namespace, conn, sleep=time.sleep) -> int:
    seconds = db.get_poll_seconds()
    print(messages.WATCH_START.format(path=inbox.DATA_DIR / "inbox", seconds=seconds))
    try:
        while True:
            summary = inbox.process_inbox(conn)
            if summary.total or summary.skipped:
                _print_inbox_summary(summary)
            sleep(seconds)
    except KeyboardInterrupt:
        print(messages.WATCH_STOP)
    return 0


def cmd_documents(args: argparse.Namespace, conn) -> int:
    docs = inbox.list_documents(conn, args.status)
    if not docs:
        print(messages.DOCS_EMPTY)
        return 0
    print("\n".join(_table(
        [messages.HDR_ID, messages.HDR_FILE, messages.HDR_ASSET, messages.HDR_REFERENCE,
         messages.HDR_STATUS, messages.HDR_REASON],
        [[str(d["id"]), d["original_filename"], d["ticker"] or messages.STATUS_NOT_APPLICABLE,
          d["reference_month"] or messages.STATUS_NOT_APPLICABLE,
          messages.DOC_STATUS_LABELS[d["status"]], d["reason"] or ""] for d in docs])))
    return 0


def _print_validation(conn) -> None:
    result = validation.validate_pending(conn)
    total = result.valid + result.needs_review
    if total == 0:
        print(messages.VALIDATE_NONE)
        return
    print(messages.VALIDATE_SUMMARY.format(total=total, valid=result.valid,
                                           needs_review=result.needs_review, issues=result.issues))
    if result.needs_review:
        print(messages.VALIDATE_HINT)


def cmd_validate(args: argparse.Namespace, conn) -> int:
    _print_validation(conn)
    return 0


def cmd_review(args: argparse.Namespace, conn) -> int:
    parts = args.action or []
    if parts:
        action, rest = parts[0], parts[1:]
        try:
            if action in ("approve", "reject") and len(rest) == 1:
                indicator_id = int(rest[0])
                (validation.approve if action == "approve" else validation.reject)(conn, indicator_id)
                print((messages.REVIEW_APPROVED if action == "approve"
                       else messages.REVIEW_REJECTED).format(id=indicator_id))
                return 0
            if action == "set" and len(rest) == 2:
                indicator_id = int(rest[0])
                validation.set_value(conn, indicator_id, rest[1])
                row = conn.execute("SELECT value, original_value, unit FROM indicators WHERE id = ?",
                                   (indicator_id,)).fetchone()
                print(messages.REVIEW_SET.format(
                    id=indicator_id, value=messages.format_indicator(row["value"], row["unit"]),
                    original=messages.format_indicator(row["original_value"], row["unit"])))
                return 0
        except ValueError as exc:  # ReviewError, or a non-numeric id
            msg = str(exc) if isinstance(exc, validation.ReviewError) else messages.REVIEW_USAGE
            print(messages.ERR_PREFIX.format(message=msg))
            return 1
        print(messages.ERR_PREFIX.format(message=messages.REVIEW_USAGE))
        return 1

    rows = validation.list_review(conn)
    if not rows:
        print(messages.REVIEW_NONE)
        return 0
    print(messages.REVIEW_TITLE.format(count=len(rows)))
    for r in rows:
        print(messages.REVIEW_ITEM.format(
            id=r["id"], ticker=r["label"], reference=r["reference_month"] or messages.STATUS_NOT_APPLICABLE,
            name=messages.INDICATOR_LABELS.get(r["name"], r["name"]),
            value=messages.format_indicator(r["value"], r["unit"])))
        print(messages.REVIEW_ITEM_ISSUE.format(issue=r["issues"] or ""))
        print(messages.REVIEW_ITEM_SOURCE.format(
            page=r["source_page"] or messages.STATUS_NOT_APPLICABLE,
            snippet=r["source_snippet"] or messages.STATUS_NOT_APPLICABLE))
    print(messages.REVIEW_HINT)
    return 0


def cmd_extract(args: argparse.Namespace, conn) -> int:
    summary = runner.run_pending(conn)
    total = summary.extracted + len(summary.failed)
    if total == 0:
        print(messages.EXTRACT_NONE)
    else:
        print(messages.EXTRACT_SUMMARY.format(total=total, extracted=summary.extracted,
                                              failed=len(summary.failed)))
        for name, reason in summary.failed:
            print(messages.EXTRACT_FAIL_LINE.format(name=name, reason=reason))
    _print_validation(conn)
    return 1 if summary.failed else 0


def cmd_indicators(args: argparse.Namespace, conn) -> int:
    rows = runner.latest_indicators(conn, args.ticker)
    if not rows:
        print(messages.INDICATORS_NONE.format(ticker=args.ticker))
        return 0
    print(messages.INDICATORS_TITLE.format(
        ticker=args.ticker, reference=rows[0]["reference_month"] or messages.STATUS_NOT_APPLICABLE))
    print("\n".join(_table(
        [messages.HDR_ID, messages.HDR_INDICATOR, messages.HDR_VALUE_COL, messages.HDR_VALIDATION,
         messages.HDR_PAGE, messages.HDR_SNIPPET],
        [[str(r["id"]), messages.INDICATOR_LABELS.get(r["name"], r["name"]),
          messages.format_indicator(r["value"], r["unit"]),
          messages.VALIDATION_STATUS_LABELS[r["validation_status"]],
          str(r["source_page"]) if r["source_page"] else messages.STATUS_NOT_APPLICABLE,
          r["source_snippet"] or messages.STATUS_NOT_APPLICABLE] for r in rows])))
    return 0


def _fmt_score(value: float | None) -> str:
    return messages.format_decimal(value, 1) if value is not None else messages.STATUS_NOT_APPLICABLE


def _status_label(score) -> str:
    if score["reason"]:
        return messages.REASON_LABELS[score["reason"]]
    return messages.SCORE_STATUS_LABELS[score["status"]]


def _print_ranking(conn, class_name: str, run_id: int) -> None:
    scores = analysis_runner.run_scores(conn, run_id)
    print(messages.ANALYZE_TITLE.format(class_name=class_name, run=run_id, count=len(scores)))
    rows = []
    for rank, s in enumerate(scores, 1):
        alert_codes = [messages.ALERT_SHORT[a["code"]] for a in analysis_runner.alerts_of(conn, s["id"])]
        rows.append([str(rank), s["ticker"], s["sector"] or messages.STATUS_NOT_APPLICABLE,
                     _fmt_score(s["total_score"]),
                     f"{messages.format_decimal(s['coverage'] * 100, 0)}%",
                     _status_label(s),
                     ", ".join(alert_codes) or messages.NO_ALERTS_SHORT])
    print("\n".join(_table([messages.HDR_RANK, messages.HDR_TICKER, messages.HDR_SECTOR,
                            messages.HDR_SCORE, messages.HDR_COVERAGE, messages.HDR_STATUS,
                            messages.HDR_ALERTS], rows)))


def cmd_analyze(args: argparse.Namespace, conn) -> int:
    if args.ticker:
        asset = analysis_runner.find_asset(conn, args.ticker)
        if asset is None:
            print(messages.ANALYZE_NONE)
            return 0
        classes = {asset["asset_class"]}
    else:
        classes = set(db.ASSET_CLASSES)
    for name in ANALYST_ORDER:
        spec = SPECS[name]
        if spec.asset_class not in classes:
            continue
        class_name = messages.ANALYZE_CLASS_NAMES[spec.asset_class]
        try:
            analyst = load_analyst(name)
        except ConfigError as exc:
            print(messages.ANALYSIS_CONFIG_ERROR.format(detail=exc), file=sys.stderr)
            return 1
        run_id, score_ids = analysis_runner.analyze(conn, analyst, args.ticker)
        if not score_ids:
            print(messages.ANALYZE_CLASS_EMPTY.format(class_name=class_name))
        else:
            _print_ranking(conn, class_name, run_id)
        print()
    if "fund" in classes:
        funds = analysis_runner.class_assets(conn, "fund", args.ticker)
        if funds:
            print(messages.ANALYZE_FUNDS_TITLE.format(count=len(funds)))
            print("\n".join(_table(
                [messages.HDR_TICKER, messages.HDR_SCORE, messages.HDR_STATUS],
                [[f["ticker"] or f["name"], messages.STATUS_NOT_APPLICABLE,
                  messages.NOT_RATED_UNSUPPORTED_CLASS] for f in funds])))
            print()
    print(messages.ANALYZE_PLACEHOLDER)
    return 0


def cmd_set_fi(args: argparse.Namespace, conn) -> int:
    asset = analysis_runner.find_asset(conn, args.asset)
    if asset is None or asset["asset_class"] != "fixed_income":
        print(messages.ERR_PREFIX.format(message=messages.SET_FI_NOT_FOUND.format(key=args.asset)))
        return 1
    if args.rating is None and args.fgc is None and args.liquidity is None:
        print(messages.ERR_PREFIX.format(message=messages.SET_FI_NOTHING))
        return 1
    fgc = None
    if args.fgc is not None:
        fgc = {"sim": True, "nao": False, "não": False}.get(args.fgc.lower())
        if fgc is None:
            print(messages.ERR_PREFIX.format(message=messages.SET_FI_BAD_FGC))
            return 1
    if not db.set_fixed_income_fields(conn, asset["id"], args.rating, fgc, args.liquidity):
        print(messages.ERR_PREFIX.format(message=messages.SET_FI_NO_POSITION.format(key=args.asset)))
        return 1
    print(messages.SET_FI_DONE.format(name=asset["name"]))
    return 0


def cmd_explain(args: argparse.Namespace, conn) -> int:
    score = analysis_runner.latest_score(conn, args.ticker)
    if score is None:
        print(messages.EXPLAIN_NONE.format(ticker=args.ticker))
        return 0
    print(messages.EXPLAIN_TITLE.format(
        ticker=score["ticker"], run=score["run_id"], run_at=score["run_at"],
        criteria_set=score["criteria_set"] or messages.STATUS_NOT_APPLICABLE,
        config_hash=score["config_hash"][:8]))
    print(messages.EXPLAIN_TOTAL.format(
        score=_fmt_score(score["total_score"]),
        coverage=f"{messages.format_decimal(score['coverage'] * 100, 0)}%",
        status=_status_label(score)))
    if score["status"] == "no_criteria_set":
        print(messages.EXPLAIN_NO_SET.format(sector=score["sector"] or messages.STATUS_NOT_APPLICABLE))
    rows = []
    for c in analysis_runner.criteria_of(conn, score["id"]):
        label = messages.CRITERION_LABELS.get(c["input_name"], c["input_name"])
        if c["input_value"] is not None:
            value = messages.format_decimal(c["input_value"])
        else:
            value = messages.EXPLAIN_STALE if c["stale"] else messages.EXPLAIN_NO_DATA
        if c["document"] and c["source_page"]:
            source = messages.EXPLAIN_SOURCE_DOC.format(document=c["document"], page=c["source_page"])
        elif c["document"]:
            source = messages.EXPLAIN_SOURCE_DOC_NO_PAGE.format(document=c["document"])
        else:
            source = messages.STATUS_NOT_APPLICABLE
        rows.append([label, value, _fmt_score(c["score"]), messages.format_decimal(c["weight"], 0),
                     source])
        if c["source_note"]:
            rows.append(["", "", "", "", "  " + c["source_note"]])
    if rows:
        print("\n".join(_table([messages.HDR_CRITERION, messages.HDR_VALUE_COL,
                                messages.HDR_SCORE_CRIT, messages.HDR_WEIGHT, messages.HDR_SOURCE],
                               rows)))
    alert_rows = analysis_runner.alerts_of(conn, score["id"])
    if alert_rows:
        print(messages.EXPLAIN_ALERTS_TITLE)
        for a in alert_rows:
            print(f"  - {a['message']}")
    else:
        print(messages.EXPLAIN_NO_ALERTS)
    print(messages.ANALYZE_PLACEHOLDER)
    return 0


def cmd_candidate(args: argparse.Namespace, conn) -> int:
    if args.action == "needs":
        return cmd_needs(conn)
    if not args.ticker:
        print(messages.ERR_PREFIX.format(message=messages.CANDIDATE_TICKER_REQUIRED))
        return 1
    if args.action == "remove":
        return _print_outcome(candidates.remove_candidate(conn, args.ticker))
    return _print_outcome(candidates.add_candidate(conn, args.ticker, args.asset_class, args.name, args.sector))


def _fmt_reason(line: "allocation.Line") -> str:
    return messages.format_line_reason(line.kind, line.reasons[0])


def _fmt_exclusion(code: str, params: dict) -> str:
    return messages.format_exclusion(code, params)


def _print_plan(plan: "allocation.Plan", cfg: "allocation.AllocConfig", explain: bool) -> None:
    brl = messages.format_brl
    if plan.stale_warning:
        print(messages.APORTE_STALE_WARNING.format(
            share=messages.format_decimal(float(plan.stale_share) * 100, 0), count=len(plan.stale_assets),
            total=len(plan.decisions), limit=messages.format_decimal(float(cfg.max_stale_share) * 100, 0)))
        print("\n".join(messages.APORTE_STALE_ITEM.format(label=x) for x in plan.stale_assets))
        print()
    print(messages.APORTE_TITLE.format(
        contribution=brl(plan.contribution_cents), portfolio=brl(plan.portfolio_cents),
        after=brl(plan.portfolio_cents + plan.contribution_cents)))
    print()
    print(messages.APORTE_CLASS_TITLE)
    print("\n".join(_table(
        [messages.HDR_CLASS, messages.HDR_TARGET, messages.HDR_CURRENT, messages.HDR_BUDGET],
        [[messages.CLASS_LABELS[c.asset_class], f"{messages.format_decimal(Decimal(c.target_bp) / 100)}%",
          f"{messages.format_decimal(_pct(c.value_cents, plan.portfolio_cents))}%", brl(c.final_budget_cents)]
         for c in plan.classes if c.target_bp or c.budget_cents])))
    if explain:
        print()
        print(messages.EXPLAIN_CLASS_TITLE)
        print("\n".join(_table(
            [messages.HDR_CLASS, messages.HDR_TARGET, messages.HDR_CURRENT, messages.HDR_TARGET_AFTER,
             messages.HDR_GAP, messages.HDR_BUDGET, messages.HDR_REASON],
            [[messages.CLASS_LABELS[c.asset_class], f"{messages.format_decimal(Decimal(c.target_bp) / 100)}%",
              brl(c.value_cents), brl(c.target_value_cents), brl(c.gap_cents), brl(c.budget_cents),
              messages.BASIS_LABELS[c.basis]] for c in plan.classes if c.target_bp or c.value_cents])))
        for c in plan.classes:
            if c.budget_cents != c.final_budget_cents:
                print(messages.EXPLAIN_CLASS_MOVED.format(
                    class_name=messages.CLASS_LABELS[c.asset_class], amount=brl(c.budget_cents)))
    print()
    print(messages.APORTE_LINES_TITLE)
    buys = [ln for ln in plan.lines if ln.kind in ("buy", "class_value")]
    if buys:
        print("\n".join(_table(
            [messages.HDR_TICKER, messages.HDR_CLASS, messages.HDR_UNITS, messages.HDR_AMOUNT,
             messages.HDR_SCORE, messages.HDR_REASON],
            [[ln.label, messages.CLASS_LABELS[ln.asset_class],
              messages.APORTE_CLASS_VALUE_NOTE if ln.kind == "class_value" else str(ln.units),
              brl(ln.amount_cents), messages.format_decimal(ln.score, 1), _fmt_reason(ln)] for ln in buys])))
    else:
        print(messages.APORTE_NO_LINES)
    reserves = [ln for ln in plan.lines if ln.kind == "reserve"]
    if reserves:
        print()
        print(messages.APORTE_RESERVE_TITLE)
        for ln in reserves:
            print("  " + messages.RESERVE_TEXTS[ln.reasons[0]["code"]].format(
                class_name=messages.CLASS_LABELS.get(ln.asset_class, ""), amount=brl(ln.amount_cents)))
    leftovers = [ln for ln in plan.lines if ln.kind == "leftover"]
    if leftovers:
        print()
        print(messages.APORTE_LEFTOVER_TITLE)
        for ln in leftovers:
            print("  " + messages.LEFTOVER_TEXT.format(
                class_name=messages.CLASS_LABELS[ln.asset_class], amount=brl(ln.amount_cents)))
    if explain:
        print()
        print(messages.EXPLAIN_ASSETS_TITLE)
        rows = []
        for d in plan.decisions:
            a = d.asset
            if d.eligible:
                decision = messages.EXPLAIN_INCLUDED
                why = messages.EXPLAIN_ELIGIBLE_OK.format(
                    score=messages.format_decimal(a.score, 1), coverage=messages.format_decimal(a.coverage * 100, 0))
            else:
                decision = messages.EXPLAIN_EXCLUDED
                why = "; ".join(_fmt_exclusion(code, params) for code, params in d.reasons)
            rows.append([a.label, messages.CLASS_LABELS[a.asset_class],
                         brl(a.value_cents) + (" *" if a.approx else "") if a.has_position
                         else messages.EXPLAIN_WITHOUT_POSITION, decision, why])
        print("\n".join(_table([messages.HDR_ASSET, messages.HDR_CLASS, messages.HDR_POSITION,
                                messages.HDR_DECISION, messages.HDR_REASON], rows)))
    if any(d.asset.approx for d in plan.decisions):
        print()
        print(messages.APORTE_APPROX)
    bought = sum(ln.amount_cents for ln in buys)
    print()
    print(messages.APORTE_TOTAL.format(
        bought=brl(bought), reserve=brl(sum(ln.amount_cents for ln in reserves)),
        leftover=brl(sum(ln.amount_cents for ln in leftovers)), contribution=brl(plan.contribution_cents)))


def cmd_needs(conn, today: date | None = None) -> int:
    try:
        report = needs_service.diagnose(conn, today)
    except (needs.NeedsConfigError, allocation.AllocationError) as exc:
        print(messages.ERR_PREFIX.format(message=exc))
        return 1
    print(messages.NEEDS_TITLE)
    if report.empty:
        print(messages.NEEDS_EMPTY)
        return 0
    for c in report.classes:
        print()
        print(messages.NEEDS_CLASS_HEADER.format(class_name=messages.CLASS_LABELS[c.asset_class],
                                                 level=messages.NEEDS_LEVELS[c.level]))
        print(messages.NEEDS_CLASS_SUMMARY.format(
            current=messages.format_pct(c.current_pct), target=messages.format_pct(c.target_pct),
            positions=c.position_count, eligible=len(c.eligible)))
        print(messages.NEEDS_ELIGIBLE_LIST.format(labels=", ".join(c.eligible)) if c.eligible
              else messages.NEEDS_ELIGIBLE_NONE)
        for s in c.signals:
            print(messages.NEEDS_CLI_LINE.format(text=messages.format_need(s.code, s.params)))
            print(messages.NEEDS_CLI_LOOK.format(text=messages.format_need_look_for(s.code, s.params, c.asset_class)))
            print(messages.NEEDS_CLI_SOURCE.format(text=report.source(s.code)))
        if not c.signals:
            print(messages.NEEDS_CLI_LINE.format(text=messages.NEEDS_NOTHING))
    return 0


def cmd_universe(args: argparse.Namespace, conn, limit: int = 200) -> int:
    info = universe_service.summary(conn)
    print(messages.UNIVERSE_TITLE)
    if info.empty:
        print(messages.UNIVERSE_EMPTY)
        return 0
    print(messages.UNIVERSE_SUMMARY.format(
        fiis=info.fii_count, stocks=info.stock_tickers, companies=info.company_count,
        fii_ref=messages.format_date(info.fii_reference), company_ref=messages.format_date(info.company_reference),
        fetched=messages.format_date(info.fetched_at)))
    if info.fii_ambiguous:
        print(messages.UNIVERSE_AMBIGUOUS.format(count=info.fii_ambiguous))
    try:
        items = universe_service.search(conn, args.text or "", args.asset_class, limit=limit)
    except needs.NeedsConfigError as exc:
        print(messages.ERR_PREFIX.format(message=exc))
        return 1
    print()
    for i in items:
        kind = messages.UNIVERSE_CLI_KIND.format(kind=messages.UNIVERSE_FII_TYPES[i.fii_type]) if i.fii_type else ""
        print(messages.UNIVERSE_CLI_LINE.format(ticker=i.ticker, cls=i.asset_class, name=i.name,
                                                group=i.group or messages.UI_NONE, kind=kind))
    if len(items) >= limit:
        print(messages.UNIVERSE_CLI_MORE.format(limit=limit))
    return 0


def cmd_rank(args: argparse.Namespace, conn, provider=None) -> int:
    try:
        asset_class = getattr(args, "asset_class", "fii")
        if args.last:
            run = rank_service.latest(conn, asset_class)
        else:
            if not args.no_prices:
                try:
                    count = rank_service.universe_rank.load_config().shortlist_per_class
                    print(messages.RANK_RUNNING.format(count=count))
                except rank_service.universe_rank.RankConfigError:
                    pass
            run = rank_service.run(conn, asset_class, provider=provider, fetch_prices=not args.no_prices)
    except rank_service.RankError as exc:
        print(messages.ERR_PREFIX.format(message=exc), file=sys.stderr)
        return 1
    if run is None:
        print(messages.RANK_CLI_NONE.format(asset_class=asset_class))
        return 0
    _print_rank(run, args.all, args.detail)
    return 0


def _print_rank(run, show_all: bool, detail: bool) -> None:
    print(messages.RANK_TITLE.format(class_name=messages.ANALYZE_CLASS_NAMES[run.asset_class], run=run.id,
                                     date=messages.format_date(run.run_at)))
    print(messages.RANK_SUMMARY.format(
        ranked=run.ranked, reference=messages.format_date(run.universe_reference),
        analyst=rank_service.ANALYST_FILES[run.asset_class],
        coverage=messages.UI_NONE if run.min_coverage is None else messages.format_pct(run.min_coverage * 100, 0)))
    excluded = [messages.RANK_EXCLUDED_ITEM.format(count=n, reason=messages.RANK_EXCLUSIONS[k])
                for k, n in run.excluded.items() if n]
    if excluded:
        print(messages.RANK_EXCLUDED.format(items="; ".join(excluded)))
    if run.price_failures:
        print(messages.RANK_PRICE_FAILURES.format(count=len(run.price_failures), items="; ".join(run.price_failures)))
    print(messages.RANK_LIMITS[run.asset_class])
    print(messages.ANALYZE_PLACEHOLDER)
    print()
    shown = run.assets if show_all else [a for a in run.assets if a.shortlisted]
    if not shown:
        shown = run.assets
    for pos, a in enumerate(shown, 1):
        score = a.total if a.shortlisted else a.pre_score
        print(messages.RANK_CLI_LINE.format(
            pos=pos, ticker=a.ticker, score=messages.UI_NONE if score is None else messages.format_decimal(score, 1),
            coverage=messages.format_pct(a.coverage * 100, 0), status=messages.RANK_STATUS[a.status],
            kind=messages.RANK_CLI_KIND.format(kind=_rank_kind(run.asset_class, a.kind)) if a.kind else "",
            holding=messages.RANK_CLI_HOLDING.format(holding=messages.RANK_HOLDING[a.holding]) if a.holding else ""))
        if detail:
            for c in a.criteria:
                print(messages.RANK_CLI_CRITERION.format(
                    name=messages.CRITERION_LABELS.get(c.name, c.name),
                    value=messages.UI_NONE if c.value is None else messages.format_decimal(c.value),
                    score=messages.UI_NONE if c.score is None else messages.format_decimal(c.score, 1),
                    weight=messages.format_decimal(c.weight, 0), note=c.note))
    hidden = len(run.assets) - len(shown)
    if hidden:
        print(messages.RANK_CLI_MORE.format(count=hidden))


def _rank_kind(asset_class: str, kind: str) -> str:
    """FII type label, or the stock sector as reported to the CVM."""
    return messages.UNIVERSE_FII_TYPES.get(kind, kind) if asset_class == "fii" else kind


def cmd_aporte(args: argparse.Namespace, conn) -> int:
    try:
        computed = contribution.compute(conn, args.value)
    except contribution.AllocationError as exc:
        print(messages.ERR_PREFIX.format(message=exc), file=sys.stderr)
        return 1
    if computed.empty:
        print(messages.APORTE_NO_ASSETS)
        return 0
    _print_plan(computed.plan, computed.cfg, args.explain)
    rec_id = contribution.save(conn, computed)
    print(messages.APORTE_SAVED.format(id=rec_id))
    if args.report:
        return _write_report(conn, rec_id)
    return 0


def _write_report(conn, rec_id: int) -> int:
    try:
        md, page = contribution.write_report(conn, rec_id)
    except contribution.ReportError as exc:
        print(messages.ERR_PREFIX.format(message=exc), file=sys.stderr)
        return 1
    print(messages.REPORT_FILES.format(md=md, html=page))
    return 0


def cmd_relatorio(args: argparse.Namespace, conn) -> int:
    return _write_report(conn, args.id)


def cmd_historico(args: argparse.Namespace, conn) -> int:
    if args.id is not None:
        try:
            print(report.render_markdown(report.load(conn, args.id)), end="")
        except report.ReportError as exc:
            print(messages.ERR_PREFIX.format(message=exc), file=sys.stderr)
            return 1
        return 0
    rows = report.history(conn)
    if not rows:
        print(messages.HISTORY_EMPTY)
        return 0
    print("\n".join(_table(messages.HISTORY_HEADERS, [
        [str(r["id"]), messages.format_date(r["run_at"]), messages.format_brl(r["contribution_cents"]),
         str(r["n"])] for r in rows])))
    return 0


def cmd_backtest(args: argparse.Namespace, conn) -> int:
    if args.action == "list":
        return _backtest_list(conn)
    try:
        cs = bt_engine.load_config_set(Path(args.config) if args.config else None)
        result = bt_engine.run(conn, cs, args.start, args.end)
    except bt_engine.BacktestError as exc:
        print(messages.ERR_PREFIX.format(message=exc), file=sys.stderr)
        return 1
    run_id = bt_engine.save(conn, cs, result)
    run = bt_engine.load_run(conn, run_id)
    path = bt_report.write_report(run)
    bt_engine.set_report_path(conn, run_id, path)
    print("\n".join(bt_report.limitations(run) + [""] + bt_report.metrics_sections(run)))
    print()
    print(messages.BT_SAVED.format(id=run_id, path=path))
    return 0


def _backtest_list(conn) -> int:
    rows = bt_engine.list_runs(conn)
    if not rows:
        print(messages.BT_LIST_EMPTY)
        return 0

    def sample(metrics: dict, name: str) -> str:
        period = metrics["periods"].get(name)
        if period is None:
            return messages.BT_NO_PERIOD
        return messages.BT_SAMPLE_OK if period["sufficient"] else messages.BT_SAMPLE_SMALL

    table = []
    for r in rows:
        m = json.loads(r["metrics"])
        table.append([str(r["id"]), messages.format_date(r["run_at"]), f"{r['start_month']} a {r['end_month']}",
                      r["config_hash"][:12], sample(m, "calibration"), sample(m, "test"),
                      r["report_path"] or messages.BT_NA])
    print("\n".join(_table(messages.BT_LIST_HEADERS, table)))
    return 0


UI_DEFAULT_PORT = 8501
UI_HOST = "127.0.0.1"


def ui_command(port: int, open_browser: bool) -> list[str]:
    """Streamlit command line for the local UI (bound to 127.0.0.1, no telemetry)."""
    app = Path(__file__).resolve().parent / "ui" / "app.py"
    return [sys.executable, "-m", "streamlit", "run", str(app),
            "--server.address", UI_HOST, "--server.port", str(port),
            "--browser.serverAddress", UI_HOST, "--browser.gatherUsageStats", "false",
            "--server.headless", "false" if open_browser else "true",
            "--global.developmentMode", "false"]


def cmd_ui(args: argparse.Namespace, conn, run=subprocess.run) -> int:
    env = dict(os.environ)
    env[ui_context.DB_ENV] = str(Path(args.db or db.get_db_path()).resolve())
    src = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = os.pathsep.join(p for p in (src, env.get("PYTHONPATH")) if p)
    print(messages.UI_STARTING.format(port=args.port))
    try:
        return run(ui_command(args.port, not args.no_browser), cwd=db.PROJECT_ROOT, env=env).returncode
    except KeyboardInterrupt:
        return 0


def build_parser() -> argparse.ArgumentParser:
    allowed = ", ".join(db.ASSET_CLASSES)
    parser = argparse.ArgumentParser(prog="carteira", description=messages.CLI_DESCRIPTION)
    parser.add_argument("--db", help=messages.CLI_HELP_DB)
    sub = parser.add_subparsers(dest="command", required=True)

    p_import = sub.add_parser("import", help=messages.CLI_HELP_IMPORT)
    p_import.add_argument("file", help=messages.CLI_HELP_IMPORT_FILE)
    p_import.set_defaults(func=cmd_import)

    p_show = sub.add_parser("show", help=messages.CLI_HELP_SHOW)
    p_show.set_defaults(func=cmd_show)

    p_update = sub.add_parser("update", help=messages.CLI_HELP_UPDATE)
    p_update.add_argument("--only", choices=list(collectors.COLLECTORS),
                          help=messages.CLI_HELP_ONLY.format(allowed="|".join(collectors.COLLECTORS)))
    p_update.set_defaults(func=cmd_update)

    p_target = sub.add_parser("set-target", help=messages.CLI_HELP_SET_TARGET)
    p_target.add_argument("asset_class", help=messages.CLI_HELP_CLASS.format(allowed=allowed))
    p_target.add_argument("pct", help=messages.CLI_HELP_PCT)
    p_target.set_defaults(func=cmd_set_target)

    p_id = sub.add_parser("set-id", help=messages.CLI_HELP_SET_ID)
    p_id.add_argument("ticker", help=messages.CLI_HELP_TICKER)
    p_id.add_argument("--cnpj", help=messages.CLI_HELP_CNPJ)
    p_id.add_argument("--cvm-code", help=messages.CLI_HELP_CVM_CODE)
    p_id.set_defaults(func=cmd_set_id)

    p_status = sub.add_parser("status", help=messages.CLI_HELP_STATUS)
    p_status.set_defaults(func=cmd_status)

    sub.add_parser("inbox", help=messages.CLI_HELP_INBOX).set_defaults(func=cmd_inbox)
    sub.add_parser("watch", help=messages.CLI_HELP_WATCH).set_defaults(func=cmd_watch)
    p_docs = sub.add_parser("documents", help=messages.CLI_HELP_DOCUMENTS)
    p_docs.add_argument("--status", choices=list(messages.DOC_STATUS_LABELS),
                        help=messages.CLI_HELP_STATUS_FILTER.format(
                            allowed="|".join(messages.DOC_STATUS_LABELS)))
    p_docs.set_defaults(func=cmd_documents)
    sub.add_parser("extract", help=messages.CLI_HELP_EXTRACT).set_defaults(func=cmd_extract)
    sub.add_parser("validate", help=messages.CLI_HELP_VALIDATE).set_defaults(func=cmd_validate)
    p_rev = sub.add_parser("review", help=messages.CLI_HELP_REVIEW)
    p_rev.add_argument("action", nargs="*", help=messages.CLI_HELP_REVIEW_ACTION)
    p_rev.set_defaults(func=cmd_review)
    p_ind = sub.add_parser("indicators", help=messages.CLI_HELP_INDICATORS)
    p_ind.add_argument("ticker", help=messages.CLI_HELP_TICKER)
    p_ind.set_defaults(func=cmd_indicators)
    p_an = sub.add_parser("analyze", help=messages.CLI_HELP_ANALYZE)
    p_an.add_argument("ticker", nargs="?", help=messages.CLI_HELP_ANALYZE_TICKER)
    p_an.set_defaults(func=cmd_analyze)
    p_fi = sub.add_parser("set-fi", help=messages.CLI_HELP_SET_FI)
    p_fi.add_argument("asset", help=messages.CLI_HELP_SET_FI_ASSET)
    p_fi.add_argument("--rating", help=messages.CLI_HELP_RATING)
    p_fi.add_argument("--fgc", help=messages.CLI_HELP_FGC)
    p_fi.add_argument("--liquidity", choices=list(db.LIQUIDITY_VALUES), help=messages.CLI_HELP_LIQUIDITY)
    p_fi.set_defaults(func=cmd_set_fi)
    p_ex = sub.add_parser("explain", help=messages.CLI_HELP_EXPLAIN)
    p_ex.add_argument("ticker", help=messages.CLI_HELP_EXPLAIN_TICKER)
    p_ex.set_defaults(func=cmd_explain)

    p_cand = sub.add_parser("candidate", help=messages.CLI_HELP_CANDIDATE)
    p_cand.add_argument("action", choices=["add", "remove", "needs"], help=messages.CLI_HELP_CANDIDATE_ACTION)
    p_cand.add_argument("ticker", nargs="?", help=messages.CLI_HELP_CANDIDATE_TICKER)
    p_cand.add_argument("--class", dest="asset_class",
                        help=messages.CLI_HELP_CANDIDATE_CLASS.format(allowed=", ".join(db.ASSET_CLASSES)))
    p_cand.add_argument("--name", help=messages.CLI_HELP_CANDIDATE_NAME)
    p_cand.add_argument("--sector", help=messages.CLI_HELP_CANDIDATE_SECTOR)
    p_cand.set_defaults(func=cmd_candidate)

    p_uni = sub.add_parser("universe", help=messages.CLI_HELP_UNIVERSE)
    p_uni.add_argument("text", nargs="?", help=messages.CLI_HELP_UNIVERSE_TEXT)
    p_uni.add_argument("--class", dest="asset_class", choices=["stock", "fii"], help=messages.CLI_HELP_UNIVERSE_CLASS)
    p_uni.set_defaults(func=cmd_universe)

    p_rank = sub.add_parser("rank", help=messages.CLI_HELP_RANK)
    p_rank.add_argument("--class", dest="asset_class", choices=rank_service.CLASSES, default="fii",
                        help=messages.CLI_HELP_RANK_CLASS)
    p_rank.add_argument("--no-prices", action="store_true", help=messages.CLI_HELP_RANK_NO_PRICES)
    p_rank.add_argument("--last", action="store_true", help=messages.CLI_HELP_RANK_LAST)
    p_rank.add_argument("--all", action="store_true", help=messages.CLI_HELP_RANK_ALL)
    p_rank.add_argument("--detail", action="store_true", help=messages.CLI_HELP_RANK_DETAIL)
    p_rank.set_defaults(func=cmd_rank)

    p_ap = sub.add_parser("aporte", help=messages.CLI_HELP_APORTE)
    p_ap.add_argument("value", help=messages.CLI_HELP_APORTE_VALUE)
    p_ap.add_argument("--explain", action="store_true", help=messages.CLI_HELP_APORTE_EXPLAIN)
    p_ap.add_argument("--report", action="store_true", help=messages.CLI_HELP_APORTE_REPORT)
    p_ap.set_defaults(func=cmd_aporte)
    p_rel = sub.add_parser("relatorio", help=messages.CLI_HELP_RELATORIO)
    p_rel.add_argument("id", type=int, help=messages.CLI_HELP_RELATORIO_ID)
    p_rel.set_defaults(func=cmd_relatorio)
    p_his = sub.add_parser("historico", help=messages.CLI_HELP_HISTORICO)
    p_his.add_argument("id", nargs="?", type=int, help=messages.CLI_HELP_HISTORICO_ID)
    p_his.set_defaults(func=cmd_historico)
    p_bt = sub.add_parser("backtest", help=messages.CLI_HELP_BACKTEST)
    p_bt.add_argument("action", nargs="?", choices=["list"], help=messages.CLI_HELP_BACKTEST_ACTION)
    p_bt.add_argument("--config", help=messages.CLI_HELP_BACKTEST_CONFIG)
    p_bt.add_argument("--start", help=messages.CLI_HELP_BACKTEST_START)
    p_bt.add_argument("--end", help=messages.CLI_HELP_BACKTEST_END)
    p_bt.set_defaults(func=cmd_backtest)
    p_ui = sub.add_parser("ui", help=messages.CLI_HELP_UI)
    p_ui.add_argument("--port", type=int, default=UI_DEFAULT_PORT,
                      help=messages.CLI_HELP_UI_PORT.format(port=UI_DEFAULT_PORT))
    p_ui.add_argument("--no-browser", action="store_true", help=messages.CLI_HELP_UI_NO_BROWSER)
    p_ui.set_defaults(func=cmd_ui)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    conn = db.connect(args.db or db.get_db_path())
    try:
        return args.func(args, conn)
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
