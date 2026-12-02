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

    def criteria_set_for(self, sector: str | None) -> str | None:
        return self.sectors.get(normalize_sector(sector)) if sector else None


def normalize_sector(text: str | None) -> str:
    """Lowercase, no accents, single spaces."""
    stripped = unicodedata.normalize("NFKD", text or "")
    ascii_text = "".join(ch for ch in stripped if not unicodedata.combining(ch))
    return " ".join(ascii_text.lower().split())


def parse_analyst(name: str, raw_bytes: bytes) -> Analyst:
    data = tomllib.loads(raw_bytes.decode("utf-8"))
    for section, keys in (("settings", SETTINGS_KEYS), ("alerts", ALERT_KEYS)):
        missing = [k for k in keys if k not in data.get(section, {})]
        if missing:
            raise ConfigError(f"[{section}] missing: {', '.join(missing)}")
    sectors = {normalize_sector(k): v for k, v in data.get("sectors", {}).items()}
    criteria: dict[str, list[Criterion]] = {}
    for set_name, entries in data.get("criteria", {}).items():
        criteria[set_name] = [_parse_criterion(set_name, key, entry) for key, entry in entries.items()]
    unknown = sorted({v for v in sectors.values() if v not in criteria})
    if unknown:
        raise ConfigError(f"[sectors] points to undefined criteria set: {', '.join(unknown)}")
    return Analyst(name, data["settings"], data["alerts"], sectors, criteria,
                   hashlib.sha256(raw_bytes).hexdigest())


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
