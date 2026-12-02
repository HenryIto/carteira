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


def _stale_alert(inputs: AssetInputs) -> list[Alert]:
    if not inputs.stale:
        return []
    return [Alert("stale_data", {"items": ", ".join(f"{n} ({r})" for n, r in inputs.stale)})]


def evaluate_stock(inputs: AssetInputs, cfg: dict) -> list[Alert]:
    return _stale_alert(inputs)


def evaluate_fixed_income(inputs: AssetInputs, cfg: dict) -> list[Alert]:
    """cfg: issuer_limit_cents, maturity_alert_days, rate_below_benchmark_pp, exempt_issuers."""
    alerts: list[Alert] = []
    x = inputs.extra
    exposure, issuer = x.get("issuer_exposure_cents"), x.get("issuer")
    exempt = {" ".join(e.lower().split()) for e in cfg.get("exempt_issuers", [])}
    if (exposure is not None and exposure > cfg["issuer_limit_cents"]
            and " ".join((issuer or "").lower().split()) not in exempt):
        alerts.append(Alert("issuer_concentration", {
            "issuer": issuer, "exposure": exposure, "limit": cfg["issuer_limit_cents"]}))
    days = x.get("days_to_maturity")
    if days is not None and 0 <= days <= cfg["maturity_alert_days"]:
        alerts.append(Alert("maturity_soon", {"days": days}))
    spread = x.get("spread")
    if spread is not None and spread < cfg["rate_below_benchmark_pp"]:
        alerts.append(Alert("rate_below_benchmark", {"spread": spread}))
    return alerts + _stale_alert(inputs)
