"""Alerts: separate from the score, they never change it. Pure functions; text lives in messages.py."""

from __future__ import annotations

from dataclasses import dataclass, field

from . import derived
from .inputs import AssetInputs


@dataclass(frozen=True)
class Alert:
    code: str
    params: dict = field(default_factory=dict)


def evaluate(inputs: AssetInputs, cfg: dict) -> list[Alert]:
    """cfg = [alerts] section of the analyst config."""
    alerts: list[Alert] = []

    dividends = inputs.series.get("dividend_per_share", {})
    falls = derived.trailing_run(dividends, rising=False)
    if falls >= cfg["dividend_fall_months"]:
        alerts.append(Alert("dividend_falling", {"months": falls}))

    vacancy = inputs.series.get("vacancy_financial", {})
    rises = derived.trailing_run(vacancy, rising=True)
    if rises >= cfg["vacancy_rise_months"]:
        alerts.append(Alert("vacancy_rising", {"months": rises}))

    delinquency = inputs.values.get("delinquency")
    if (delinquency is not None and not delinquency.stale and delinquency.value is not None
            and delinquency.value > cfg["delinquency_max"]):
        alerts.append(Alert("delinquency_high",
                            {"value": delinquency.value, "limit": cfg["delinquency_max"]}))

    pvp = inputs.values.get("pvp")
    if pvp is not None and pvp.value is not None and pvp.value > cfg["pvp_max"]:
        alerts.append(Alert("pvp_high", {"value": pvp.value, "limit": cfg["pvp_max"]}))

    if inputs.stale:
        names = ", ".join(f"{name} ({ref})" for name, ref in inputs.stale)
        alerts.append(Alert("stale_data", {"items": names}))
    return alerts
