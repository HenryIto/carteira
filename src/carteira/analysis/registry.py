"""Maps an analyst name to its asset class, input builder and alert evaluator."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from . import alerts, fi_inputs, inputs, stock_inputs


@dataclass(frozen=True)
class AnalystSpec:
    asset_class: str
    build_inputs: Callable
    evaluate: Callable
    set_key: Callable          # (asset row, AssetInputs) -> key mapped by [sectors] to a criteria set


SPECS = {
    "fii": AnalystSpec("fii", inputs.build_inputs, alerts.evaluate, lambda a, i: a["sector"]),
    "stock": AnalystSpec("stock", stock_inputs.build_inputs, alerts.evaluate_stock,
                         lambda a, i: a["sector"]),
    "fixed_income": AnalystSpec("fixed_income", fi_inputs.build_inputs, alerts.evaluate_fixed_income,
                                lambda a, i: i.extra.get("index_key")),
}
# Order of the sections printed by `analyze`.
ANALYST_ORDER = ("stock", "fii", "fixed_income")
CLASS_TO_ANALYST = {spec.asset_class: name for name, spec in SPECS.items()}
