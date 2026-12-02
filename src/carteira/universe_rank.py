"""Market ranking of the CVM universe (candidate search, step 3): configuration, filters and shortlist.

Pure and deterministic: no database, no clock. Values live in config/candidates.toml
([universe_filters], [universe_rank]). User text is in messages.py.
"""

from __future__ import annotations

import hashlib
import tomllib
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from . import messages
from .needs import CONFIG_FILE

TARGET_PUBLICS = ("INVESTIDORES EM GERAL", "INVESTIDOR QUALIFICADO", "INVESTIDOR PROFISSIONAL",
                  "INVESTIDOR QUALIFICADO E PROFISSIONAL")
# Exclusion reasons, in the order they are checked (and shown).
EXCLUSIONS = ("target_public", "exclusive", "fiagro", "no_report", "old_report", "net_worth", "holders")


class RankConfigError(ValueError):
    """Invalid configuration (message is pt-BR)."""


@dataclass(frozen=True)
class RankConfig:
    target_public: tuple[str, ...]
    include_exclusive: bool
    max_report_age_months: int
    min_net_worth_cents: int
    min_holders: int
    include_fiagro: bool
    fiagro_name_keywords: tuple[str, ...]
    min_coverage: float
    shortlist_per_class: int
    config_hash: str = ""


# key -> (kind, low, high); kind: int | float | bool | str_list
_KEYS = {
    "universe_filters": {
        "target_public": ("str_list", None, None),
        "include_exclusive": ("bool", None, None),
        "max_report_age_months": ("int", 0, 60),
        "min_net_worth_brl": ("int", 0, 10 ** 12),
        "min_holders": ("int", 0, 10 ** 8),
        "include_fiagro": ("bool", None, None),
        "fiagro_name_keywords": ("str_list", None, None),
    },
    "universe_rank": {
        "min_coverage": ("float", 0.0, 1.0),
        "shortlist_per_class": ("int", 1, 500),
    },
}


def _check(where: str, value, kind: str, low, high):
    if kind == "bool":
        ok = isinstance(value, bool)
    elif kind == "str_list":
        ok = isinstance(value, list) and all(isinstance(v, str) and v.strip() for v in value)
    else:
        ok = not isinstance(value, bool) and isinstance(value, int if kind == "int" else (int, float)) \
            and low <= value <= high
    if not ok:
        detail = {"bool": messages.RANK_CFG_BOOL, "str_list": messages.RANK_CFG_LIST}.get(kind)
        raise RankConfigError(detail.format(key=where) if detail
                              else messages.NEEDS_CFG_RANGE.format(key=where, low=low, high=high))


def parse_config(text: str) -> RankConfig:
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise RankConfigError(messages.NEEDS_CFG_INVALID.format(detail=exc)) from None
    values = {}
    for section, keys in _KEYS.items():
        given = raw.get(section, {})
        for key in given:
            if key not in keys:
                raise RankConfigError(messages.NEEDS_CFG_UNKNOWN.format(key=f"{section}.{key}"))
        for key, (kind, low, high) in keys.items():
            if key not in given:
                raise RankConfigError(messages.NEEDS_CFG_MISSING.format(key=f"{section}.{key}"))
            _check(f"{section}.{key}", given[key], kind, low, high)
            values[key] = given[key]
    unknown = [p for p in values["target_public"] if p not in TARGET_PUBLICS]
    if unknown:
        raise RankConfigError(messages.RANK_CFG_PUBLIC.format(
            value=unknown[0], allowed=", ".join(TARGET_PUBLICS)))
    return RankConfig(tuple(values["target_public"]), values["include_exclusive"], values["max_report_age_months"],
                      values["min_net_worth_brl"] * 100, values["min_holders"], values["include_fiagro"],
                      tuple(_fold(k) for k in values["fiagro_name_keywords"]), float(values["min_coverage"]),
                      values["shortlist_per_class"], hashlib.sha256(text.encode("utf-8")).hexdigest())


def load_config(path: Path | None = None) -> RankConfig:
    path = path or CONFIG_FILE
    if not path.exists():
        raise RankConfigError(messages.NEEDS_CFG_NOT_FOUND.format(path=path))
    return parse_config(path.read_text(encoding="utf-8"))


def _fold(text: str | None) -> str:
    """Uppercase without accents."""
    return "".join(ch for ch in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(ch)).upper()


def _months(iso: str) -> int:
    return int(iso[:4]) * 12 + int(iso[5:7])


# --- filters -------------------------------------------------------------------
@dataclass(frozen=True)
class FundFacts:
    """What the filters look at, for one listed FII with a ticker."""
    name: str
    target_public: str | None
    exclusive: bool
    last_report: str | None                # newest monthly report (YYYY-MM-DD); None = no monthly data
    net_worth_cents: int | None
    holders: int | None


def exclusion(f: FundFacts, newest_report: str, cfg: RankConfig) -> str | None:
    """First reason (EXCLUSIONS) that keeps the fund out of the ranking; None = ranked."""
    if (f.target_public or "") not in cfg.target_public:
        return "target_public"
    if f.exclusive and not cfg.include_exclusive:
        return "exclusive"
    if not cfg.include_fiagro and any(k in _fold(f.name) for k in cfg.fiagro_name_keywords):
        return "fiagro"
    if f.last_report is None:
        return "no_report"
    if _months(newest_report) - _months(f.last_report) > cfg.max_report_age_months:
        return "old_report"
    if f.net_worth_cents is None or f.net_worth_cents < cfg.min_net_worth_cents:
        return "net_worth"
    if f.holders is None or f.holders < cfg.min_holders:
        return "holders"
    return None


# --- shortlist ------------------------------------------------------------------
def shortlist(entries: list[tuple[str, float | None, int]], size: int) -> list[str]:
    """Keys of the `size` best entries (key, pre-score, net worth cents): best pre-score first, entries without
    a pre-score last; ties by larger net worth, then key (deterministic)."""
    ranked = sorted(entries, key=lambda e: (e[1] is None, -(e[1] or 0.0), -e[2], e[0]))
    return [key for key, _, _ in ranked[:size]]
