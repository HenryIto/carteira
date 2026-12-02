"""pt-BR Markdown report of a stored backtest run. Text lives in messages.py."""

from __future__ import annotations

from pathlib import Path

from .. import db, messages
from . import engine

BACKTESTS_DIR = db.PROJECT_ROOT / "data" / "backtests"


def _pct(value: float | None, places: int = 1) -> str:
    return messages.BT_NA if value is None else messages.format_pct(value * 100, places)


def _num(value: float | None, places: int = 2) -> str:
    return messages.BT_NA if value is None else messages.format_decimal(value, places)


def _brl(value: float | None) -> str:
    return messages.BT_NA if value is None else messages.format_brl(int(round(value)))


def _table(headers: list[str], rows: list[list[str]]) -> list[str]:
    return ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers),
            *["| " + " | ".join(r) + " |" for r in rows]]


def _criterion(key: list) -> str:
    return f"{key[0]}/{key[1]}/{key[2]}"


def limitations(run: dict) -> list[str]:
    p, m = run["params"], run["metrics"]
    out = [messages.BT_LIMITS_TITLE, "", "- " + messages.BT_LIMIT_SURVIVORSHIP]
    for name in engine.PERIODS:
        period = m["periods"].get(name)
        label = messages.BT_PERIOD_LABELS[name]
        if period is None:
            out.append("- " + messages.BT_LIMIT_SAMPLE_NONE.format(period=label))
            continue
        out.append("- " + messages.BT_LIMIT_SAMPLE.format(
            period=label, assets=period["assets"], months=period["months"], min_assets=p["min_assets"],
            min_months=p["min_months"],
            verdict=messages.BT_VERDICT_OK if period["sufficient"] else messages.BT_VERDICT_SMALL))
    untested = m["criteria"]["untested"]
    out.append("- " + (messages.BT_LIMIT_UNTESTED.format(items=", ".join(_criterion(k) for k in untested))
                       if untested else messages.BT_LIMIT_UNTESTED_NONE))
    out.append("- " + messages.BT_LIMIT_LAGS.format(**p["lags"]))
    methods = m["distributions"]["methods"]
    out.append("- " + messages.BT_LIMIT_RETURNS.format(items="; ".join(
        f"{label}: {messages.BT_METHOD_LABELS[method]}" for label, method in sorted(methods.items()))
        or messages.BT_NA))
    gaps = [messages.BT_PERIOD_LABELS[n] for n in engine.PERIODS
            if m["periods"].get(n) and not m["periods"][n]["cdi_covered"]]
    out.append("- " + messages.BT_LIMIT_FIXED.format(
        cdi_gap=messages.BT_LIMIT_CDI_GAP.format(periods=", ".join(gaps)) if gaps else ""))
    targets = {c: v for c, v in m["targets"].items() if v}
    out.append("- " + (messages.BT_LIMIT_TARGETS.format(items=", ".join(
        f"{messages.CLASS_LABELS[c]} {messages.format_pct(v / 100, 2)}" for c, v in sorted(targets.items())))
        if targets else messages.BT_LIMIT_TARGETS_NONE))
    out.append("- " + messages.BT_LIMIT_COSTS)
    out.append("- " + messages.BT_LIMIT_RESTATEMENTS)
    return out


def _rank_items(run: dict, period: dict):
    """(class, horizon, metrics) in display order (stored JSON keys are sorted as text)."""
    for cls in engine.RANKED_CLASSES:
        for h in run["params"]["horizons_months"]:
            r = period["rank"].get(cls, {}).get(str(h))
            if r is not None:
                yield cls, str(h), r


def _period_rows(run: dict):
    for name in engine.PERIODS:
        period = run["metrics"]["periods"].get(name)
        if period is not None:
            yield name, messages.BT_PERIOD_LABELS[name], period


def metrics_sections(run: dict) -> list[str]:
    out = [messages.BT_SPEARMAN_TITLE, "", messages.BT_SPEARMAN_NOTE, ""]
    rows, thirds = [], []
    for _, label, period in _period_rows(run):
        for cls, h, r in _rank_items(run, period):
            s = r["spearman"] or {}
            rows.append([label, messages.CLASS_LABELS[cls], h, _num(s.get("mean")), _num(s.get("median")),
                         _pct(s.get("positive_share"), 0), str(s.get("n", 0))])
            sp = r["spread"] or {}
            thirds.append([label, messages.CLASS_LABELS[cls], h, _pct(r["top"]), _pct(r["bottom"]),
                           _pct(sp.get("mean")), _pct(sp.get("positive_share"), 0), str(sp.get("n", 0))])
    out += _table(messages.BT_SPEARMAN_HEADERS, rows)
    out += ["", messages.BT_THIRDS_TITLE, "", messages.BT_THIRDS_NOTE, ""]
    out += _table(messages.BT_THIRDS_HEADERS, thirds)
    out += ["", messages.BT_SIM_TITLE, "", messages.BT_SIM_NOTE, ""]
    sims = []
    for _, label, period in _period_rows(run):
        for strategy in engine.STRATEGIES:
            s = period["simulation"].get(strategy)
            if s is None:
                continue
            sims.append([label, messages.BT_STRATEGY_LABELS[strategy], _brl(s["invested_cents"]),
                         _brl(s["final_cents"]), _pct(s["total_return"]), _pct(s["annualized"]),
                         _pct(s["max_drawdown"])])
    out += _table(messages.BT_SIM_HEADERS, sims)
    out += ["", messages.BT_READING_TITLE, ""] + reading(run)
    return out


def reading(run: dict) -> list[str]:
    """Factual statements only; none at all for a period whose sample is too small."""
    out = []
    for _, label, period in _period_rows(run):
        if not period["sufficient"]:
            out.append(messages.BT_READING_SMALL.format(period=label, assets=period["assets"],
                                                        months=period["months"]))
            continue
        for cls, h, r in _rank_items(run, period):
            s = r["spearman"]
            if s:
                out.append(messages.BT_READING_RHO.format(
                    period=label, cls=messages.CLASS_LABELS[cls], h=h, mean=_num(s["mean"]),
                    share=_pct(s["positive_share"], 0), n=s["n"]))
        sims = period["simulation"]
        if all(sims.get(k) for k in engine.STRATEGIES):
            out.append(messages.BT_READING_SIM.format(
                period=label, model=_pct(sims["model"]["annualized"]), eq=_pct(sims["equal_eligible"]["annualized"]),
                all=_pct(sims["equal_all"]["annualized"]), cdi=_pct(sims["cdi"]["annualized"])))
    out.append(messages.BT_READING_FOOT)
    return out


def render_markdown(run: dict) -> str:
    p, m = run["params"], run["metrics"]
    lines = [messages.BT_REPORT_TITLE.format(id=run["id"], date=messages.format_date(run["run_at"])), "",
             messages.BT_REPORT_INTRO, ""]
    lines += limitations(run)
    lines += ["", messages.BT_PARAMS_TITLE, "",
              messages.BT_PARAM_PERIOD.format(start=m["start"], end=m["end"], months=m["months"],
                                              test_start=p["test_start"]),
              messages.BT_PARAM_CONTRIB.format(value=messages.format_brl(p["monthly_contribution_cents"]),
                                               horizons=", ".join(str(h) for h in p["horizons_months"])),
              messages.BT_PARAM_FILES.format(hash=run["config_hash"][:12])]
    for f in p["files"]:
        lines.append(messages.BT_PARAM_FILE.format(
            role=f["role"], path=f["path"], sha=f["sha256"][:12],
            kind=messages.BT_FILE_ALT if f["alternative"] else messages.BT_FILE_LIVE))
    lines += [""] + metrics_sections(run)
    lines += ["", messages.BT_CRITERIA_TITLE, ""]
    lines += _table(messages.BT_CRITERIA_HEADERS, [[k[0], k[1], k[2], str(k[3])] for k in m["criteria"]["tested"]])
    if m["criteria"]["untested"]:
        lines += ["", messages.BT_CRITERIA_UNTESTED.format(
            items=", ".join(_criterion(k) for k in m["criteria"]["untested"]))]
    lines += ["", messages.BT_DIST_TITLE, ""]
    compare = m["distributions"]["fii_compare"]
    if compare:
        lines += _table(messages.BT_DIST_HEADERS, [
            [label, messages.format_decimal(cvm / 100, 4), messages.format_decimal(prov / 100, 4),
             messages.format_decimal((prov - cvm) / 100, 4)] for label, cvm, prov in compare])
    else:
        lines.append(messages.BT_DIST_NONE)
    return "\n".join(lines) + "\n"


def write_report(run: dict, out_dir: Path | None = None) -> Path:
    out_dir = Path(out_dir or BACKTESTS_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"backtest_{run['run_at'][:10]}_{run['id']}.md"
    path.write_text(render_markdown(run), encoding="utf-8")
    return path
