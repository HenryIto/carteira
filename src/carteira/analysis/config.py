"""Loads and validates config/analysts/<name>.toml. Weights and thresholds live only there."""

from __future__ import annotations

import hashlib
import tomllib
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .scoring import DIRECTIONS, Criterion

ANALYSTS_DIR = Path(__file__).resolve().parents[3] / "config" / "analysts"

SETTINGS_KEYS = ("min_coverage", "max_age_days", "price_max_age_days", "dy_window_months",
                 "trend_months", "trend_min_points", "cdi_min_observations")
ALERT_KEYS = ("dividend_fall_months", "vacancy_rise_months", "delinquency_max", "pvp_max")

# Required keys per analyst; unknown names (e.g. tests) use the FII keys.
REQUIRED_KEYS = {
    "stock": (("min_coverage", "max_age_days", "consistency_quarters"), ()),
    "fixed_income": (("min_coverage", "max_age_days", "maturity_tolerance_days",
                      "percentile_window_days", "percentile_min_obs", "cdi_pct_reference",
                      "pref_min_years", "pref_max_years", "liquidity_daily",
                      "liquidity_at_maturity", "bond_prefix_pre", "bond_prefix_ipca"),
                     ("issuer_limit_cents", "maturity_alert_days", "rate_below_benchmark_pp")),
}


class ConfigError(ValueError):
    """Invalid analyst configuration."""


@dataclass(frozen=True)
class Analyst:
    name: str
    settings: dict
    alerts: dict
    sectors: dict[str, str]                       # normalized sector -> criteria set
    criteria: dict[str, list[Criterion]]          # criteria set -> criteria
    config_hash: str
    default_set: str | None = None                # used for mapped-less keys (stock analyst)
    unsupported_keywords: tuple[str, ...] = ()    # normalized sector substrings not supported

    def criteria_set_for(self, sector: str | None) -> str | None:
        if not sector:
            return None
        return self.sectors.get(normalize_sector(sector), self.default_set)

    def is_unsupported_sector(self, sector: str | None) -> bool:
        text = normalize_sector(sector)
        return bool(text) and any(k in text for k in self.unsupported_keywords)


def normalize_sector(text: str | None) -> str:
    """Lowercase, no accents, single spaces."""
    stripped = unicodedata.normalize("NFKD", text or "")
    ascii_text = "".join(ch for ch in stripped if not unicodedata.combining(ch))
    return " ".join(ascii_text.lower().split())


def parse_analyst(name: str, raw_bytes: bytes) -> Analyst:
    data = tomllib.loads(raw_bytes.decode("utf-8"))
    settings_keys, alert_keys = REQUIRED_KEYS.get(name, (SETTINGS_KEYS, ALERT_KEYS))
    for section, keys in (("settings", settings_keys), ("alerts", alert_keys)):
        missing = [k for k in keys if k not in data.get(section, {})]
        if missing:
            raise ConfigError(f"[{section}] missing: {', '.join(missing)}")
    sectors = {normalize_sector(k): v for k, v in data.get("sectors", {}).items()}
    criteria: dict[str, list[Criterion]] = {}
    for set_name, entries in data.get("criteria", {}).items():
        criteria[set_name] = [_parse_criterion(set_name, key, entry) for key, entry in entries.items()]
    default_set = data.get("default_set")
    unknown = sorted({v for v in [*sectors.values(), *([default_set] if default_set else [])]
                      if v not in criteria})
    if unknown:
        raise ConfigError(f"[sectors] points to undefined criteria set: {', '.join(unknown)}")
    keywords = tuple(normalize_sector(k) for k in data.get("unsupported_sector_keywords", []))
    return Analyst(name, data["settings"], data.get("alerts", {}), sectors, criteria,
                   hashlib.sha256(raw_bytes).hexdigest(), default_set, keywords)


def _parse_criterion(set_name: str, key: str, entry: dict) -> Criterion:
    where = f"criteria.{set_name}.{key}"
    for field_name in ("input", "direction", "worst", "best", "weight"):
        if field_name not in entry:
            raise ConfigError(f"{where}: missing '{field_name}'")
    if entry["direction"] not in DIRECTIONS:
        raise ConfigError(f"{where}: direction must be one of {', '.join(DIRECTIONS)}")
    worst, best, weight = entry["worst"], entry["best"], entry["weight"]
    if worst == best:
        raise ConfigError(f"{where}: worst and best must differ")
    if (best > worst) != (entry["direction"] == "higher_is_better"):
        raise ConfigError(f"{where}: thresholds do not match direction")
    if weight <= 0:
        raise ConfigError(f"{where}: weight must be positive")
    return Criterion(key, entry["input"], entry["direction"], float(worst), float(best),
                     float(weight), bool(entry.get("non_blocking", False)))


def load_analyst(name: str, directory: Path | None = None) -> Analyst:
    path = (ANALYSTS_DIR if directory is None else directory) / f"{name}.toml"
    if not path.exists():
        raise ConfigError(f"file not found: {path}")
    return parse_analyst(name, path.read_bytes())
