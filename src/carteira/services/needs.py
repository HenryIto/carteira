"""Candidate needs: where the portfolio needs new candidates (shared by `carteira candidate needs` and the UI)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from .. import allocation, db, messages, needs

ClassNeed = needs.ClassNeed               # re-exported for the UI (pages never import core modules)


@dataclass(frozen=True)
class NeedsReport:
    classes: tuple[needs.ClassNeed, ...]
    total_cents: int
    analysis_run_id: int | None
    analysis_run_at: str | None
    config: needs.NeedsConfig
    min_score: float                      # eligibility thresholds of config/allocation.toml (shown as sources)
    min_coverage: float

    def source(self, code: str) -> str:
        """pt-BR source line of a signal (where each number came from)."""
        return messages.format_need_source(code, self.analysis_run_id, self.analysis_run_at, self.config.min_gap_pp,
                                           self.min_score, self.min_coverage)

    @property
    def empty(self) -> bool:
        """No class with a target: nothing to diagnose."""
        return not self.classes


def _holdings(conn: sqlite3.Connection, assets: list[allocation.Asset]) -> list[needs.Holding]:
    value = {a.asset_id: a.value_cents for a in assets if a.has_position}
    out = []
    for r in db.latest_positions(conn):
        if r["asset_id"] not in value:
            continue
        out.append(needs.Holding(r["ticker"] or r["name"], r["asset_class"], value[r["asset_id"]],
                                 {"sector": r["sector"], "issuer": r["issuer"], "index": r["index_type"]}))
    return out


def diagnose(conn: sqlite3.Connection, today: date | None = None, cfg: needs.NeedsConfig | None = None,
             alloc_cfg: allocation.AllocConfig | None = None) -> NeedsReport:
    cfg = cfg or needs.load_config()
    alloc_cfg = alloc_cfg or allocation.load_config()
    price_days, _ = db.get_stale_thresholds()
    assets = allocation.load_assets(conn, today or date.today(), price_days)
    eligible: dict[str, list[str]] = {}
    for a in assets:
        if allocation.decide(a, alloc_cfg).eligible:
            eligible.setdefault(a.asset_class, []).append(a.label)
    holdings = _holdings(conn, assets)
    run = conn.execute("SELECT id, run_at FROM analysis_runs ORDER BY id DESC LIMIT 1").fetchone()
    classes = needs.diagnose(holdings, db.get_targets(conn), eligible, cfg)
    return NeedsReport(tuple(classes), sum(h.value_cents for h in holdings),
                       run["id"] if run else None, run["run_at"] if run else None, cfg,
                       float(alloc_cfg.min_score), float(alloc_cfg.min_coverage))
