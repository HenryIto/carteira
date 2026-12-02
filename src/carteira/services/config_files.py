"""Configuration files: read, validate, structured edit, diff, backup and restore.

Only files listed in EDITABLE, inside CONFIG_DIR, are ever written. Every save first writes a timestamped
copy of the previous file to CONFIG_DIR/backups/<stamp>/<same relative path>. A backup folder has the
same layout as config/, so it can also be used as an alternative config set by the backtest.
Edits made through `apply` change values in place and keep comments and layout.
"""

from __future__ import annotations

import difflib
import hashlib
import re
import shutil
import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .. import allocation, db, messages as m, needs, universe_rank
from ..analysis.config import ConfigError, parse_analyst
from ..analysis.registry import ANALYST_ORDER
from ..analysis.scoring import DIRECTIONS
from ..backtest import config as btconfig
from .common import Outcome

CONFIG_DIR = db.PROJECT_ROOT / "config"
BACKUPS = "backups"
ANALYST_FILES = {name: f"analysts/{name}.toml" for name in ANALYST_ORDER}
EDITABLE = (*ANALYST_FILES.values(), "allocation.toml", "candidates.toml", "validation.toml", "backtest.toml",
            "sources.toml")
_STAMP_RE = re.compile(r"^\d{8}-\d{6}(-\d+)?$")
VALIDATION_SECTIONS = ("blocking", "range", "required", "jump", "cross_check")
VALIDATION_RULES = ("jump", "cross_check")


class ConfigFileError(ValueError):
    """Not an editable file or not a valid backup (message is pt-BR)."""


def _path(rel: str) -> Path:
    """Absolute path of an editable file; refuses anything outside CONFIG_DIR."""
    if rel not in EDITABLE:
        raise ConfigFileError(m.CFG_NOT_EDITABLE.format(path=rel))
    base = Path(CONFIG_DIR).resolve()
    path = (base / rel).resolve()
    if base not in path.parents:
        raise ConfigFileError(m.CFG_NOT_EDITABLE.format(path=rel))
    return path


def read(rel: str) -> str:
    path = _path(rel)
    return path.read_text(encoding="utf-8") if path.exists() else ""


# --- validation (syntax + schema), messages in pt-BR -------------------------------
def _toml(text: str) -> tuple[dict | None, list[str]]:
    try:
        return tomllib.loads(text), []
    except tomllib.TOMLDecodeError as exc:
        return None, [m.CFG_SYNTAX.format(detail=exc)]


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_analyst(name: str, raw: dict, text: str) -> list[str]:
    errors = []
    criteria = raw.get("criteria")
    if not isinstance(criteria, dict) or not criteria:
        return [m.CFG_MISSING.format(key="criteria")]
    for set_name, entries in criteria.items():
        for key, entry in (entries or {}).items():
            where = f"criteria.{set_name}.{key}"
            if not isinstance(entry, dict):
                errors.append(m.CFG_MISSING.format(key=where))
                continue
            missing = [f for f in ("input", "direction", "worst", "best", "weight") if f not in entry]
            if missing:
                errors.append(m.CFG_MISSING.format(key=f"{where}.{missing[0]}"))
                continue
            if entry["direction"] not in DIRECTIONS:
                errors.append(m.CFG_DIRECTION.format(key=where, valid=", ".join(DIRECTIONS)))
                continue
            worst, best, weight = entry["worst"], entry["best"], entry["weight"]
            if not all(_is_number(v) for v in (worst, best, weight)):
                errors.append(m.CFG_NUMBER.format(key=where))
                continue
            if weight <= 0:
                errors.append(m.CFG_WEIGHT.format(key=where))
            if worst == best:
                errors.append(m.CFG_WORST_EQ_BEST.format(key=where))
            elif (best > worst) != (entry["direction"] == "higher_is_better"):
                errors.append(m.CFG_WORST_BEST.format(
                    key=where, direction=m.UI_CFG_DIRECTION_LABELS[entry["direction"]]))
            if not isinstance(entry.get("non_blocking", False), bool):
                errors.append(m.CFG_BOOL.format(key=f"{where}.non_blocking"))
    if not errors:
        try:
            parse_analyst(name, text.encode("utf-8"))
        except (ConfigError, KeyError, TypeError) as exc:      # remaining schema rules of the loader
            errors.append(m.CFG_SCHEMA.format(detail=exc))
    return errors


def _check_validation(raw: dict) -> list[str]:
    errors = [m.CFG_UNKNOWN.format(key=s) for s in raw if s not in VALIDATION_SECTIONS]
    for rule in raw.get("blocking", {}).get("non_blocking", []):
        if rule not in VALIDATION_RULES:
            errors.append(m.CFG_CHOICE.format(key="blocking.non_blocking", valid=", ".join(VALIDATION_RULES)))
    for name, spec in raw.get("range", {}).items():
        if not isinstance(spec, dict) or any(k not in ("min", "max", "exclusive_min") for k in spec):
            errors.append(m.CFG_UNKNOWN.format(key=f"range.{name}"))
            continue
        lo, hi = spec.get("min"), spec.get("max")
        if any(v is not None and not _is_number(v) for v in (lo, hi)):
            errors.append(m.CFG_NUMBER.format(key=f"range.{name}"))
        elif lo is not None and hi is not None and lo > hi:
            errors.append(m.CFG_MIN_MAX.format(key=f"range.{name}"))
    for cls, names in raw.get("required", {}).items():
        if cls not in db.ASSET_CLASSES or not isinstance(names, list):
            errors.append(m.CFG_UNKNOWN.format(key=f"required.{cls}"))
    for name, value in raw.get("jump", {}).items():
        if not _is_number(value) or value < 0:
            errors.append(m.CFG_PCT_POSITIVE.format(key=f"jump.{name}"))
    for name, spec in raw.get("cross_check", {}).items():
        value = spec.get("tolerance_pct") if isinstance(spec, dict) else None
        if not _is_number(value) or not 0 <= value <= 100:
            errors.append(m.CFG_PCT_RANGE.format(key=f"cross_check.{name}.tolerance_pct"))
    return errors


def _check_sources(raw: dict) -> list[str]:
    return [m.CFG_UNKNOWN.format(key=s) for s, v in raw.items() if not isinstance(v, dict)]


def validate(rel: str, text: str) -> list[str]:
    """pt-BR error messages; empty list = the text can be saved."""
    _path(rel)
    raw, errors = _toml(text)
    if errors:
        return errors
    if rel in ANALYST_FILES.values():
        return _check_analyst(Path(rel).stem, raw, text)
    if rel == "allocation.toml":
        try:
            allocation.parse_config(text)
        except allocation.AllocationError as exc:
            return [str(exc)]
    elif rel == "candidates.toml":
        try:
            needs.parse_config(text)
            universe_rank.parse_config(text)
        except (needs.NeedsConfigError, universe_rank.RankConfigError) as exc:
            return [str(exc)]
    elif rel == "backtest.toml":
        try:
            btconfig.parse_config(text)
        except btconfig.BacktestConfigError as exc:
            return [str(exc)]
    elif rel == "validation.toml":
        return _check_validation(raw)
    elif rel == "sources.toml":
        return _check_sources(raw)
    return []


# --- structured fields ---------------------------------------------------------------
@dataclass(frozen=True)
class Field:
    """One editable value. `table` + `key` locate the TOML line; `sub` is a key inside an inline table."""
    id: str
    group: str                    # criteria set / section, for grouping on screen
    item: str                     # criterion or key name
    name: str                     # weight / worst / best / non_blocking / the key itself
    table: tuple[str, ...]
    key: str
    sub: str | None
    kind: str                     # float | int | bool | choice | multi | month | int_list
    value: object
    low: float | None = None
    high: float | None = None
    choices: tuple[str, ...] = ()
    direction: str | None = None  # criteria only


# (section, key, kind, low, high, choices); ranges mirror allocation.parse_config / backtest config
_ALLOCATION_FIELDS = (
    ("eligibility", "min_score", "float", 0, 10, ()),
    ("eligibility", "min_coverage", "float", 0, 1, ()),
    ("eligibility", "blocking_alerts", "multi", None, None, tuple(m.ALERT_TEXTS)),
    ("split", "score_exponent", "float", 0.01, 10, ()),
    ("split", "max_pct_per_asset", "float", 0.01, 100, ()),
    ("split", "max_pct_of_class", "float", 0.01, 100, ()),
    ("orders", "min_order_cents", "int", 0, None, ()),
    ("fallback", "mode", "choice", None, None, allocation.FALLBACK_MODES),
    ("data_guard", "max_stale_pct", "float", 0, 100, ()),
)

_CANDIDATES_FIELDS = (            # ranges mirror needs.parse_config
    ("diagnosis", "min_gap_pp", "float", 0, 100, ()),
    ("diagnosis", "min_eligible", "int", 0, 100, ()),
    ("diagnosis", "max_asset_pct_of_class", "float", 0.01, 100, ()),
    ("diagnosis", "max_group_pct_of_class", "float", 0.01, 100, ()),
    ("universe", "fii_type_min_share", "float", 0.5, 1, ()),
    # ranges mirror universe_rank.parse_config
    ("universe_filters", "target_public", "multi", None, None, universe_rank.TARGET_PUBLICS),
    ("universe_filters", "include_exclusive", "bool", None, None, ()),
    ("universe_filters", "max_report_age_months", "int", 0, 60, ()),
    ("universe_filters", "min_net_worth_brl", "int", 0, 10 ** 12, ()),
    ("universe_filters", "min_holders", "int", 0, 10 ** 8, ()),
    ("universe_filters", "include_fiagro", "bool", None, None, ()),
    ("universe_rank", "min_coverage", "float", 0, 1, ()),
    ("universe_rank", "shortlist_per_class", "int", 1, 500, ()),
)


def fields(rel: str, text: str | None = None) -> list[Field]:
    """Structured fields of a file (empty for files edited only as raw text, or with invalid TOML)."""
    text = read(rel) if text is None else text
    raw, errors = _toml(text)
    if errors:
        return []
    out: list[Field] = []
    if rel in ANALYST_FILES.values():
        for set_name, entries in raw.get("criteria", {}).items():
            for key, entry in entries.items():
                table = ("criteria", set_name, key)
                for name, kind in (("weight", "float"), ("worst", "float"), ("best", "float"),
                                   ("non_blocking", "bool")):
                    value = entry.get(name, False if kind == "bool" else None)
                    out.append(Field(".".join((*table, name)), set_name, key, name, table, name, None, kind,
                                     value, 0 if name == "weight" else None, None, (), entry.get("direction")))
    elif rel in ("allocation.toml", "candidates.toml"):
        specs = _ALLOCATION_FIELDS if rel == "allocation.toml" else _CANDIDATES_FIELDS
        for section, key, kind, low, high, choices in specs:
            if key in raw.get(section, {}):
                out.append(Field(f"{section}.{key}", section, key, key, (section,), key, None, kind,
                                 raw[section][key], low, high, choices))
    elif rel == "backtest.toml":
        for section, keys in btconfig._KEYS.items():
            for key in keys:
                if key not in raw.get(section, {}):
                    continue
                kind = ("month" if key == "test_start" else "int_list" if key == "horizons_months" else "int")
                low = 1 if section in ("sample", "simulation") else 0
                out.append(Field(f"{section}.{key}", section, key, key, (section,), key, None, kind,
                                 raw[section][key], low if kind == "int" else None))
    elif rel == "validation.toml":
        for name, value in raw.get("jump", {}).items():
            out.append(Field(f"jump.{name}", "jump", name, name, ("jump",), name, None, "float", value, 0))
        for name, spec in raw.get("cross_check", {}).items():
            out.append(Field(f"cross_check.{name}.tolerance_pct", "cross_check", name, "tolerance_pct",
                             ("cross_check",), name, "tolerance_pct", "float", spec.get("tolerance_pct"), 0, 100))
        for name, spec in raw.get("range", {}).items():
            for bound in ("min", "max"):
                if bound in spec:
                    out.append(Field(f"range.{name}.{bound}", "range", name, bound, ("range",), name, bound,
                                     "float", spec[bound]))
    return out


def field_errors(items: list[Field], values: dict[str, object]) -> list[str]:
    """Range checks on the typed values (before they reach the file)."""
    errors = []
    for f in items:
        value = values.get(f.id, f.value)
        if f.kind in ("float", "int") and value is not None:
            if (f.low is not None and value < f.low) or (f.high is not None and value > f.high):
                errors.append(m.CFG_FIELD_RANGE.format(key=f.id, low=_fmt_bound(f.low), high=_fmt_bound(f.high)))
        elif f.kind == "month" and not btconfig.is_month(value):
            errors.append(m.BT_CFG_MONTH.format(key=f.id, value=value))
        elif f.kind == "int_list" and (not value or any(v < 1 for v in value)):
            errors.append(m.BT_CFG_HORIZONS)
    return errors


def _fmt_bound(value) -> str:
    return "∞" if value is None else m.format_decimal(value, 2).rstrip("0").rstrip(",")


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return str(int(value)) + ".0" if value.is_integer() else repr(value)
    if isinstance(value, str):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{k} = {_toml_value(v)}" for k, v in value.items()) + " }"
    raise TypeError(value)


def _header(line: str) -> tuple[str, ...] | None:
    match = re.match(r"^\s*\[([^\[\]]+)\]\s*(#.*)?$", line)
    if not match:
        return None
    return tuple(part.strip().strip('"') for part in match.group(1).split("."))


def _split_comment(rest: str) -> tuple[str, str]:
    """('value', '  # comment') of the right side of `key = value  # comment` (single-line values)."""
    quote = None
    for i, ch in enumerate(rest):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#":
            value = rest[:i].rstrip()
            return value, rest[len(value):]
    return rest.rstrip(), ""


def _set_line(lines: list[str], table: tuple[str, ...], key: str, value: str) -> None:
    """Replace `key = ...` inside [table] keeping indentation and comment; append it to the table if absent."""
    current, last = None, None
    key_re = re.compile(rf'^(\s*)("?{re.escape(key)}"?)(\s*=\s*)(.*)$')
    for i, line in enumerate(lines):
        head = _header(line)
        if head is not None:
            if current == table:
                break
            current = head
            if head == table:
                last = i
            continue
        if current != table:
            continue
        match = key_re.match(line)
        if match:
            _, comment = _split_comment(match.group(4))
            lines[i] = f"{match.group(1)}{match.group(2)}{match.group(3)}{value}{comment}"
            return
        if line.strip() and not line.lstrip().startswith("#"):
            last = i
    if last is None:
        raise ConfigFileError(m.CFG_TABLE_NOT_FOUND.format(table=".".join(table)))
    lines.insert(last + 1, f"{key} = {value}")


def apply(rel: str, text: str, items: list[Field], values: dict[str, object]) -> str:
    """New file text with the changed field values written in place (comments and layout kept)."""
    raw, errors = _toml(text)
    if errors:
        raise ConfigFileError(errors[0])
    lines = text.split("\n")
    touched: dict[tuple, object] = {}
    for f in items:
        if f.id not in values or values[f.id] == f.value:
            continue
        new = values[f.id]
        if f.kind == "float" and isinstance(f.value, int) and not isinstance(f.value, bool) \
                and float(new).is_integer():
            new = int(new)                                    # keep integers written as integers
        node = raw
        for part in f.table:
            node = node[part]
        if f.sub is None:
            touched[(f.table, f.key)] = new
        else:
            inline = dict(node[f.key])
            inline[f.sub] = new
            node[f.key] = inline
            touched[(f.table, f.key)] = inline
    for (table, key), value in touched.items():
        _set_line(lines, table, key, _toml_value(value))
    return "\n".join(lines)


# --- diff ------------------------------------------------------------------------------
@dataclass(frozen=True)
class Change:
    key: str
    before: object
    after: object


def _flatten(node, prefix: str = "") -> dict[str, object]:
    out = {}
    if isinstance(node, dict):
        for k, v in node.items():
            out.update(_flatten(v, f"{prefix}.{k}" if prefix else str(k)))
    else:
        out[prefix] = node
    return out


def entries(rel: str) -> list[tuple[str, object]]:
    """Flat (dotted key, value) list of a file, for read-only views. Empty if the TOML is invalid."""
    raw, errors = _toml(read(rel))
    return [] if errors else list(_flatten(raw).items())


def changes(old_text: str, new_text: str) -> list[Change]:
    """Values that differ (key path, before, after); None = absent. Empty if either side is invalid TOML."""
    old, e1 = _toml(old_text)
    new, e2 = _toml(new_text)
    if e1 or e2:
        return []
    a, b = _flatten(old), _flatten(new)
    return [Change(k, a.get(k), b.get(k)) for k in sorted(a.keys() | b.keys()) if a.get(k) != b.get(k)]


def unified_diff(rel: str, old_text: str, new_text: str) -> str:
    return "".join(difflib.unified_diff(old_text.splitlines(keepends=True), new_text.splitlines(keepends=True),
                                        fromfile=f"{rel} (atual)", tofile=f"{rel} (novo)"))


# --- backups, save, restore --------------------------------------------------------------
@dataclass(frozen=True)
class Backup:
    id: str                       # folder name: YYYYMMDD-HHMMSS[-n]
    created_at: str               # ISO timestamp
    files: tuple[str, ...]        # relative paths inside the folder


def _backups_dir() -> Path:
    return Path(CONFIG_DIR) / BACKUPS


def _new_backup(files: list[str], now: datetime | None = None) -> str:
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    name, n = stamp, 1
    while (_backups_dir() / name).exists():
        n += 1
        name = f"{stamp}-{n}"
    folder = _backups_dir() / name
    for rel in files:
        src = _path(rel)
        if src.exists():
            dest = folder / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
    folder.mkdir(parents=True, exist_ok=True)
    return name


def save(rel: str, new_text: str, now: datetime | None = None) -> Outcome:
    """Validate, back up the previous file, then write. Nothing is written when invalid or unchanged."""
    path = _path(rel)
    errors = validate(rel, new_text)
    if errors:
        return Outcome(False, m.CFG_SAVE_INVALID.format(errors="; ".join(errors)))
    if new_text == read(rel):
        return Outcome(False, m.CFG_SAVE_UNCHANGED)
    backup = _new_backup([rel], now)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(new_text)
    return Outcome(True, m.CFG_SAVED.format(path=rel, backup=backup))


def list_backups() -> list[Backup]:
    """Newest first."""
    folder = _backups_dir()
    if not folder.is_dir():
        return []
    out = []
    for d in sorted(folder.iterdir(), key=lambda p: p.name, reverse=True):
        if d.is_dir() and _STAMP_RE.match(d.name):
            files = tuple(sorted(p.relative_to(d).as_posix() for p in d.rglob("*.toml")))
            created = datetime.strptime(d.name[:15], "%Y%m%d-%H%M%S").isoformat()
            out.append(Backup(d.name, created, files))
    return out


def backup_dir(backup_id: str) -> Path:
    if not _STAMP_RE.match(backup_id or "") or not (_backups_dir() / backup_id).is_dir():
        raise ConfigFileError(m.CFG_BACKUP_NOT_FOUND.format(id=backup_id))
    return _backups_dir() / backup_id


def backup_text(backup_id: str, rel: str) -> str:
    _path(rel)
    path = backup_dir(backup_id) / rel
    return path.read_text(encoding="utf-8") if path.exists() else ""


def restore(backup_id: str, now: datetime | None = None) -> Outcome:
    """Copy the files of a backup back to config/, after backing up the current versions."""
    try:
        folder = backup_dir(backup_id)
    except ConfigFileError as exc:
        return Outcome(False, str(exc))
    files = [rel for rel in EDITABLE if (folder / rel).exists()]
    if not files:
        return Outcome(False, m.CFG_BACKUP_EMPTY.format(id=backup_id))
    for rel in files:
        errors = validate(rel, (folder / rel).read_text(encoding="utf-8"))
        if errors:
            return Outcome(False, m.CFG_RESTORE_INVALID.format(path=rel, errors="; ".join(errors)))
    current = _new_backup(files, now)
    for rel in files:
        shutil.copy2(folder / rel, _path(rel))
    return Outcome(True, m.CFG_RESTORED.format(id=backup_id, files=", ".join(files), backup=current))


# --- hashes ------------------------------------------------------------------------------
@dataclass(frozen=True)
class Hashes:
    allocation: str               # stored in every recommendation
    config_set: str               # analysts + allocation + backtest (as stored by backtest runs)


def hashes() -> Hashes:
    def sha(rel: str) -> str:     # same bytes the loaders hash: raw bytes (analysts), decoded text (others)
        path = _path(rel)
        if not path.exists():
            return ""
        data = path.read_bytes() if rel.startswith("analysts/") else read(rel).encode("utf-8")
        return hashlib.sha256(data).hexdigest()

    roles = [(f"analysts/{n}", ANALYST_FILES[n]) for n in ANALYST_ORDER]
    roles += [("allocation", "allocation.toml"), ("backtest", "backtest.toml")]
    joined = "|".join(f"{role}={sha(rel)}" for role, rel in roles)
    return Hashes(sha("allocation.toml"), hashlib.sha256(joined.encode("utf-8")).hexdigest())
