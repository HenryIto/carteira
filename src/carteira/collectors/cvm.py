"""CVM open data: FII monthly reports (INF_MENSAL) and company DFP/ITR statements."""

from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
import urllib.error
import urllib.request
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Callable

from .. import db, messages
from .common import CollectorError, CollectorResult, now_iso

SOURCE = "cvm-dados-abertos"
RAW_DIR = db.PROJECT_ROOT / "data" / "raw"
USER_AGENT = "carteira/0.1"

# account code -> (statement, field)
ACCOUNTS = {
    "1.01.01": ("BPA", "cash"), "1.01.02": ("BPA", "cash"),
    "2.01.04": ("BPP", "debt"), "2.02.01": ("BPP", "debt"), "2.03": ("BPP", "equity"),
    "3.01": ("DRE", "revenue"), "3.05": ("DRE", "ebit"), "3.11": ("DRE", "net_income"),
}
SUMMED = {"cash", "debt"}  # fields made of several accounts


# --- download with cache -----------------------------------------------------
def download_if_changed(url: str, dest: Path, opener: Callable = urllib.request.urlopen) -> bool:
    """Download `url` to `dest` unless the cached copy is current. Returns True if downloaded.

    Uses ETag / Last-Modified (conditional request) and the size as a fallback check.
    Raises urllib errors (404 included); the caller translates them.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    meta_file = dest.with_name(dest.name + ".meta.json")
    meta: dict = {}
    if dest.exists() and meta_file.exists():
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
    headers = {"User-Agent": USER_AGENT}
    if meta.get("etag"):
        headers["If-None-Match"] = meta["etag"]
    if meta.get("last_modified"):
        headers["If-Modified-Since"] = meta["last_modified"]
    try:
        resp = opener(urllib.request.Request(url, headers=headers), timeout=300)
    except urllib.error.HTTPError as exc:
        if exc.code == 304 and meta:
            return False
        raise
    with resp:
        new = {"etag": resp.headers.get("ETag"), "last_modified": resp.headers.get("Last-Modified"),
               "size": int(resp.headers.get("Content-Length") or -1)}
        if meta and new["size"] == meta.get("size") and (
                new["etag"] == meta.get("etag") and new["last_modified"] == meta.get("last_modified")):
            return False  # server ignored the conditional request but nothing changed
        tmp = dest.with_name(dest.name + ".part")
        tmp.write_bytes(resp.read())
    new["size"] = tmp.stat().st_size
    tmp.replace(dest)
    meta_file.write_text(json.dumps(new), encoding="utf-8")
    return True


# --- helpers -------------------------------------------------------------------
def _digits(text: str) -> str:
    return "".join(ch for ch in text if ch.isdigit())


def _cents(value: str, scale: int = 1) -> int | None:
    value = value.strip()
    if not value:
        return None
    return int((Decimal(value) * scale * 100).to_integral_value())


def _read_csv(zf: zipfile.ZipFile, member: str):
    """DictReader over a zip member (ISO-8859-1, ';'). Rows expose the physical line via .line_num."""
    reader = csv.DictReader(io.TextIOWrapper(zf.open(member), encoding="latin-1", newline=""),
                            delimiter=";")
    return reader


def _member(zf: zipfile.ZipFile, part: str) -> str | None:
    for name in zf.namelist():
        if part in name:
            return name
    return None


def _check_columns(reader, required: tuple[str, ...]) -> None:
    missing = [c for c in required if c not in (reader.fieldnames or [])]
    if missing:
        raise CollectorError(messages.UPDATE_MISSING_COLUMNS.format(columns=", ".join(missing)))


# --- FII ---------------------------------------------------------------------
def parse_fii(zip_path: Path, by_cnpj: dict[str, int]) -> list[dict]:
    """Monthly rows of the FIIs in `by_cnpj` (digits -> asset_id); newest Versao per month."""
    rows: dict[tuple[int, str], dict] = {}
    with zipfile.ZipFile(zip_path) as zf:
        for part, required in (
            ("complemento", ("CNPJ_Fundo_Classe", "Data_Referencia", "Versao", "Valor_Ativo",
                             "Patrimonio_Liquido", "Cotas_Emitidas", "Valor_Patrimonial_Cotas",
                             "Percentual_Dividend_Yield_Mes")),
            ("ativo_passivo", ("CNPJ_Fundo_Classe", "Data_Referencia", "Versao", "Total_Passivo")),
        ):
            member = _member(zf, part)
            if member is None:
                raise CollectorError(messages.UPDATE_BAD_PAYLOAD.format(detail=f"{part}?"))
            reader = _read_csv(zf, member)
            _check_columns(reader, required)
            for r in reader:
                asset_id = by_cnpj.get(_digits(r["CNPJ_Fundo_Classe"]))
                if asset_id is None:
                    continue
                key = (asset_id, r["Data_Referencia"])
                entry = rows.setdefault(key, {"asset_id": asset_id, "reference_date": r["Data_Referencia"],
                                              "versions": {}})
                version = int(r["Versao"] or 0)
                if version >= entry["versions"].get(part, (-1,))[0]:
                    entry["versions"][part] = (version, r, f"{part}#{reader.line_num}")
    out = []
    for entry in rows.values():
        comp = entry["versions"].get("complemento")
        passive = entry["versions"].get("ativo_passivo")
        c = comp[1] if comp else {}
        yield_month = float(c["Percentual_Dividend_Yield_Mes"]) if c.get("Percentual_Dividend_Yield_Mes") else None
        nav_share = c.get("Valor_Patrimonial_Cotas")
        dps = (round(yield_month * float(nav_share) * 100)
               if yield_month is not None and nav_share else None)
        out.append({
            "asset_id": entry["asset_id"], "reference_date": entry["reference_date"],
            "net_worth_cents": _cents(c.get("Patrimonio_Liquido", "")),
            "shares_outstanding": float(c["Cotas_Emitidas"]) if c.get("Cotas_Emitidas") else None,
            "dividend_yield_month": yield_month, "dividend_per_share_cents": dps,
            "total_assets_cents": _cents(c.get("Valor_Ativo", "")),
            "liabilities_cents": _cents(passive[1]["Total_Passivo"]) if passive else None,
            "source_rows": ";".join(p[2] for p in (comp, passive) if p),
        })
    return out


# --- companies (DFP / ITR) -----------------------------------------------------
STATEMENT_COLUMNS = ("CNPJ_CIA", "DT_REFER", "VERSAO", "CD_CVM", "ESCALA_MOEDA", "ORDEM_EXERC", "DT_FIM_EXERC",
                     "CD_CONTA", "VL_CONTA")


def parse_statement_lines(zip_path: Path, key_of: Callable[[str, str], object]) -> list[dict]:
    """Key lines per company and reference date (consolidated preferred), as rows with a "key".

    `key_of(cnpj_digits, cvm_code_without_zeros)` returns the key of a wanted company, or None to skip it.
    """
    # (key, ref) -> scope -> field -> list of candidates
    found: dict[tuple[object, str], dict[str, dict[str, list]]] = {}
    keys: dict[tuple[str, str], object] = {}
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.namelist():
            m = re.search(r"_(BPA|BPP|DRE)_(con|ind)_\d{4}\.csv$", member)
            if not m:
                continue
            statement, scope = m.groups()
            reader = csv.reader(io.TextIOWrapper(zf.open(member), encoding="latin-1", newline=""), delimiter=";")
            header = next(reader, [])
            missing = [c for c in STATEMENT_COLUMNS if c not in header]
            if missing:
                raise CollectorError(messages.UPDATE_MISSING_COLUMNS.format(columns=", ".join(missing)))
            i = {c: header.index(c) for c in (*STATEMENT_COLUMNS, "DT_INI_EXERC") if c in header}
            i_code, i_ref, i_end, i_order = i["CD_CONTA"], i["DT_REFER"], i["DT_FIM_EXERC"], i["ORDEM_EXERC"]
            i_start = i.get("DT_INI_EXERC")
            tag = member.rsplit("_cia_aberta_", 1)[-1][:-9]
            for r in reader:
                spec = ACCOUNTS.get(r[i_code])
                if spec is None or spec[0] != statement:
                    continue
                if "PEN" in r[i_order].upper() or r[i_end] != r[i_ref]:
                    continue  # only the current period
                ids = (_digits(r[i["CNPJ_CIA"]]), r[i["CD_CVM"]].strip().lstrip("0"))
                if ids not in keys:
                    keys[ids] = key_of(*ids)
                key = keys[ids]
                if key is None:
                    continue
                scale = 1000 if r[i["ESCALA_MOEDA"]].strip().upper() == "MIL" else 1
                cand = (int(r[i["VERSAO"]] or 0), r[i_start] if i_start is not None else "", r[i_code],
                        _cents(r[i["VL_CONTA"]], scale), f"{tag}#{reader.line_num}")
                found.setdefault((key, r[i_ref]), {}).setdefault(scope, {}).setdefault(spec[1], []).append(cand)

    out = []
    for (key, ref), scopes in found.items():
        fields = scopes.get("con") or scopes.get("ind")
        values: dict[str, int | None] = {}
        refs, period_start = [], None
        for name, cands in fields.items():
            top = max(c[0] for c in cands)
            best = [c for c in cands if c[0] == top]
            if name in SUMMED:  # sum the distinct accounts (latest version of each)
                by_code: dict[str, tuple] = {}
                for c in best:
                    by_code.setdefault(c[2], c)
                chosen = list(by_code.values())
                values[name] = sum(c[3] or 0 for c in chosen)
            else:  # income lines: accumulated period (earliest start) of the newest version
                chosen = [min(best, key=lambda c: c[1])]
                values[name] = chosen[0][3]
                if chosen[0][1] and (name == "revenue" or period_start is None):
                    period_start = chosen[0][1]
            refs.extend(f"{name}={c[4]}" for c in chosen)
        out.append({"key": key, "reference_date": ref, "period_start": period_start,
                    "revenue_cents": values.get("revenue"), "net_income_cents": values.get("net_income"),
                    "ebit_cents": values.get("ebit"), "equity_cents": values.get("equity"),
                    "gross_debt_cents": values.get("debt"), "cash_cents": values.get("cash"),
                    "source_rows": ";".join(refs)})
    return out


def parse_statements(zip_path: Path, by_cnpj: dict[str, int], by_cvm: dict[str, int]) -> list[dict]:
    """Key lines of the companies we hold, per reference date (consolidated preferred)."""
    rows = parse_statement_lines(zip_path, lambda cnpj, code: by_cvm.get(code) or by_cnpj.get(cnpj))
    return [{"asset_id": r.pop("key"), **r} for r in rows]


SHARE_COLUMNS = ("CNPJ_CIA", "DT_REFER", "VERSAO", "QT_ACAO_ORDIN_CAP_INTEGR", "QT_ACAO_PREF_CAP_INTEGR",
                 "QT_ACAO_TOTAL_CAP_INTEGR", "QT_ACAO_ORDIN_TESOURO", "QT_ACAO_PREF_TESOURO", "QT_ACAO_TOTAL_TESOURO")


def parse_share_counts(zip_path: Path, wanted: Callable[[str], bool]) -> list[dict]:
    """Share counts (composicao_capital) per company (CNPJ digits) and reference date; newest VERSAO wins.

    A zip without the member gives no rows (older layouts).
    """
    best: dict[tuple[str, str], dict] = {}
    with zipfile.ZipFile(zip_path) as zf:
        member = _member(zf, "_composicao_capital_")
        if member is None:
            return []
        reader = _read_csv(zf, member)
        _check_columns(reader, SHARE_COLUMNS)
        where = member.rsplit("/", 1)[-1]
        for r in reader:
            cnpj = _digits(r["CNPJ_CIA"])
            if not wanted(cnpj):
                continue
            version = int(r["VERSAO"] or 0)
            key = (cnpj, r["DT_REFER"])
            if key in best and best[key]["_ver"] > version:
                continue
            count = lambda col: int(Decimal(r[col].strip() or "0"))  # noqa: E731
            best[key] = {"_ver": version, "cnpj": cnpj, "reference_date": r["DT_REFER"],
                         "ordinary": count("QT_ACAO_ORDIN_CAP_INTEGR"), "preferred": count("QT_ACAO_PREF_CAP_INTEGR"),
                         "total": count("QT_ACAO_TOTAL_CAP_INTEGR"),
                         "ordinary_treasury": count("QT_ACAO_ORDIN_TESOURO"),
                         "preferred_treasury": count("QT_ACAO_PREF_TESOURO"),
                         "treasury": count("QT_ACAO_TOTAL_TESOURO"), "source_rows": f"{where}#{reader.line_num}"}
    return [{k: v for k, v in row.items() if k != "_ver"} for row in best.values()]


# --- storage -------------------------------------------------------------------
def _upsert(conn: sqlite3.Connection, table: str, rows: list[dict], keys: tuple[str, ...]) -> None:
    if not rows:
        return
    cols = list(rows[0])
    sets = ", ".join(f"{c} = excluded.{c}" for c in cols if c not in keys)
    conn.executemany(
        f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)}) "
        f"ON CONFLICT ({', '.join(keys)}) DO UPDATE SET {sets}", rows)


def _count(conn: sqlite3.Connection, table: str) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


# --- collector -----------------------------------------------------------------
def collect(conn: sqlite3.Connection, sources: dict,
            download: Callable[[str, Path], bool] = download_if_changed,
            raw_dir: Path | None = None, today: date | None = None) -> CollectorResult:
    cfg = sources["cvm"]
    raw_dir = RAW_DIR if raw_dir is None else raw_dir
    today = today or date.today()
    result = CollectorResult("cvm")

    assets = conn.execute(
        "SELECT id, ticker, asset_class, cnpj, cvm_code FROM assets "
        "WHERE asset_class IN ('fii', 'stock') ORDER BY ticker").fetchall()
    fii_ids = {_digits(a["cnpj"]): a["id"] for a in assets if a["asset_class"] == "fii" and a["cnpj"]}
    stock_cnpj = {_digits(a["cnpj"]): a["id"] for a in assets if a["asset_class"] == "stock" and a["cnpj"]}
    stock_cvm = {a["cvm_code"]: a["id"] for a in assets if a["asset_class"] == "stock" and a["cvm_code"]}
    for a in assets:
        if not a["cnpj"] and not (a["asset_class"] == "stock" and a["cvm_code"]):
            result.warnings.append(messages.CVM_WARN_MISSING_ID.format(ticker=a["ticker"]))
    if not fii_ids and not stock_cnpj and not stock_cvm:
        return result

    before = _count(conn, "fii_monthly") + _count(conn, "company_statements")
    fetched_at = now_iso()
    years = [today.year - i for i in range(cfg.get("years_back", 1) + 1)]
    plan = []  # (label, template key, parser)
    if fii_ids:
        plan.append(("fii_monthly", "fii_url_template", lambda p: parse_fii(p, fii_ids), None))
    if stock_cnpj or stock_cvm:
        for kind, key in (("DFP", "dfp_url_template"), ("ITR", "itr_url_template")):
            plan.append(("company_statements", key,
                         lambda p: parse_statements(p, stock_cnpj, stock_cvm), kind))

    seen: set[int] = set()
    for table, key, parser, period_type in plan:
        for year in years:
            url = cfg[key].format(year=year)
            dest = raw_dir / url.rsplit("/", 1)[-1]
            try:
                download(url, dest)
                rows = parser(dest)
            except urllib.error.HTTPError as exc:
                if exc.code == 404 and year == today.year:
                    continue  # this year's file is not published yet
                result.failures.append(f"{dest.name}: " + messages.UPDATE_NETWORK_ERROR.format(detail=exc))
                continue
            except (urllib.error.URLError, OSError) as exc:
                result.failures.append(f"{dest.name}: " + messages.UPDATE_NETWORK_ERROR.format(detail=exc))
                continue
            except (CollectorError, zipfile.BadZipFile, ValueError, KeyError) as exc:
                result.failures.append(f"{dest.name}: {exc}")
                continue
            for r in rows:
                r.update(source=SOURCE, fetched_at=fetched_at, source_file=dest.name)
                if period_type:
                    r["period_type"] = period_type
                seen.add(r["asset_id"])
            with conn:
                _upsert(conn, table, rows,
                        ("asset_id", "reference_date") + (("period_type",) if period_type else ()))

    tickers = {a["id"]: a["ticker"] for a in assets}
    for a in assets:
        has_id = a["cnpj"] or (a["asset_class"] == "stock" and a["cvm_code"])
        if has_id and a["id"] not in seen and not result.failures:
            result.warnings.append(messages.CVM_WARN_NO_DATA.format(ticker=tickers[a["id"]]))
    result.added = _count(conn, "fii_monthly") + _count(conn, "company_statements") - before
    return result
