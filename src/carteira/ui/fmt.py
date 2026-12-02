"""pt-BR display helpers for the UI (text comes from messages.py)."""

from __future__ import annotations

from decimal import Decimal

from .. import messages as m

brl = m.format_brl


def pct(value: Decimal | float | None, places: int = 1) -> str:
    """'12,5%' (or '—')."""
    return m.UI_NONE if value is None else m.format_pct(value, places)


def gap(value: Decimal | None) -> str:
    """Gap to target with a direction symbol and words (never color alone)."""
    if value is None:
        return m.UI_GAP_NO_TARGET
    if value > 0:
        return m.UI_GAP_BELOW.format(gap=m.format_decimal(value, 1))
    if value < 0:
        return m.UI_GAP_ABOVE.format(gap=m.format_decimal(-value, 1))
    return m.UI_GAP_EQUAL


def score(value: float | None) -> str:
    return m.UI_NONE if value is None else m.format_decimal(value, 1)


def coverage(value: float | None) -> str:
    return m.UI_NONE if value is None else m.format_pct(value * 100, 0)


def class_label(asset_class: str | None) -> str:
    return m.CLASS_LABELS.get(asset_class or "", m.UI_NONE)


def yes_no(flag: bool) -> str:
    return m.UI_YES if flag else m.UI_NO
