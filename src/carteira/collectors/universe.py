"""Market universe (CVM open data): every FII and listed company, for the candidate search.

FIIs: INF_MENSAL (geral = identity, complemento = size/yield/holders, ativo_passivo = what the fund owns).
Companies: FCA (geral = identity/sector/status, valor_mobiliario = exchange tickers); DFP/ITR statements and
share counts (composicao_capital) of the companies with an exchange ticker.
Nothing here touches `assets`, except filling EMPTY identifiers (CNPJ, CVM code, stock sector) of assets
whose ticker is found in the universe.
"""

from __future__ import annotations

import re
import sqlite3
import urllib.error
import zipfile
from datetime import date
from pathlib import Path
from typing import Callable

from .. import db, messages
from .common import CollectorError, CollectorResult, now_iso
from .cvm import (RAW_DIR, _cents, _check_columns, _digits, _member, _read_csv, download_if_changed,
                  parse_share_counts, parse_statement_lines)

SOURCE = "cvm-dados-abertos"
ISIN_FII_RE = re.compile(r"^BR([A-Z]{4})CTF\d{3}$")
STOCK_SECURITIES = ("Ações Ordinárias", "Ações Preferenciais", "Units")
TABLES = ("universe_fii", "universe_fii_monthly", "universe_company", "universe_ticker", "universe_company_statements",
          "universe_company_shares")

# ativo_passivo columns (all part of Total_Investido) -> bucket
REAL_ESTATE = ("Direitos_Bens_Imoveis", "Acoes_Sociedades_Atividades_FII", "Cotas_Sociedades_Atividades_FII")
RECEIVABLES = ("CRI", "CRI_CRA", "LCI", "LCI_LCA", "LIG", "Letras_Hipotecarias", "Debentures",
               "Cedulas_Debentures", "Notas_Promissorias", "CEPAC", "Certificados_Deposito_Valores_Mobiliarios")
FII_SHARES = ("FII",)


def fii_ticker(isin: str) -> str | None:
    """'BRHGLGCTF004' -> 'HGLG11' (B3 rule for fund shares); None when the ISIN is not a fund-share code."""
    match = ISIN_FII_RE.match((isin or "").strip().upper())
    return f"{match.group(1)}11" if match else None


def _months(iso: str) -> int:
    return int(iso[:4]) * 12 + int(iso[5:7])


def resolve_tickers(funds: list[dict], superseded_after_months: int) -> None:
    """Several funds reporting the same ISIN (a registration error, or an old CNPJ replaced by a new one).

    A fund whose newest report is more than `superseded_after_months` older than the newest one among them
    is 'superseded' and loses the ticker. If more than one fund remains, all of them are 'ambiguous' and
    none keeps the ticker: a fund must never get another fund's ticker (and so its price).
    """
    by_ticker: dict[str, list[dict]] = {}
    for row in funds:
        row["ticker_status"] = "derived" if row["ticker"] else "none"
        if row["ticker"]:
            by_ticker.setdefault(row["ticker"], []).append(row)
    for rows in by_ticker.values():
        if len(rows) < 2:
            continue
        newest = max(_months(r["reference_date"]) for r in rows)
        current = [r for r in rows if newest - _months(r["reference_date"]) <= superseded_after_months]
        for r in rows:
            if r not in current:
                r["ticker"], r["ticker_status"] = None, "superseded"
            elif len(current) > 1:
                r["ticker"], r["ticker_status"] = None, "ambiguous"


def _newer(entry: dict | None, ref: str, version: int) -> bool:
    return entry is None or (ref, version) >= (entry["_ref"], entry["_ver"])


def _sum_cents(row: dict, columns: tuple[str, ...]) -> int | None:
    values = [_cents(row.get(c) or "") for c in columns]
    present = [v for v in values if v is not None]
    return sum(present) if present else None


# --- FII -------------------------------------------------------------------------
def parse_fii(zip_path: Path) -> tuple[dict[str, dict], dict[tuple[str, str], dict]]:
    """(identity by cnpj, monthly rows by (cnpj, reference_date)); newest Versao wins."""
    funds: dict[str, dict] = {}
    parts: dict[tuple[str, str], dict] = {}
    with zipfile.ZipFile(zip_path) as zf:
        for part, required in (
            ("geral", ("CNPJ_Fundo_Classe", "Data_Referencia", "Versao", "Nome_Fundo_Classe", "Codigo_ISIN",
                       "Segmento_Atuacao", "Publico_Alvo", "Fundo_Exclusivo", "Mercado_Negociacao_Bolsa")),
            ("complemento", ("CNPJ_Fundo_Classe", "Data_Referencia", "Versao", "Valor_Ativo", "Patrimonio_Liquido",
                             "Cotas_Emitidas", "Percentual_Dividend_Yield_Mes", "Total_Numero_Cotistas")),
            ("ativo_passivo", ("CNPJ_Fundo_Classe", "Data_Referencia", "Versao", "Total_Passivo",
                               "Total_Investido", *REAL_ESTATE, *RECEIVABLES, *FII_SHARES)),
        ):
            member = _member(zf, part)
            if member is None:
                raise CollectorError(messages.UPDATE_BAD_PAYLOAD.format(detail=f"{part}?"))
            reader = _read_csv(zf, member)
            _check_columns(reader, required)
            where = member.rsplit("/", 1)[-1]
            for r in reader:
                cnpj, ref, version = _digits(r["CNPJ_Fundo_Classe"]), r["Data_Referencia"], int(r["Versao"] or 0)
                if len(cnpj) != 14:
                    continue
                tag = f"{where}#{reader.line_num}"
                if part == "geral":
                    if _newer(funds.get(cnpj), ref, version):
                        isin = r["Codigo_ISIN"].strip()
                        funds[cnpj] = {
                            "_ref": ref, "_ver": version, "cnpj": cnpj, "ticker": fii_ticker(isin),
                            "isin": isin or None, "name": r["Nome_Fundo_Classe"].strip(),
                            "segment": r["Segmento_Atuacao"].strip() or None,
                            "target_public": r["Publico_Alvo"].strip() or None,
                            "exclusive": int(r["Fundo_Exclusivo"].strip().upper() == "S"),
                            "listed": int(r["Mercado_Negociacao_Bolsa"].strip().upper() == "S"),
                            "reference_date": ref, "source_rows": tag}
                    continue
                entry = parts.setdefault((cnpj, ref), {})
                if _newer(entry.get(part), ref, version):
                    entry[part] = {"_ref": ref, "_ver": version, "row": r, "tag": tag}
    monthly = {}
    for (cnpj, ref), entry in parts.items():
        c = entry.get("complemento", {}).get("row", {})
        a = entry.get("ativo_passivo", {}).get("row", {})
        dy, holders, shares = (c.get("Percentual_Dividend_Yield_Mes") or "").strip(), \
            (c.get("Total_Numero_Cotistas") or "").strip(), (c.get("Cotas_Emitidas") or "").strip()
        monthly[(cnpj, ref)] = {
            "cnpj": cnpj, "reference_date": ref,
            "net_worth_cents": _cents(c.get("Patrimonio_Liquido") or ""),
            "shares_outstanding": float(shares) if shares else None,
            "dividend_yield_month": float(dy) if dy else None,
            "holders": int(float(holders)) if holders else None,
            "total_assets_cents": _cents(c.get("Valor_Ativo") or ""),
            "liabilities_cents": _cents(a.get("Total_Passivo") or ""),
            "invested_cents": _cents(a.get("Total_Investido") or ""),
            "real_estate_cents": _sum_cents(a, REAL_ESTATE),
            "receivables_cents": _sum_cents(a, RECEIVABLES),
            "fii_shares_cents": _sum_cents(a, FII_SHARES),
            "source_rows": ";".join(entry[p]["tag"] for p in ("complemento", "ativo_passivo") if p in entry),
        }
    return funds, monthly


# --- companies (FCA) -----------------------------------------------------------------
def parse_fca(zip_path: Path) -> tuple[dict[str, dict], dict[str, list[dict]]]:
    """(company identity by cnpj, exchange tickers by cnpj) from the newest FCA of each company."""
    companies: dict[str, dict] = {}
    securities: dict[str, dict] = {}            # cnpj -> {"_ref", "_ver", "rows": [...]}
    with zipfile.ZipFile(zip_path) as zf:
        member = _member(zf, "_geral_")
        if member is None:
            raise CollectorError(messages.UPDATE_BAD_PAYLOAD.format(detail="geral?"))
        reader = _read_csv(zf, member)
        _check_columns(reader, ("CNPJ_Companhia", "Data_Referencia", "Versao", "Nome_Empresarial", "Codigo_CVM",
                                "Setor_Atividade", "Situacao_Registro_CVM", "Situacao_Emissor"))
        where = member.rsplit("/", 1)[-1]
        for r in reader:
            cnpj, ref, version = _digits(r["CNPJ_Companhia"]), r["Data_Referencia"], int(r["Versao"] or 0)
            if len(cnpj) != 14 or not _newer(companies.get(cnpj), ref, version):
                continue
            code = r["Codigo_CVM"].strip()
            companies[cnpj] = {
                "_ref": ref, "_ver": version, "cnpj": cnpj,
                "cvm_code": str(int(code)) if code.isdigit() and int(code) else None,
                "name": r["Nome_Empresarial"].strip(), "sector": r["Setor_Atividade"].strip() or None,
                "registration_status": r["Situacao_Registro_CVM"].strip() or None,
                "issuer_status": r["Situacao_Emissor"].strip() or None,
                "reference_date": ref, "source_rows": f"{where}#{reader.line_num}"}

        member = _member(zf, "_valor_mobiliario_")
        if member is None:
            raise CollectorError(messages.UPDATE_BAD_PAYLOAD.format(detail="valor_mobiliario?"))
        reader = _read_csv(zf, member)
        _check_columns(reader, ("CNPJ_Companhia", "Data_Referencia", "Versao", "Valor_Mobiliario",
                                "Codigo_Negociacao", "Mercado", "Data_Fim_Negociacao", "Segmento"))
        where = member.rsplit("/", 1)[-1]
        for r in reader:
            cnpj, ref, version = _digits(r["CNPJ_Companhia"]), r["Data_Referencia"], int(r["Versao"] or 0)
            entry = securities.get(cnpj)
            if entry is None or (ref, version) > (entry["_ref"], entry["_ver"]):
                entry = securities[cnpj] = {"_ref": ref, "_ver": version, "rows": []}
            elif (ref, version) < (entry["_ref"], entry["_ver"]):
                continue
            ticker = r["Codigo_Negociacao"].strip().upper()
            if (not ticker or r["Mercado"].strip() != "Bolsa" or r["Data_Fim_Negociacao"].strip()
                    or r["Valor_Mobiliario"].strip() not in STOCK_SECURITIES):
                continue
            entry["rows"].append({"ticker": ticker, "cnpj": cnpj, "security": r["Valor_Mobiliario"].strip(),
                                  "listing_segment": r["Segmento"].strip() or None, "reference_date": ref,
                                  "source_rows": f"{where}#{reader.line_num}"})
    tickers = {cnpj: e["rows"] for cnpj, e in securities.items()}
    return companies, tickers


# --- storage -----------------------------------------------------------------------
def _clean(row: dict) -> dict:
    return {k: v for k, v in row.items() if not k.startswith("_")}


def _replace(conn: sqlite3.Connection, table: str, rows: list[dict]) -> None:
    conn.execute(f"DELETE FROM {table}")
    if rows:
        cols = list(rows[0])
        conn.executemany(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)})",
                         rows)


def _upsert(conn: sqlite3.Connection, table: str, rows: list[dict], keys: tuple[str, ...]) -> None:
    if not rows:
        return
    cols = list(rows[0])
    sets = ", ".join(f"{c} = excluded.{c}" for c in cols if c not in keys)
    conn.executemany(
        f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)}) "
        f"ON CONFLICT ({', '.join(keys)}) DO UPDATE SET {sets}", rows)


def parse_company_files(zip_path: Path, wanted: set[str]) -> tuple[list[dict], list[dict]]:
    """(statements, share counts) of the companies whose CNPJ digits are in `wanted`."""
    statements = parse_statement_lines(zip_path, lambda cnpj, _code: cnpj if cnpj in wanted else None)
    shares = parse_share_counts(zip_path, wanted.__contains__)
    return [{"cnpj": r.pop("key"), **r} for r in statements], shares


def _count(conn: sqlite3.Connection) -> int:
    return sum(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES)


def fill_asset_ids(conn: sqlite3.Connection) -> list[str]:
    """Fill EMPTY cnpj / cvm_code (and stock sector) of assets found in the universe by ticker. Never overwrites."""
    filled = []
    rows = conn.execute("SELECT id, ticker, asset_class, cnpj, cvm_code, sector FROM assets "
                        "WHERE asset_class IN ('fii', 'stock') AND ticker IS NOT NULL ORDER BY ticker").fetchall()
    for a in rows:
        if a["asset_class"] == "fii":
            match = conn.execute("SELECT cnpj FROM universe_fii WHERE ticker = ? ORDER BY listed DESC, "
                                 "reference_date DESC LIMIT 1", (a["ticker"],)).fetchone()
            changes = {"cnpj": match["cnpj"]} if match and not a["cnpj"] else {}
        else:
            match = conn.execute("SELECT c.cnpj, c.cvm_code, c.sector FROM universe_ticker t "
                                 "JOIN universe_company c ON c.cnpj = t.cnpj WHERE t.ticker = ?",
                                 (a["ticker"],)).fetchone()
            changes = {}
            if match:
                if not a["cnpj"]:
                    changes["cnpj"] = match["cnpj"]
                if not a["cvm_code"] and match["cvm_code"]:
                    changes["cvm_code"] = match["cvm_code"]
                if not a["sector"] and match["sector"]:
                    changes["sector"] = match["sector"]
        if changes:
            conn.execute(f"UPDATE assets SET {', '.join(f'{k} = ?' for k in changes)} WHERE id = ?",
                         (*changes.values(), a["id"]))
            filled.append(messages.UNIVERSE_FILLED_ITEM.format(
                ticker=a["ticker"], fields=", ".join(messages.UNIVERSE_FIELD_LABELS[k] for k in changes)))
    conn.commit()
    return filled


# --- collector -----------------------------------------------------------------------
def collect(conn: sqlite3.Connection, sources: dict,
            download: Callable[[str, Path], bool] = download_if_changed,
            raw_dir: Path | None = None, today: date | None = None) -> CollectorResult:
    cvm_cfg, cfg = sources["cvm"], sources["universe"]
    raw_dir = RAW_DIR if raw_dir is None else raw_dir
    today = today or date.today()
    result = CollectorResult("universe")
    years = sorted(today.year - i for i in range(cvm_cfg.get("years_back", 1) + 1))
    before = _count(conn)
    fetched_at = now_iso()

    def fetch(template: str, parser, years=years):
        out, complete = [], True
        for year in years:
            url = template.format(year=year)
            dest = raw_dir / url.rsplit("/", 1)[-1]
            try:
                download(url, dest)
                out.append((dest.name, parser(dest)))
            except urllib.error.HTTPError as exc:
                if exc.code == 404 and year == today.year:
                    continue                    # this year's file is not published yet
                result.failures.append(f"{dest.name}: " + messages.UPDATE_NETWORK_ERROR.format(detail=exc))
                complete = False
            except (urllib.error.URLError, OSError) as exc:
                result.failures.append(f"{dest.name}: " + messages.UPDATE_NETWORK_ERROR.format(detail=exc))
                complete = False
            except (CollectorError, zipfile.BadZipFile, ValueError, KeyError) as exc:
                result.failures.append(f"{dest.name}: {exc}")
                complete = False
        return out, complete

    def stamp(row: dict, file: str) -> dict:
        return {**_clean(row), "source": SOURCE, "fetched_at": fetched_at, "source_file": file}

    # FIIs: identity of the newest report across years; monthly rows of listed funds
    fii_parts, fii_ok = fetch(cvm_cfg["fii_url_template"], parse_fii)
    funds: dict[str, tuple[dict, str]] = {}
    for file, (identity, _) in fii_parts:
        for cnpj, row in identity.items():
            if cnpj not in funds or _newer(funds[cnpj][0], row["_ref"], row["_ver"]):
                funds[cnpj] = (row, file)
    resolve_tickers([row for row, _ in funds.values()], cfg["superseded_after_months"])
    listed = {cnpj for cnpj, (row, _) in funds.items() if row["listed"]}
    monthly = [stamp(row, file) for file, (_, rows) in fii_parts for row in rows.values() if row["cnpj"] in listed]

    # companies: identity and tickers of the newest FCA across years
    fca_parts, fca_ok = fetch(cfg["fca_url_template"], parse_fca)
    companies: dict[str, tuple[dict, str]] = {}
    tickers: dict[str, tuple[str, list[dict], str]] = {}
    for file, (identity, by_cnpj) in fca_parts:
        for cnpj, row in identity.items():
            if cnpj not in companies or _newer(companies[cnpj][0], row["_ref"], row["_ver"]):
                companies[cnpj] = (row, file)
        for cnpj, rows in by_cnpj.items():
            ref = rows[0]["reference_date"] if rows else ""
            if cnpj not in tickers or ref >= tickers[cnpj][0]:
                tickers[cnpj] = (ref, rows, file)

    # statements and share counts of companies with an exchange ticker (DFP = annual, ITR = quarterly)
    listed_companies = {row["cnpj"] for _, rows, _ in tickers.values() for row in rows}
    statement_years = sorted(today.year - i for i in range(cfg.get("statements_years_back", 2) + 1))
    statements, shares = [], []
    if listed_companies:
        for period_type, key in (("DFP", "dfp_url_template"), ("ITR", "itr_url_template")):
            parts, _ = fetch(cvm_cfg[key], lambda p: parse_company_files(p, listed_companies), statement_years)
            for file, (stmt_rows, share_rows) in parts:
                statements += [{**stamp(r, file), "period_type": period_type} for r in stmt_rows]
                shares += [{**stamp(r, file), "period_type": period_type} for r in share_rows]

    with conn:
        _upsert(conn, "universe_company_statements", statements, ("cnpj", "reference_date", "period_type"))
        _upsert(conn, "universe_company_shares", shares, ("cnpj", "reference_date", "period_type"))
        if fii_parts and fii_ok:                # never wipe the stored universe after a partial download
            _replace(conn, "universe_fii", [stamp(row, file) for row, file in funds.values()])
        _upsert(conn, "universe_fii_monthly", monthly, ("cnpj", "reference_date"))
        if fca_parts and fca_ok:
            _replace(conn, "universe_company", [stamp(row, file) for row, file in companies.values()])
            seen: dict[str, dict] = {}
            for _, rows, file in tickers.values():
                for row in rows:
                    seen.setdefault(row["ticker"], stamp(row, file))
            _replace(conn, "universe_ticker", list(seen.values()))
    result.added = max(0, _count(conn) - before)
    filled = fill_asset_ids(conn)
    if filled:
        result.warnings.append(messages.UNIVERSE_FILLED.format(items="; ".join(filled)))
    return result
