"""Point-in-time scores over a range of months, using the REAL analysts (runner.score_one).

Criteria without any point-in-time value in the whole window (e.g. indicators only extracted
from PDFs of recent months) cannot be tested: they are removed from a COPY of the analyst config
and the remaining weights are renormalized by the unchanged scoring code (score_asset averages
over the criteria present). Nothing is written to the DB.
"""

from __future__ import annotations

import calendar
import dataclasses
import sqlite3
from dataclasses import dataclass, field
from datetime import date

from ..analysis import runner
from ..analysis.config import Analyst
from ..analysis.registry import SPECS
from ..pit import Lags, PointInTime

CriterionKey = tuple[str, str, str]       # (analyst, criteria set, criterion name)


def month_ends(start: str, end: str) -> list[date]:
    """Last day of every month from start to end (both 'YYYY-MM', inclusive)."""
    out = []
    year, month = int(start[:4]), int(start[5:7])
    while (year, month) <= (int(end[:4]), int(end[5:7])):
        out.append(date(year, month, calendar.monthrange(year, month)[1]))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return out


def universe(conn: sqlite3.Connection, analysts: dict[str, Analyst]) -> list[sqlite3.Row]:
    """Every asset in the DB whose class has an analyst (portfolio and candidates alike)."""
    return [a for name in sorted(analysts) for a in runner.class_assets(conn, SPECS[name].asset_class)]


def score_date(conn: sqlite3.Connection, analysts: dict[str, Analyst], assets: list[sqlite3.Row],
               as_of: date, lags: Lags) -> dict[int, runner.ScoreOutcome]:
    pit = PointInTime(as_of, lags)
    by_class = {SPECS[name].asset_class: analyst for name, analyst in analysts.items()}
    return {a["id"]: runner.score_one(conn, by_class[a["asset_class"]], a, as_of, pit=pit) for a in assets}


def criteria_counts(analysts: dict[str, Analyst], assets: list[sqlite3.Row],
                    history: dict[date, dict[int, runner.ScoreOutcome]]) -> dict[CriterionKey, int]:
    """Number of (date, asset) pairs in which each configured criterion had a usable value."""
    counts = {(name, set_name, c.name): 0
              for name, analyst in analysts.items()
              for set_name, criteria in analyst.criteria.items() for c in criteria}
    by_class = {SPECS[name].asset_class: name for name in analysts}
    analyst_of = {a["id"]: by_class[a["asset_class"]] for a in assets}
    for outcomes in history.values():
        for asset_id, outcome in outcomes.items():
            if outcome.result is None:
                continue
            for r in outcome.result.criteria:
                if r.score is not None:
                    counts[(analyst_of[asset_id], outcome.criteria_set, r.criterion.name)] += 1
    return counts


def restrict(analyst: Analyst, untested: set[CriterionKey]) -> Analyst:
    """Copy of the analyst without the untested criteria (the live config is never touched)."""
    criteria = {s: [c for c in cs if (analyst.name, s, c.name) not in untested]
                for s, cs in analyst.criteria.items()}
    return dataclasses.replace(analyst, criteria=criteria)


@dataclass
class ScoreHistory:
    dates: list[date]
    assets: list[sqlite3.Row]
    scores: dict[date, dict[int, runner.ScoreOutcome]] = field(default_factory=dict)
    tested: dict[CriterionKey, int] = field(default_factory=dict)      # criterion -> observations
    untested: list[CriterionKey] = field(default_factory=list)


def score_history(conn: sqlite3.Connection, analysts: dict[str, Analyst], dates: list[date],
                  lags: Lags) -> ScoreHistory:
    """Pass 1: full analysts, to find which criteria have point-in-time data.
    Pass 2: the analysts restricted to testable criteria; these are the scores to evaluate."""
    assets = universe(conn, analysts)
    first = {d: score_date(conn, analysts, assets, d, lags) for d in dates}
    counts = criteria_counts(analysts, assets, first)
    untested = {k for k, n in counts.items() if n == 0}
    if untested:
        restricted = {name: restrict(a, untested) for name, a in analysts.items()}
        scores = {d: score_date(conn, restricted, assets, d, lags) for d in dates}
    else:
        scores = first
    return ScoreHistory(dates, assets, scores,
                        {k: n for k, n in sorted(counts.items()) if n > 0}, sorted(untested))
