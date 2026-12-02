"""Serializes the live analyze + allocation outputs of a DB, to prove a refactor changed nothing."""

from __future__ import annotations

import json
from pathlib import Path

from carteira import allocation
from carteira.analysis import runner
from carteira.analysis.config import load_analyst
from carteira.analysis.registry import ANALYST_ORDER

GOLDEN = Path(__file__).parent / "fixtures" / "backtest_live_golden.json"


def _clean(value):
    return round(value, 9) if isinstance(value, float) else value


def live_snapshot(conn, today) -> dict:
    out: dict = {"scores": [], "plan": None}
    for name in ANALYST_ORDER:
        run_id, _ = runner.analyze(conn, load_analyst(name), today=today)
        for s in runner.run_scores(conn, run_id):
            out["scores"].append({
                "analyst": name, "ticker": s["ticker"], "set": s["criteria_set"],
                "total": _clean(s["total_score"]), "coverage": _clean(s["coverage"]),
                "status": s["status"], "reason": s["reason"],
                "criteria": [{k: _clean(c[k]) for k in ("name", "input_value", "score", "weight",
                                                         "indicator_id", "source_page", "source_note", "stale")}
                             for c in runner.criteria_of(conn, s["id"])],
                "alerts": [[a["code"], a["message"]] for a in runner.alerts_of(conn, s["id"])],
            })
    plan = allocation.run(conn, 500_000, allocation.load_config(), today)
    out["plan"] = {
        "portfolio": plan.portfolio_cents,
        "lines": [[ln.label, ln.asset_class, ln.kind, ln.units, ln.amount_cents, _clean(ln.score),
                   json.dumps(list(ln.reasons), sort_keys=True)] for ln in plan.lines],
        "decisions": [[d.asset.label, d.eligible, [c for c, _ in d.reasons], d.asset.value_cents,
                       d.asset.price_cents, d.asset.stale] for d in plan.decisions],
        "stale": list(plan.stale_assets),
    }
    return json.loads(json.dumps(out))
