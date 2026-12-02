"""Where the portfolio needs new candidates: per class, compare holdings with targets and eligible options.

Pure and deterministic (`diagnose` takes plain inputs; no database, no clock). Thresholds live in
config/candidates.toml. User text is in messages.py.
"""

from __future__ import annotations

import hashlib
import tomllib
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import messages

CONFIG_FILE = Path(__file__).resolve().parents[2] / "config" / "candidates.toml"
CLASSES = ("stock", "fii", "fixed_income")          # classes the diagnosis covers (funds are not analysed)
GROUP_KINDS = {"stock": ("sector",), "fii": ("sector",), "fixed_income": ("issuer", "index")}
LEVELS = ("need", "attention", "ok")                 # display order


class NeedsConfigError(ValueError):
    """Invalid configuration (message is pt-BR)."""


# --- configuration ----------------------------------------------------------
@dataclass(frozen=True)
class NeedsConfig:
    min_gap_pp: Decimal
    min_eligible: int
    max_asset_pct_of_class: Decimal
    max_group_pct_of_class: Decimal
    fii_type_min_share: Decimal = Decimal("0.6")
    config_hash: str = ""


# Sections of the same file read by universe_rank.parse_config (market ranking).
OTHER_SECTIONS = ("universe_filters", "universe_stock_filters", "universe_rank")
_KEYS = {"diagnosis": ("min_gap_pp", "min_eligible", "max_asset_pct_of_class", "max_group_pct_of_class"),
         "universe": ("fii_type_min_share",)}
_RANGES = {"min_gap_pp": (0, 100), "min_eligible": (0, 100), "max_asset_pct_of_class": (0.01, 100),
           "max_group_pct_of_class": (0.01, 100), "fii_type_min_share": (0.5, 1)}


def parse_config(text: str) -> NeedsConfig:
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise NeedsConfigError(messages.NEEDS_CFG_INVALID.format(detail=exc)) from None
    for section in raw:
        if section not in _KEYS and section not in OTHER_SECTIONS:
            raise NeedsConfigError(messages.NEEDS_CFG_UNKNOWN.format(key=section))
    values = {}
    for section, keys in _KEYS.items():
        for key in raw.get(section, {}):
            if key not in keys:
                raise NeedsConfigError(messages.NEEDS_CFG_UNKNOWN.format(key=f"{section}.{key}"))
        for key in keys:
            if key not in raw.get(section, {}):
                raise NeedsConfigError(messages.NEEDS_CFG_MISSING.format(key=f"{section}.{key}"))
            value, (low, high) = raw[section][key], _RANGES[key]
            wrong_type = isinstance(value, bool) or not isinstance(value, (int, float)) \
                or (key == "min_eligible" and not isinstance(value, int))
            if wrong_type or not low <= value <= high:
                raise NeedsConfigError(messages.NEEDS_CFG_RANGE.format(key=f"{section}.{key}", low=low, high=high))
            values[key] = value
    return NeedsConfig(Decimal(str(values["min_gap_pp"])), values["min_eligible"],
                       Decimal(str(values["max_asset_pct_of_class"])), Decimal(str(values["max_group_pct_of_class"])),
                       Decimal(str(values["fii_type_min_share"])), hashlib.sha256(text.encode("utf-8")).hexdigest())


def load_config(path: Path | None = None) -> NeedsConfig:
    path = path or CONFIG_FILE
    if not path.exists():
        raise NeedsConfigError(messages.NEEDS_CFG_NOT_FOUND.format(path=path))
    return parse_config(path.read_text(encoding="utf-8"))


# --- inputs / outputs -------------------------------------------------------
@dataclass(frozen=True)
class Holding:
    label: str
    asset_class: str
    value_cents: int                       # last close (fixed income at invested amount)
    groups: dict                           # kind ("sector" | "issuer" | "index") -> name or None


@dataclass(frozen=True)
class Signal:
    code: str                              # few_eligible | below_target | asset_concentration | group_concentration
    params: dict


@dataclass(frozen=True)
class GroupShare:
    kind: str
    name: str | None                       # None = not informed
    value_cents: int
    pct: Decimal                           # share of the class


@dataclass(frozen=True)
class ClassNeed:
    asset_class: str
    level: str                             # need | attention | ok
    value_cents: int
    current_pct: Decimal
    target_pct: Decimal
    gap_pct: Decimal                       # target - current (positive = below target)
    position_count: int
    eligible: tuple[str, ...]              # labels of assets able to receive money (positions + candidates)
    signals: tuple[Signal, ...]
    groups: tuple[GroupShare, ...]


def pct(part: int, total: int) -> Decimal:
    if total == 0:
        return Decimal("0.00")
    return (Decimal(part) * 100 / Decimal(total)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def _groups(asset_class: str, items: list[Holding], class_value: int) -> list[GroupShare]:
    out = []
    for kind in GROUP_KINDS[asset_class]:
        sums: dict = {}
        for h in items:
            name = h.groups.get(kind) or None
            sums[name] = sums.get(name, 0) + h.value_cents
        ranked = sorted(sums.items(), key=lambda kv: (kv[0] is None, -kv[1], kv[0] or ""))
        out += [GroupShare(kind, name, value, pct(value, class_value)) for name, value in ranked]
    return out


def diagnose(holdings: list[Holding], targets_bp: dict[str, int], eligible: dict[str, list[str]],
             cfg: NeedsConfig) -> list[ClassNeed]:
    """One entry per class with a target above zero, most urgent first."""
    total = sum(h.value_cents for h in holdings)
    out = []
    for asset_class in CLASSES:
        target_bp = targets_bp.get(asset_class) or 0
        if target_bp <= 0:
            continue
        items = sorted((h for h in holdings if h.asset_class == asset_class), key=lambda h: (-h.value_cents, h.label))
        class_value = sum(h.value_cents for h in items)
        current, target = pct(class_value, total), Decimal(target_bp) / 100
        gap = target - current
        options = tuple(sorted(eligible.get(asset_class, [])))
        signals = []
        above = -gap >= cfg.min_gap_pp and gap < 0       # clearly above target: new money will not go here
        if len(options) < cfg.min_eligible and not above:
            signals.append(Signal("few_eligible", {"count": len(options), "min": cfg.min_eligible,
                                                   "missing": cfg.min_eligible - len(options)}))
        if gap >= cfg.min_gap_pp and gap > 0:
            signals.append(Signal("below_target", {"gap": gap, "current": current, "target": target}))
        if items and class_value > 0:
            top = items[0]
            share = pct(top.value_cents, class_value)
            if share > cfg.max_asset_pct_of_class:
                signals.append(Signal("asset_concentration", {"label": top.label, "pct": share,
                                                              "max": cfg.max_asset_pct_of_class}))
        groups = _groups(asset_class, items, class_value) if class_value > 0 else []
        for kind in GROUP_KINDS[asset_class]:
            named = [g for g in groups if g.kind == kind and g.name is not None]
            if named and named[0].pct > cfg.max_group_pct_of_class:
                signals.append(Signal("group_concentration", {"kind": kind, "group": named[0].name,
                                                              "pct": named[0].pct,
                                                              "max": cfg.max_group_pct_of_class}))
        level = "need" if signals and signals[0].code == "few_eligible" else "attention" if signals else "ok"
        out.append(ClassNeed(asset_class, level, class_value, current, target, gap, len(items), options,
                             tuple(signals), tuple(groups)))
    return sorted(out, key=lambda c: (LEVELS.index(c.level), -c.gap_pct, CLASSES.index(c.asset_class)))
