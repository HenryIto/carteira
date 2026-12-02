"""Loads and validates config/backtest.toml. Never writes any configuration file."""

from __future__ import annotations

import hashlib
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .. import messages
from ..pit import LAG_KEYS, Lags

CONFIG_FILE = Path(__file__).resolve().parents[3] / "config" / "backtest.toml"
_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_KEYS = {
    "lags": LAG_KEYS,
    "sample": ("min_assets", "min_months"),
    "split": ("test_start",),
    "simulation": ("monthly_contribution_cents", "horizons_months"),
}


class BacktestConfigError(ValueError):
    """Invalid backtest configuration (message is pt-BR)."""


@dataclass(frozen=True)
class BacktestConfig:
    lags: Lags
    min_assets: int
    min_months: int
    test_start: str                       # YYYY-MM: first month of the test period
    monthly_contribution_cents: int
    horizons_months: tuple[int, ...]
    config_hash: str


def _int(raw: dict, section: str, key: str, low: int) -> int:
    value = raw[section][key]
    if isinstance(value, bool) or not isinstance(value, int) or value < low:
        raise BacktestConfigError(messages.BT_CFG_INT.format(key=f"{section}.{key}", low=low))
    return value


def is_month(text) -> bool:
    return isinstance(text, str) and bool(_MONTH_RE.match(text))


def parse_config(text: str) -> BacktestConfig:
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise BacktestConfigError(messages.BT_CFG_INVALID.format(detail=exc)) from None
    for section, keys in _KEYS.items():
        for key in keys:
            if key not in raw.get(section, {}):
                raise BacktestConfigError(messages.BT_CFG_MISSING.format(key=f"{section}.{key}"))
        for key in raw[section]:
            if key not in keys:
                raise BacktestConfigError(messages.BT_CFG_UNKNOWN.format(key=f"{section}.{key}"))
    for section in raw:
        if section not in _KEYS:
            raise BacktestConfigError(messages.BT_CFG_UNKNOWN.format(key=section))
    test_start = raw["split"]["test_start"]
    if not is_month(test_start):
        raise BacktestConfigError(messages.BT_CFG_MONTH.format(key="split.test_start", value=test_start))
    horizons = raw["simulation"]["horizons_months"]
    if (not isinstance(horizons, list) or not horizons
            or any(isinstance(h, bool) or not isinstance(h, int) or h < 1 for h in horizons)):
        raise BacktestConfigError(messages.BT_CFG_HORIZONS)
    return BacktestConfig(
        lags=Lags(**{k: _int(raw, "lags", k, 0) for k in LAG_KEYS}),
        min_assets=_int(raw, "sample", "min_assets", 1),
        min_months=_int(raw, "sample", "min_months", 1),
        test_start=test_start,
        monthly_contribution_cents=_int(raw, "simulation", "monthly_contribution_cents", 1),
        horizons_months=tuple(sorted(set(horizons))),
        config_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
    )


def load_config(path: Path | None = None) -> BacktestConfig:
    path = path or CONFIG_FILE
    if not path.exists():
        raise BacktestConfigError(messages.BT_CFG_NOT_FOUND.format(path=path))
    return parse_config(path.read_text(encoding="utf-8"))
