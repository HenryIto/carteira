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


def month(text: str | None) -> str:
    """'2025-05' -> '05/2025' (or '—')."""
    if not text or len(text) < 7:
        return m.UI_NONE
    return f"{text[5:7]}/{text[:4]}"


def day(iso: str | None, applicable: bool = True) -> str:
    """Date cell of a status table: 'não se aplica', 'sem dados' or '02/12/2026'."""
    if not applicable:
        return m.UI_NOT_APPLICABLE
    return m.UI_NO_DATA if not iso else m.format_date(iso)


def indicator(value: float | None, unit: str | None) -> str:
    return m.format_indicator(value, unit)


def indicator_name(key: str) -> str:
    return m.INDICATOR_LABELS.get(key, key)


def criterion_name(key: str) -> str:
    return m.CRITERION_LABELS.get(key, key)


def delta(value: float | int | None, text: str) -> str:
    """Signed change with an arrow and a sign (never color alone); `text` is the formatted absolute value."""
    if value is None:
        return m.UI_NONE
    if value > 0:
        return m.UI_DELTA_UP.format(value=text)
    if value < 0:
        return m.UI_DELTA_DOWN.format(value=text)
    return m.UI_DELTA_ZERO


def brl_delta(cents: int) -> str:
    return delta(cents, brl(abs(cents)))


def score_delta(before: float | None, after: float | None) -> str:
    if before is None or after is None:
        return m.UI_NONE
    return delta(after - before, m.format_decimal(abs(after - before), 1))


def ratio_pct(value: float | None, places: int = 1) -> str:
    """Fraction (0.125) as '12,5%' (or '—')."""
    return m.UI_NONE if value is None else m.format_pct(value * 100, places)


def cents(value: float | int | None) -> str:
    return m.UI_NONE if value is None else brl(int(round(value)))


def num(value: float | None, places: int = 2) -> str:
    return m.UI_NONE if value is None else m.format_decimal(value, places)
