"""Market universe (CVM open data): summary, search and lookup by ticker. Shared by the CLI and the UI."""

from __future__ import annotations

import sqlite3
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

from .. import messages, needs

FII_TYPES = ("brick", "paper", "fof", "hybrid", "unknown")


@dataclass(frozen=True)
class FiiMix:
    """What a FII owns, as shares of Total_Investido (CVM monthly report)."""
    reference_date: str
    real_estate: Decimal | None
    receivables: Decimal | None
    fii_shares: Decimal | None


@dataclass(frozen=True)
class UniverseItem:
    ticker: str
    name: str
    asset_class: str                       # stock | fii
    cnpj: str
    cvm_code: str | None
    group: str | None                      # stock: CVM sector; FII: reported segment
    fii_type: str | None                   # FIIs only: brick | paper | fof | hybrid | unknown
    mix: FiiMix | None
    reference_date: str                    # report the identity came from
    source: str                            # pt-BR "where this came from"


@dataclass(frozen=True)
class Summary:
    fii_count: int                         # listed FIIs with a usable ticker
    fii_ambiguous: int                     # listed FIIs left without a ticker (same ISIN in several funds)
    stock_tickers: int                     # exchange tickers of companies with an active registration
    company_count: int
    fii_reference: str | None              # newest report month
    company_reference: str | None
    fetched_at: str | None

    @property
    def empty(self) -> bool:
        return not self.fii_count and not self.stock_tickers


def summary(conn: sqlite3.Connection) -> Summary:
    one = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731
    return Summary(
        one("SELECT COUNT(*) FROM universe_fii WHERE listed = 1 AND ticker IS NOT NULL"),
        one("SELECT COUNT(*) FROM universe_fii WHERE listed = 1 AND ticker_status = 'ambiguous'"),
        one("SELECT COUNT(*) FROM universe_ticker t JOIN universe_company c ON c.cnpj = t.cnpj "
            "WHERE c.registration_status = 'Ativo'"),
        one("SELECT COUNT(DISTINCT t.cnpj) FROM universe_ticker t JOIN universe_company c ON c.cnpj = t.cnpj "
            "WHERE c.registration_status = 'Ativo'"),
        one("SELECT MAX(reference_date) FROM universe_fii"),
        one("SELECT MAX(reference_date) FROM universe_company"),
        one("SELECT MAX(fetched_at) FROM (SELECT fetched_at FROM universe_fii UNION ALL "
            "SELECT fetched_at FROM universe_company)"))


def _share(part: int | None, total: int | None) -> Decimal | None:
    if part is None or not total or total <= 0:
        return None
    return (Decimal(part) / Decimal(total)).quantize(Decimal("0.0001"))


def fii_type(mix: FiiMix | None, min_share: Decimal) -> str:
    """brick / paper / fof when that share of the investments is >= min_share; else hybrid."""
    if mix is None or all(v is None for v in (mix.real_estate, mix.receivables, mix.fii_shares)):
        return "unknown"
    for kind, value in (("brick", mix.real_estate), ("paper", mix.receivables), ("fof", mix.fii_shares)):
        if value is not None and value >= min_share:
            return kind
    return "hybrid"


def _mix(conn: sqlite3.Connection, cnpj: str) -> FiiMix | None:
    r = conn.execute("SELECT reference_date, invested_cents, real_estate_cents, receivables_cents, fii_shares_cents "
                     "FROM universe_fii_monthly WHERE cnpj = ? AND invested_cents > 0 "
                     "ORDER BY reference_date DESC LIMIT 1", (cnpj,)).fetchone()
    if r is None:
        return None
    total = r["invested_cents"]
    return FiiMix(r["reference_date"], _share(r["real_estate_cents"], total), _share(r["receivables_cents"], total),
                  _share(r["fii_shares_cents"], total))


def _fii(conn: sqlite3.Connection, r: sqlite3.Row, min_share: Decimal | None) -> UniverseItem:
    mix = _mix(conn, r["cnpj"])
    kind = None if min_share is None else fii_type(mix, min_share)
    return UniverseItem(r["ticker"], r["name"], "fii", r["cnpj"], None, r["segment"], kind, mix,
                        r["reference_date"], messages.UNIVERSE_SOURCE_FII.format(
                            file=r["source_file"], rows=r["source_rows"],
                            mix=mix.reference_date if mix else messages.UNIVERSE_NO_MIX))


def _stock(r: sqlite3.Row) -> UniverseItem:
    return UniverseItem(r["ticker"], r["name"], "stock", r["cnpj"], r["cvm_code"], r["sector"], None, None,
                        r["reference_date"], messages.UNIVERSE_SOURCE_STOCK.format(
                            file=r["source_file"], rows=r["source_rows"], ticker_rows=r["ticker_rows"]))


_FII_SQL = "SELECT * FROM universe_fii WHERE listed = 1 AND ticker IS NOT NULL"
_STOCK_SQL = ("SELECT t.ticker, t.source_rows AS ticker_rows, c.* FROM universe_ticker t "
              "JOIN universe_company c ON c.cnpj = t.cnpj WHERE c.registration_status = 'Ativo'")


def _fold(text: str | None) -> str:
    """Lowercase without accents, for searching."""
    return "".join(ch for ch in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(ch)).lower()


def search(conn: sqlite3.Connection, text: str = "", asset_class: str | None = None, limit: int = 200,
           cfg: needs.NeedsConfig | None = None) -> list[UniverseItem]:
    """Listed FIIs (with ticker) and tickers of active companies whose ticker, name or sector contains `text`."""
    min_share = (cfg or needs.load_config()).fii_type_min_share
    needle = _fold(text.strip())
    hits = []
    if asset_class in (None, "fii"):
        hits += [("fii", r) for r in conn.execute(_FII_SQL + " ORDER BY ticker")]
    if asset_class in (None, "stock"):
        hits += [("stock", r) for r in conn.execute(_STOCK_SQL + " ORDER BY t.ticker")]
    out = []
    for cls, r in hits:
        item = _fii(conn, r, min_share) if cls == "fii" else _stock(r)
        kind = messages.UNIVERSE_FII_TYPES[item.fii_type] if item.fii_type else ""
        if needle and not any(needle in _fold(v) for v in (item.ticker, item.name, item.group, kind)):
            continue
        out.append(item)
        if len(out) >= limit:
            break
    return out


def lookup(conn: sqlite3.Connection, ticker: str, cfg: needs.NeedsConfig | None = None,
           typed: bool = True) -> UniverseItem | None:
    """Exact ticker (case-insensitive) among listed FIIs and active companies. `typed=False` skips the FII type
    (and so config/candidates.toml)."""
    key = ticker.strip().upper()
    r = conn.execute(_FII_SQL + " AND ticker = ?", (key,)).fetchone()
    if r is not None:
        return _fii(conn, r, (cfg or needs.load_config()).fii_type_min_share if typed else None)
    r = conn.execute(_STOCK_SQL + " AND t.ticker = ?", (key,)).fetchone()
    return _stock(r) if r is not None else None


def sector_for(item: UniverseItem, cfg: needs.NeedsConfig | None = None) -> str | None:
    """Sector to store for a new candidate. Stocks: the CVM sector. FIIs: the type computed from what the fund
    owns (the segment reported to the CVM is often vague or wrong, e.g. a CRI fund reported as 'Logística')."""
    if item.asset_class != "fii":
        return item.group
    try:
        min_share = (cfg or needs.load_config()).fii_type_min_share
    except needs.NeedsConfigError:
        return None
    return messages.UNIVERSE_FII_TYPES[fii_type(item.mix, min_share)] if item.mix else None
