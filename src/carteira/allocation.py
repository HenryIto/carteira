"""Contribution allocation: how to split a NEW contribution. Recommends only; never sells.

Deterministic and local: integer cents, Fraction/Decimal arithmetic, explicit tie-breaks (no clock,
no randomness inside `allocate`). Thresholds live in config/allocation.toml. User text is in messages.py.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import tomllib
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from . import db, messages

CONFIG_FILE = Path(__file__).resolve().parents[2] / "config" / "allocation.toml"
FIXED_INCOME = "fixed_income"


class AllocationError(ValueError):
    """Invalid input or configuration (message is pt-BR)."""


# --- configuration ----------------------------------------------------------
@dataclass(frozen=True)
class AllocConfig:
    min_score: Decimal
    min_coverage: Decimal
    blocking_alerts: tuple[str, ...]
    score_exponent: Decimal
    max_pct_per_asset: Fraction          # fraction of the portfolio after the contribution
    max_pct_of_class: Fraction           # fraction of the class after the contribution
    min_order_cents: int
    fallback: str                        # "reserve" | "redistribute"
    max_stale_share: Fraction            # fraction of assets
    config_hash: str = ""


FALLBACK_MODES = ("reserve", "redistribute")
_KEYS = {
    "eligibility": ("min_score", "min_coverage", "blocking_alerts"),
    "split": ("score_exponent", "max_pct_per_asset", "max_pct_of_class"),
    "orders": ("min_order_cents",),
    "fallback": ("mode",),
    "data_guard": ("max_stale_pct",),
}


def _number(raw: dict, section: str, key: str, low: Decimal, high: Decimal) -> Decimal:
    value = raw[section][key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AllocationError(messages.ALLOC_CFG_RANGE.format(key=f"{section}.{key}", low=low, high=high))
    number = Decimal(str(value))
    if not low <= number <= high:
        raise AllocationError(messages.ALLOC_CFG_RANGE.format(key=f"{section}.{key}", low=low, high=high))
    return number


def parse_config(text: str) -> AllocConfig:
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise AllocationError(messages.ALLOC_CFG_INVALID.format(detail=exc)) from None
    for section, keys in _KEYS.items():
        for key in keys:
            if key not in raw.get(section, {}):
                raise AllocationError(messages.ALLOC_CFG_MISSING.format(key=f"{section}.{key}"))
        for key in raw[section]:
            if key not in keys:
                raise AllocationError(messages.ALLOC_CFG_UNKNOWN.format(key=f"{section}.{key}"))
    for section in raw:
        if section not in _KEYS:
            raise AllocationError(messages.ALLOC_CFG_UNKNOWN.format(key=section))
    blocking = raw["eligibility"]["blocking_alerts"]
    if not isinstance(blocking, list) or any(code not in messages.ALERT_TEXTS for code in blocking):
        raise AllocationError(messages.ALLOC_CFG_ALERTS.format(valid=", ".join(messages.ALERT_TEXTS)))
    mode = raw["fallback"]["mode"]
    if mode not in FALLBACK_MODES:
        raise AllocationError(messages.ALLOC_CFG_FALLBACK.format(valid=", ".join(FALLBACK_MODES)))
    order = raw["orders"]["min_order_cents"]
    if isinstance(order, bool) or not isinstance(order, int) or order < 0:
        raise AllocationError(messages.ALLOC_CFG_RANGE.format(key="orders.min_order_cents", low=0, high="∞"))
    pct = Decimal(100)
    return AllocConfig(
        min_score=_number(raw, "eligibility", "min_score", Decimal(0), Decimal(10)),
        min_coverage=_number(raw, "eligibility", "min_coverage", Decimal(0), Decimal(1)),
        blocking_alerts=tuple(blocking),
        score_exponent=_number(raw, "split", "score_exponent", Decimal("0.01"), Decimal(10)),
        max_pct_per_asset=Fraction(_number(raw, "split", "max_pct_per_asset", Decimal("0.01"), pct)) / 100,
        max_pct_of_class=Fraction(_number(raw, "split", "max_pct_of_class", Decimal("0.01"), pct)) / 100,
        min_order_cents=order,
        fallback=mode,
        max_stale_share=Fraction(_number(raw, "data_guard", "max_stale_pct", Decimal(0), pct)) / 100,
        config_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
    )


def load_config(path: Path | None = None) -> AllocConfig:
    path = path or CONFIG_FILE
    if not path.exists():
        raise AllocationError(messages.ALLOC_CFG_NOT_FOUND.format(path=path))
    return parse_config(path.read_text(encoding="utf-8"))


# --- value parsing ----------------------------------------------------------
_BRL_RE = re.compile(r"^(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,2})?$")


def parse_brl(text: str) -> int:
    """'1.500,00' / '1500,5' / '1500' -> cents. '.' is only a thousands separator."""
    cleaned = text.strip().removeprefix("R$").strip()
    if not _BRL_RE.match(cleaned):
        raise AllocationError(messages.ALLOC_BAD_VALUE.format(value=text))
    whole, _, frac = cleaned.partition(",")
    cents = int(whole.replace(".", "")) * 100 + int(frac.ljust(2, "0") or 0)
    if cents <= 0:
        raise AllocationError(messages.ALLOC_VALUE_NOT_POSITIVE)
    return cents


# --- inputs / outputs -------------------------------------------------------
@dataclass(frozen=True)
class Asset:
    asset_id: int
    label: str
    asset_class: str
    has_position: bool
    value_cents: int                      # current position value (0 for candidates without position)
    approx: bool                          # fixed income at invested amount, or no price (cost basis)
    price_cents: int | None
    price_date: str | None
    score: float | None
    coverage: float | None
    status: str | None                    # analysis status; None = never analysed
    run_id: int | None
    alerts: tuple[str, ...] = ()
    stale: bool = False


@dataclass(frozen=True)
class Decision:
    asset: Asset
    eligible: bool
    reasons: tuple[tuple[str, dict], ...] = ()      # exclusion reasons (code, params)


@dataclass(frozen=True)
class ClassPlan:
    asset_class: str
    target_bp: int                        # hundredths of a percent
    value_cents: int
    target_value_cents: int               # target share of the portfolio after the contribution
    gap_cents: int                        # max(0, target - value)
    budget_cents: int                     # share of the contribution before fallback
    final_budget_cents: int               # after fallback/redistribution
    basis: str                            # "gap" | "target" | "none"


@dataclass(frozen=True)
class Line:
    asset_id: int | None
    label: str | None
    asset_class: str | None
    kind: str                             # buy | class_value | reserve | leftover
    units: int | None
    amount_cents: int
    score: float | None = None
    coverage: float | None = None
    reasons: tuple[dict, ...] = ()


@dataclass(frozen=True)
class Plan:
    contribution_cents: int
    portfolio_cents: int                  # current portfolio value (before the contribution)
    classes: tuple[ClassPlan, ...]
    decisions: tuple[Decision, ...]
    lines: tuple[Line, ...]               # buy / class_value / reserve / leftover, in print order
    stale_assets: tuple[str, ...]
    stale_share: Fraction
    stale_warning: bool
    analysis_run_id: int | None

    def lines_of(self, kind: str) -> list[Line]:
        return [line for line in self.lines if line.kind == kind]

    @property
    def total_cents(self) -> int:
        return sum(line.amount_cents for line in self.lines)


# --- arithmetic helpers -----------------------------------------------------
def apportion(total: int, weights: dict) -> dict:
    """Split `total` cents proportionally to `weights` (largest remainder; ties by key). Sums to total."""
    keys = sorted(weights)
    weight_sum = sum(weights.values())
    if total <= 0 or weight_sum <= 0:
        return {k: 0 for k in keys}
    exact = {k: Fraction(total) * weights[k] / weight_sum for k in keys}
    out = {k: int(exact[k]) for k in keys}
    rest = total - sum(out.values())
    for k in sorted(keys, key=lambda k: (-(exact[k] - out[k]), k))[:rest]:
        out[k] += 1
    return out


def split_capped(amount: int, weights: dict, room: dict) -> tuple[dict, int]:
    """Proportional split with per-key caps; excess is redistributed. Returns (alloc, unallocated)."""
    alloc = {k: 0 for k in weights}
    active = {k for k in weights if room[k] > 0}
    remaining = amount
    while active and remaining > 0:
        w = {k: weights[k] for k in active}
        if sum(w.values()) <= 0:
            w = {k: Fraction(1) for k in active}
        share = apportion(remaining, w)
        over = sorted(k for k in active if alloc[k] + share[k] > room[k])
        if not over:
            for k in active:
                alloc[k] += share[k]
            remaining = 0
            break
        for k in over:
            remaining -= room[k] - alloc[k]
            alloc[k] = room[k]
            active.discard(k)
    return alloc, remaining


# --- eligibility ------------------------------------------------------------
def decide(asset: Asset, cfg: AllocConfig) -> Decision:
    reasons: list[tuple[str, dict]] = []
    if asset.asset_class == "fund":
        reasons.append(("class_unsupported", {}))
    elif asset.status is None:
        reasons.append(("no_analysis", {}))
    elif asset.status != "rated" or asset.score is None:
        reasons.append(("not_rated", {}))
    else:
        if Decimal(str(asset.score)) < cfg.min_score:
            reasons.append(("score_below", {"score": asset.score, "min": float(cfg.min_score)}))
        if Decimal(str(asset.coverage)) < cfg.min_coverage:
            reasons.append(("coverage_below", {"coverage": asset.coverage, "min": float(cfg.min_coverage)}))
    for code in asset.alerts:
        if code in cfg.blocking_alerts:
            reasons.append(("blocking_alert", {"code": code}))
    if asset.asset_class not in (FIXED_INCOME, "fund") and not asset.price_cents:
        reasons.append(("no_price", {}))
    return Decision(asset, not reasons, tuple(reasons))


def _rank(assets: list[Asset]) -> list[Asset]:
    return sorted(assets, key=lambda a: (-Decimal(str(a.score)), a.label, a.asset_id))


# --- the allocation ---------------------------------------------------------
def allocate(assets: list[Asset], targets: dict[str, int], contribution_cents: int,
             cfg: AllocConfig) -> Plan:
    portfolio = sum(a.value_cents for a in assets)
    after = portfolio + contribution_cents
    decisions = tuple(decide(a, cfg) for a in sorted(assets, key=lambda a: (a.asset_class, a.label, a.asset_id)))
    eligible: dict[str, list[Asset]] = {c: [] for c in db.ASSET_CLASSES}
    for d in decisions:
        if d.eligible:
            eligible[d.asset.asset_class].append(d.asset)

    # a. class budget
    class_value = {c: sum(a.value_cents for a in assets if a.asset_class == c) for c in db.ASSET_CLASSES}
    gaps = {c: max(Fraction(0), Fraction(targets.get(c, 0) * after, 10000) - class_value[c])
            for c in db.ASSET_CLASSES}
    weights = {c: g for c, g in gaps.items() if g > 0}
    basis = "gap"
    if not weights:
        weights = {c: Fraction(targets[c]) for c in db.ASSET_CLASSES if targets.get(c, 0) > 0}
        basis = "target"
    budgets = apportion(contribution_cents, weights) if weights else {}
    unassigned = 0 if weights else contribution_cents

    # f. fallback for classes without eligible asset
    final = dict(budgets)
    reserve: dict[str, int] = {}
    orphans = [c for c in sorted(budgets) if budgets[c] > 0 and not eligible[c]]
    receivers = {c: weights[c] for c in sorted(budgets) if eligible[c]}
    pool = sum(budgets[c] for c in orphans)
    if cfg.fallback == "redistribute" and receivers and pool:
        for c in orphans:
            final[c] = 0
        for c, extra in apportion(pool, receivers).items():
            final[c] += extra
    else:
        for c in orphans:
            final[c] = 0
            reserve[c] = budgets[c]

    classes = tuple(ClassPlan(
        c, targets.get(c, 0), class_value[c], int(Fraction(targets.get(c, 0) * after, 10000)),
        int(gaps[c]), budgets.get(c, 0), final.get(c, 0), basis if c in budgets else "none")
        for c in db.ASSET_CLASSES)

    # b-e. split inside each class
    lines: list[Line] = []
    leftover: dict[str, int] = {}
    for c in db.ASSET_CLASSES:
        if final.get(c, 0) <= 0 or not eligible[c]:
            continue
        if c == FIXED_INCOME:
            best = _rank(eligible[c])[0]
            lines.append(Line(best.asset_id, best.label, c, "class_value", None, final[c], best.score,
                              best.coverage, (_reason(best, None, None),)))
            continue
        class_lines, left = _split_class(c, final[c], eligible[c], class_value[c], after, cfg)
        lines += class_lines
        if left:
            leftover[c] = left
    for c in sorted(reserve):
        lines.append(Line(None, None, c, "reserve", None, reserve[c], reasons=({"code": "no_eligible_asset"},)))
    if unassigned:
        lines.append(Line(None, None, None, "reserve", None, unassigned, reasons=({"code": "no_targets"},)))
    for c in sorted(leftover):
        lines.append(Line(None, None, c, "leftover", None, leftover[c]))

    # g. data guard
    stale = tuple(sorted(a.label for a in assets if a.stale))
    share = Fraction(len(stale), len(assets)) if assets else Fraction(0)
    used = [d.asset.run_id for d in decisions if d.asset.run_id is not None]
    plan = Plan(contribution_cents, portfolio, classes, decisions, tuple(lines), stale, share,
                share > cfg.max_stale_share, max(used) if used else None)
    if plan.total_cents != contribution_cents:        # invariant: nothing created or lost
        raise AssertionError(f"allocation does not add up: {plan.total_cents} != {contribution_cents}")
    return plan


def _reason(asset: Asset, weight_pct: float | None, cap: str | None, carried: int = 0) -> dict:
    out = {"code": "pick", "score": asset.score, "coverage": asset.coverage, "run_id": asset.run_id,
           "price_cents": asset.price_cents, "price_date": asset.price_date}
    if weight_pct is not None:
        out["weight_pct"] = weight_pct
    if cap:
        out["cap"] = cap
    if carried:
        out["carried_units"] = carried
    return out


def _split_class(asset_class: str, budget: int, eligible: list[Asset], class_value: int, after: int,
                 cfg: AllocConfig) -> tuple[list[Line], int]:
    ranked = _rank(eligible)
    cap_total = min(int(cfg.max_pct_per_asset * after),
                    int(cfg.max_pct_of_class * (class_value + budget)))
    cap_kind = ("asset" if int(cfg.max_pct_per_asset * after) <= int(cfg.max_pct_of_class * (class_value + budget))
                else "class")
    room = {a.asset_id: max(0, cap_total - a.value_cents) for a in ranked}
    weights = {a.asset_id: Fraction(Decimal(str(a.score)) ** cfg.score_exponent) for a in ranked}
    weight_sum = sum(weights.values()) or Fraction(1)
    alloc, cash = split_capped(budget, weights, room)

    # d. whole units at the last close; orders under the minimum are dropped
    units: dict[int, int] = {}
    for a in ranked:
        n = alloc[a.asset_id] // a.price_cents
        units[a.asset_id] = n if n * a.price_cents >= max(cfg.min_order_cents, 1) else 0
    cash = budget - sum(units[a.asset_id] * a.price_cents for a in ranked)

    # leftover carried to the next best eligible asset that still fits caps and minimum order
    carried = {a.asset_id: 0 for a in ranked}
    for a in ranked:
        spent = units[a.asset_id] * a.price_cents
        n = min(cash // a.price_cents, max(0, room[a.asset_id] - spent) // a.price_cents)
        if n > 0 and spent + n * a.price_cents >= max(cfg.min_order_cents, 1):
            units[a.asset_id] += n
            carried[a.asset_id] += n
            cash -= n * a.price_cents

    lines = []
    for a in ranked:
        n = units[a.asset_id]
        if n == 0:
            continue
        capped = cap_kind if alloc[a.asset_id] >= room[a.asset_id] else None
        lines.append(Line(a.asset_id, a.label, asset_class, "buy", n, n * a.price_cents, a.score,
                          a.coverage, (_reason(a, round(float(weights[a.asset_id] / weight_sum * 100), 1),
                                               capped, carried[a.asset_id]),)))
    return lines, cash


# --- loading from the DB ----------------------------------------------------
def load_assets(conn: sqlite3.Connection, today: date, price_days: int) -> list[Asset]:
    """Assets with a position plus assets flagged as candidates, valued at the last close."""
    rows = conn.execute("""
        SELECT a.id, COALESCE(a.ticker, a.name) AS label, a.asset_class, a.is_candidate,
               p.quantity, p.avg_price, p.invested_amount,
               (SELECT close_cents FROM prices WHERE asset_id = a.id ORDER BY date DESC LIMIT 1) AS close_cents,
               (SELECT date FROM prices WHERE asset_id = a.id ORDER BY date DESC LIMIT 1) AS close_date,
               s.id AS score_id, s.run_id, s.total_score, s.coverage, s.status
        FROM assets a
        LEFT JOIN positions p ON p.asset_id = a.id
             AND p.as_of_date = (SELECT MAX(as_of_date) FROM positions WHERE asset_id = a.id)
        LEFT JOIN analysis_scores s ON s.id = (SELECT MAX(id) FROM analysis_scores WHERE asset_id = a.id)
        ORDER BY a.asset_class, label, a.id""").fetchall()
    out = []
    for r in rows:
        has_position = r["quantity"] is not None and (r["quantity"] > 0 or (r["invested_amount"] or 0) > 0)
        if not has_position and not r["is_candidate"]:
            continue
        alerts = tuple(x["code"] for x in conn.execute(
            "SELECT code FROM analysis_alerts WHERE score_id = ? ORDER BY id", (r["score_id"],))) \
            if r["score_id"] else ()
        out.append(make_asset(r["id"], r["label"], r["asset_class"], has_position, r["quantity"],
                              r["avg_price"], r["invested_amount"], r["close_cents"], r["close_date"],
                              r["total_score"], r["coverage"], r["status"], r["run_id"], alerts,
                              today, price_days))
    return out


def make_asset(asset_id: int, label: str, asset_class: str, has_position: bool, quantity: float | None,
               avg_price: int | None, invested_amount: int | None, close_cents: int | None,
               close_date: str | None, score: float | None, coverage: float | None, status: str | None,
               run_id: int | None, alerts: tuple[str, ...], today: date, price_days: int) -> Asset:
    """Allocation view of one asset: valuation at the last close and staleness. Shared with the backtest."""
    fixed = asset_class == FIXED_INCOME
    value, approx = 0, False
    if has_position:
        if fixed or invested_amount is not None:
            value, approx = invested_amount or 0, True
        elif close_cents:
            value = int((Decimal(repr(quantity)) * close_cents).to_integral_value())
        else:
            value, approx = int((Decimal(repr(quantity)) * avg_price).to_integral_value()), True
    price_old = (not fixed) and (close_date is None
                                 or (today - date.fromisoformat(close_date)).days > price_days)
    return Asset(asset_id, label, asset_class, has_position, value, approx,
                 None if fixed else close_cents, None if fixed else close_date,
                 score, coverage, status, run_id, alerts, price_old or "stale_data" in alerts)


def run(conn: sqlite3.Connection, contribution_cents: int, cfg: AllocConfig,
        today: date | None = None) -> Plan:
    price_days, _ = db.get_stale_thresholds()
    assets = load_assets(conn, today or date.today(), price_days)
    return allocate(assets, db.get_targets(conn), contribution_cents, cfg)


# --- history ----------------------------------------------------------------
def save(conn: sqlite3.Connection, plan: Plan, config_hash: str, run_at: str | None = None,
         snapshot: dict | None = None) -> int:
    """Append the recommendation and its lines (history is never overwritten)."""
    run_at = run_at or datetime.now().isoformat(timespec="seconds")
    with conn:
        rec_id = conn.execute(
            "INSERT INTO recommendations (run_at, contribution_cents, config_hash, analysis_run_id, snapshot) "
            "VALUES (?, ?, ?, ?, ?)",
            (run_at, plan.contribution_cents, config_hash, plan.analysis_run_id,
             json.dumps(snapshot, sort_keys=True) if snapshot is not None else None)).lastrowid
        conn.executemany(
            "INSERT INTO recommendation_lines (recommendation_id, asset_id, asset_class, kind, units, "
            "amount_cents, score, coverage, reasons) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(rec_id, ln.asset_id, ln.asset_class, ln.kind, ln.units, ln.amount_cents, ln.score,
              ln.coverage, json.dumps(list(ln.reasons), sort_keys=True)) for ln in plan.lines])
    return rec_id
