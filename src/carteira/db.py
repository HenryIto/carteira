"""SQLite storage. Money is integer cents; dates are ISO 8601 text."""

from __future__ import annotations

import json
import sqlite3
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import messages

ASSET_CLASSES = ("stock", "fii", "fund", "fixed_income")
INDEX_TYPES = ("CDI", "IPCA", "PRE", "SELIC")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_FILE = PROJECT_ROOT / "config" / "carteira.json"
DEFAULT_DB_PATH = "data/carteira.db"

# documents is also rebuilt by _migrate (SQLite cannot alter a CHECK), hence the template.
DOCUMENTS_TABLE = """
CREATE TABLE __NAME__ (
    id INTEGER PRIMARY KEY,
    sha256 TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    asset_id INTEGER REFERENCES assets (id),
    manager TEXT,
    doc_type TEXT,
    reference_month TEXT,                -- YYYY-MM
    status TEXT NOT NULL
        CHECK (status IN ('pending_extraction', 'needs_review', 'duplicate',
                          'extracted', 'extraction_failed')),
    reason TEXT,                         -- why it needs review / why extraction failed
    stored_path TEXT NOT NULL,           -- relative to the data folder, '/' separators
    first_seen_at TEXT NOT NULL
)
"""
DOCUMENTS_INDEX = """
CREATE UNIQUE INDEX IF NOT EXISTS idx_documents_sha256
    ON documents (sha256) WHERE status != 'duplicate'
"""

# target_pct is stored in hundredths of a percent (2550 == 25.50%) to avoid floats.
SCHEMA = """
CREATE TABLE IF NOT EXISTS assets (
    id INTEGER PRIMARY KEY,
    ticker TEXT UNIQUE,
    name TEXT NOT NULL,
    asset_class TEXT NOT NULL
        CHECK (asset_class IN ('stock', 'fii', 'fund', 'fixed_income')),
    sector TEXT,
    cnpj TEXT,                           -- 14 digits, no punctuation (FIIs, companies)
    cvm_code TEXT,                       -- CVM registration code, no leading zeros (companies)
    is_candidate INTEGER NOT NULL DEFAULT 0   -- 1 = considered for new contributions without a position
);
-- Fixed income has no ticker: identify it by name.
CREATE UNIQUE INDEX IF NOT EXISTS idx_assets_name_no_ticker
    ON assets (name) WHERE ticker IS NULL;

CREATE TABLE IF NOT EXISTS positions (
    id INTEGER PRIMARY KEY,
    asset_id INTEGER NOT NULL REFERENCES assets (id),
    quantity REAL NOT NULL,
    avg_price INTEGER NOT NULL,          -- cents
    as_of_date TEXT NOT NULL,            -- ISO 8601
    issuer TEXT,
    index_type TEXT,
    rate REAL,                           -- percent (e.g. 110 for 110% CDI)
    maturity_date TEXT,                  -- ISO 8601
    invested_amount INTEGER,             -- cents
    credit_rating TEXT,                  -- manual (e.g. AAA); NULL = unknown
    fgc_covered INTEGER,                 -- manual: 1 / 0; NULL = unknown
    liquidity TEXT CHECK (liquidity IS NULL OR liquidity IN ('daily', 'at_maturity')),
    UNIQUE (asset_id, as_of_date)
);

CREATE TABLE IF NOT EXISTS target_allocation (
    asset_class TEXT PRIMARY KEY
        CHECK (asset_class IN ('stock', 'fii', 'fund', 'fixed_income')),
    target_pct INTEGER NOT NULL CHECK (target_pct BETWEEN 0 AND 10000)
);

-- Market data (collectors). New tables only, so CREATE IF NOT EXISTS migrates old DBs.
CREATE TABLE IF NOT EXISTS prices (
    asset_id INTEGER NOT NULL REFERENCES assets (id),
    date TEXT NOT NULL,                  -- ISO 8601
    close_cents INTEGER NOT NULL,
    source TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (asset_id, date)
);

CREATE TABLE IF NOT EXISTS rates (
    name TEXT NOT NULL,                  -- selic (% a.a.), cdi (% a.a.), ipca (% a.m.)
    date TEXT NOT NULL,
    value REAL NOT NULL,
    source TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (name, date)
);

CREATE TABLE IF NOT EXISTS treasury_bonds (
    bond_name TEXT NOT NULL,
    maturity_date TEXT NOT NULL,
    date TEXT NOT NULL,
    buy_rate REAL,                       -- % a.a.
    sell_rate REAL,
    buy_price_cents INTEGER,
    sell_price_cents INTEGER,
    source TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (bond_name, maturity_date, date)
);

-- CVM open data. Money in integer cents. source_file is the cached zip name and
-- source_rows lists "<member>#<line>" of each CSV row the numbers came from.
CREATE TABLE IF NOT EXISTS fii_monthly (
    asset_id INTEGER NOT NULL REFERENCES assets (id),
    reference_date TEXT NOT NULL,
    net_worth_cents INTEGER,
    shares_outstanding REAL,
    dividend_yield_month REAL,           -- fraction of net worth/share, as reported (0.0043 = 0.43%)
    dividend_per_share_cents INTEGER,    -- DERIVED: dividend_yield_month * net worth per share
    total_assets_cents INTEGER,
    liabilities_cents INTEGER,
    source TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_rows TEXT NOT NULL,
    PRIMARY KEY (asset_id, reference_date)
);

-- Market universe (CVM open data): every FII and listed company, used ONLY to search for candidates.
-- Kept apart from `assets` (your positions and candidates). Identifiers are CNPJ digits.
CREATE TABLE IF NOT EXISTS universe_fii (
    cnpj TEXT PRIMARY KEY,
    ticker TEXT,                         -- DERIVED from the ISIN: BR + 4 letters + CTF... -> 4 letters + '11'
    ticker_status TEXT NOT NULL,         -- derived | none | ambiguous (same ISIN, same month) | superseded
    isin TEXT,
    name TEXT NOT NULL,
    segment TEXT,                        -- Segmento_Atuacao, as reported
    target_public TEXT,                  -- Publico_Alvo
    exclusive INTEGER NOT NULL,          -- 1 = exclusive fund
    listed INTEGER NOT NULL,             -- 1 = traded on the exchange (Mercado_Negociacao_Bolsa)
    reference_date TEXT NOT NULL,        -- report the identity data came from
    source TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_rows TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS universe_fii_monthly (
    cnpj TEXT NOT NULL,
    reference_date TEXT NOT NULL,
    net_worth_cents INTEGER,
    shares_outstanding REAL,
    dividend_yield_month REAL,           -- fraction, as reported
    holders INTEGER,                     -- Total_Numero_Cotistas
    total_assets_cents INTEGER,
    liabilities_cents INTEGER,
    invested_cents INTEGER,              -- Total_Investido
    real_estate_cents INTEGER,           -- properties + real-estate companies (brick)
    receivables_cents INTEGER,           -- CRI/CRA, LCI/LCA, LIG, debentures... (paper)
    fii_shares_cents INTEGER,            -- shares of other FIIs (fund of funds)
    source TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_rows TEXT NOT NULL,
    PRIMARY KEY (cnpj, reference_date)
);

CREATE TABLE IF NOT EXISTS universe_company (
    cnpj TEXT PRIMARY KEY,
    cvm_code TEXT,                       -- digits without leading zeros
    name TEXT NOT NULL,
    sector TEXT,                         -- Setor_Atividade
    registration_status TEXT,            -- Situacao_Registro_CVM (Ativo, Suspenso, Cancelado)
    issuer_status TEXT,                  -- Situacao_Emissor (Fase Operacional, Recuperação Judicial...)
    reference_date TEXT NOT NULL,
    source TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_rows TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS universe_ticker (
    ticker TEXT PRIMARY KEY,             -- Codigo_Negociacao (exchange-traded shares and units only)
    cnpj TEXT NOT NULL,
    security TEXT NOT NULL,              -- Ações Ordinárias / Ações Preferenciais / Units
    listing_segment TEXT,                -- Novo Mercado, Nível 1...
    reference_date TEXT NOT NULL,
    source TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_rows TEXT NOT NULL
);

-- Statements (DFP/ITR, same lines and rules as company_statements) and share counts (composicao_capital) of every
-- company with an exchange ticker in the universe, keyed by CNPJ digits.
CREATE TABLE IF NOT EXISTS universe_company_statements (
    cnpj TEXT NOT NULL,
    reference_date TEXT NOT NULL,
    period_type TEXT NOT NULL CHECK (period_type IN ('DFP', 'ITR')),
    period_start TEXT,
    revenue_cents INTEGER,
    net_income_cents INTEGER,
    ebit_cents INTEGER,
    equity_cents INTEGER,
    gross_debt_cents INTEGER,
    cash_cents INTEGER,
    source TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_rows TEXT NOT NULL,
    PRIMARY KEY (cnpj, reference_date, period_type)
);

CREATE TABLE IF NOT EXISTS universe_company_shares (
    cnpj TEXT NOT NULL,
    reference_date TEXT NOT NULL,
    period_type TEXT NOT NULL CHECK (period_type IN ('DFP', 'ITR')),
    ordinary INTEGER NOT NULL,           -- shares of the paid-in capital (QT_ACAO_*_CAP_INTEGR)
    preferred INTEGER NOT NULL,
    total INTEGER NOT NULL,
    ordinary_treasury INTEGER NOT NULL,  -- held in treasury (QT_ACAO_*_TESOURO)
    preferred_treasury INTEGER NOT NULL,
    treasury INTEGER NOT NULL,
    source TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_rows TEXT NOT NULL,
    PRIMARY KEY (cnpj, reference_date, period_type)
);

-- Market ranking of the universe (candidate search, step 3). NEVER mixed with analysis_* (asset scores):
-- universe assets are not in `assets`. Every run is kept and carries the config hash (analyst + candidates).
CREATE TABLE IF NOT EXISTS universe_prices (
    ticker TEXT NOT NULL,
    date TEXT NOT NULL,
    close_cents INTEGER NOT NULL,
    source TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (ticker, date)
);

CREATE TABLE IF NOT EXISTS universe_rank_runs (
    id INTEGER PRIMARY KEY,
    run_at TEXT NOT NULL,
    asset_class TEXT NOT NULL,
    config_hash TEXT NOT NULL,           -- sha256 of analyst config hash + candidates.toml
    universe_reference TEXT,             -- newest CVM report used
    ranked INTEGER NOT NULL,             -- assets that passed the filters
    excluded TEXT NOT NULL,              -- JSON {reason: count}
    price_failures TEXT NOT NULL         -- JSON [pt-BR message, ...]
);

CREATE TABLE IF NOT EXISTS universe_rank_scores (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES universe_rank_runs (id),
    ticker TEXT NOT NULL,
    cnpj TEXT NOT NULL,
    name TEXT NOT NULL,
    kind TEXT,                           -- FII type (brick / paper / fof / hybrid / unknown); stock: CVM sector
    criteria_set TEXT,                   -- NULL: no criteria set for the type
    net_worth_cents INTEGER,             -- FII net worth; stock: equity (size, tie-break)
    pre_score REAL,                      -- criteria that need no price
    shortlisted INTEGER NOT NULL,        -- 1: price fetched and fully scored
    total_score REAL,                    -- NULL when not rated or not shortlisted
    coverage REAL NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('rated', 'not_rated', 'no_criteria_set', 'pre_only', 'no_price')),
    price_cents INTEGER,
    price_date TEXT,
    price_source TEXT,
    market_cap_cents INTEGER             -- stocks: last closes x shares outstanding (P/E, P/B)
);

CREATE TABLE IF NOT EXISTS universe_rank_criteria (
    id INTEGER PRIMARY KEY,
    score_id INTEGER NOT NULL REFERENCES universe_rank_scores (id),
    name TEXT NOT NULL,
    input_name TEXT NOT NULL,
    input_value REAL,
    score REAL,
    weight REAL NOT NULL,
    source_note TEXT NOT NULL,
    stale INTEGER NOT NULL DEFAULT 0
);

-- DFP (annual) / ITR (quarterly). Income lines are accumulated from period_start
-- (fiscal-year start) to reference_date; balance lines are at reference_date.
-- NULL means the line is absent in that company's statements (e.g. debt at banks).
CREATE TABLE IF NOT EXISTS company_statements (
    asset_id INTEGER NOT NULL REFERENCES assets (id),
    reference_date TEXT NOT NULL,
    period_type TEXT NOT NULL CHECK (period_type IN ('DFP', 'ITR')),
    period_start TEXT,
    revenue_cents INTEGER,
    net_income_cents INTEGER,
    ebit_cents INTEGER,                  -- EBITDA is not published by CVM; EBIT (3.05) is
    equity_cents INTEGER,
    gross_debt_cents INTEGER,            -- loans and financing, current + non-current
    cash_cents INTEGER,                  -- cash and equivalents + financial investments
    source TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_rows TEXT NOT NULL,
    PRIMARY KEY (asset_id, reference_date, period_type)
);

-- Cash distributions per share (dividends, JCP, FII income) from the price provider. Used ONLY for
-- total returns in the backtest, never for scoring. amount_cents is REAL: provider amounts per share
-- have sub-cent precision.
CREATE TABLE IF NOT EXISTS distributions (
    asset_id INTEGER NOT NULL REFERENCES assets (id),
    ex_date TEXT NOT NULL,               -- ISO 8601
    amount_cents REAL NOT NULL,
    source TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (asset_id, ex_date, source)
);

-- Backtest runs: every run is kept. JSON columns hold everything the report needs.
CREATE TABLE IF NOT EXISTS backtest_runs (
    id INTEGER PRIMARY KEY,
    run_at TEXT NOT NULL,
    start_month TEXT NOT NULL,           -- YYYY-MM
    end_month TEXT NOT NULL,
    config_hash TEXT NOT NULL,           -- sha256 over the hashes of every config file used
    params TEXT NOT NULL,                -- JSON: lags, split, sample minimums, files used (+ hashes)
    metrics TEXT NOT NULL,               -- JSON: criteria, rank metrics, simulation, sample checks
    report_path TEXT
);

-- PDF inbox. A duplicate gets its own row (status 'duplicate') pointing at the file kept in
-- processed/duplicates/; only non-duplicate rows are unique per hash.
__DOCUMENTS__;
__DOCUMENTS_INDEX__;

-- Indicators extracted from documents. value NULL = looked for and not found.
CREATE TABLE IF NOT EXISTS indicators (
    id INTEGER PRIMARY KEY,
    asset_id INTEGER NOT NULL REFERENCES assets (id),
    document_id INTEGER NOT NULL REFERENCES documents (id),
    reference_month TEXT,                -- YYYY-MM
    name TEXT NOT NULL,
    value REAL,
    unit TEXT,
    source_page INTEGER,                 -- 1-based PDF page
    source_snippet TEXT,                 -- short text around the number
    extracted_at TEXT NOT NULL,
    validation_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (validation_status IN ('pending', 'valid', 'needs_review', 'approved', 'rejected')),
    original_value REAL,                 -- extracted value kept when corrected by hand
    manually_set INTEGER NOT NULL DEFAULT 0,
    UNIQUE (document_id, name)
);

CREATE TABLE IF NOT EXISTS validation_issues (
    id INTEGER PRIMARY KEY,
    indicator_id INTEGER REFERENCES indicators (id),
    document_id INTEGER NOT NULL REFERENCES documents (id),
    rule TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('warning', 'error')),
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- Analysis history: every run is kept, nothing is overwritten.
CREATE TABLE IF NOT EXISTS analysis_runs (
    id INTEGER PRIMARY KEY,
    run_at TEXT NOT NULL,
    config_hash TEXT NOT NULL            -- sha256 of the analyst config file used
);

CREATE TABLE IF NOT EXISTS analysis_scores (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES analysis_runs (id),
    asset_id INTEGER NOT NULL REFERENCES assets (id),
    analyst TEXT NOT NULL,
    criteria_set TEXT,                   -- brick / paper / fof; NULL when the sector has none
    total_score REAL,                    -- NULL when not rated
    coverage REAL NOT NULL,              -- share of total weight with valid data (0-1)
    status TEXT NOT NULL CHECK (status IN ('rated', 'not_rated', 'no_criteria_set')),
    reason TEXT                          -- why not rated, e.g. unsupported_sector (NULL otherwise)
);

CREATE TABLE IF NOT EXISTS analysis_criteria (
    id INTEGER PRIMARY KEY,
    score_id INTEGER NOT NULL REFERENCES analysis_scores (id),
    name TEXT NOT NULL,
    input_name TEXT NOT NULL,
    input_value REAL,                    -- NULL: no usable data
    score REAL,
    weight REAL NOT NULL,
    indicator_id INTEGER REFERENCES indicators (id),
    source_page INTEGER,
    source_note TEXT NOT NULL,           -- pt-BR description of the numbers and sources used
    stale INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS analysis_alerts (
    id INTEGER PRIMARY KEY,
    score_id INTEGER NOT NULL REFERENCES analysis_scores (id),
    code TEXT NOT NULL,
    message TEXT NOT NULL
);

-- Contribution recommendations: history is kept, nothing is overwritten.
CREATE TABLE IF NOT EXISTS recommendations (
    id INTEGER PRIMARY KEY,
    run_at TEXT NOT NULL,
    contribution_cents INTEGER NOT NULL,
    config_hash TEXT NOT NULL,           -- sha256 of config/allocation.toml
    analysis_run_id INTEGER,             -- highest analysis run among the scores used
    snapshot TEXT                        -- JSON: everything the report needs besides the lines
);

CREATE TABLE IF NOT EXISTS recommendation_lines (
    id INTEGER PRIMARY KEY,
    recommendation_id INTEGER NOT NULL REFERENCES recommendations (id),
    asset_id INTEGER REFERENCES assets (id),   -- NULL for reserve rows without an asset
    asset_class TEXT,
    kind TEXT NOT NULL CHECK (kind IN ('buy', 'class_value', 'reserve', 'leftover')),
    units INTEGER,                       -- whole units (stocks/FIIs); NULL otherwise
    amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
    score REAL,
    coverage REAL,
    reasons TEXT NOT NULL                -- JSON text: list of {"code": ..., params}
);
"""
SCHEMA = (SCHEMA.replace("__DOCUMENTS__", DOCUMENTS_TABLE.replace("__NAME__", "IF NOT EXISTS documents"))
          .replace("__DOCUMENTS_INDEX__", DOCUMENTS_INDEX))


class TargetError(ValueError):
    """Invalid target allocation (message is pt-BR)."""


class AssetConflictError(ValueError):
    """Asset already exists with a different class (message is pt-BR)."""


def get_db_path(config_file: Path | None = None) -> Path:
    """DB path from config/carteira.json ('db_path'), default data/carteira.db."""
    config_file = CONFIG_FILE if config_file is None else config_file
    value = DEFAULT_DB_PATH
    if config_file.exists():
        value = json.loads(config_file.read_text(encoding="utf-8")).get("db_path", value)
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


def connect(path: str | Path) -> sqlite3.Connection:
    """Open the DB, creating the file, folder and schema on first run."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """Add columns introduced after the first release, keeping existing data."""
    have = {r["name"] for r in conn.execute("PRAGMA table_info(assets)")}
    for column in ("cnpj", "cvm_code"):
        if column not in have:
            conn.execute(f"ALTER TABLE assets ADD COLUMN {column} TEXT")
    if "is_candidate" not in have:
        conn.execute("ALTER TABLE assets ADD COLUMN is_candidate INTEGER NOT NULL DEFAULT 0")
    have = {r["name"] for r in conn.execute("PRAGMA table_info(indicators)")}
    for column, ddl in (
            ("validation_status", "TEXT NOT NULL DEFAULT 'pending' CHECK (validation_status IN "
             "('pending', 'valid', 'needs_review', 'approved', 'rejected'))"),
            ("original_value", "REAL"),
            ("manually_set", "INTEGER NOT NULL DEFAULT 0")):
        if column not in have:
            conn.execute(f"ALTER TABLE indicators ADD COLUMN {column} {ddl}")
    have = {r["name"] for r in conn.execute("PRAGMA table_info(positions)")}
    for column, ddl in (
            ("credit_rating", "TEXT"), ("fgc_covered", "INTEGER"),
            ("liquidity", "TEXT CHECK (liquidity IS NULL OR liquidity IN ('daily', 'at_maturity'))")):
        if column not in have:
            conn.execute(f"ALTER TABLE positions ADD COLUMN {column} {ddl}")
    have = {r["name"] for r in conn.execute("PRAGMA table_info(analysis_scores)")}
    if "reason" not in have:
        conn.execute("ALTER TABLE analysis_scores ADD COLUMN reason TEXT")
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'universe_rank_scores'").fetchone()["sql"]
    if "no_price" not in sql:
        _rebuild_rank_scores(conn)
    have = {r["name"] for r in conn.execute("PRAGMA table_info(recommendations)")}
    if "snapshot" not in have:
        conn.execute("ALTER TABLE recommendations ADD COLUMN snapshot TEXT")
    conn.commit()
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'documents'").fetchone()["sql"]
    if "extraction_failed" not in sql:
        _rebuild_documents(conn)


def _rebuild_rank_scores(conn: sqlite3.Connection) -> None:
    """Copy universe_rank_scores into the current layout (status 'no_price', column market_cap_cents)."""
    start = SCHEMA.index("CREATE TABLE IF NOT EXISTS universe_rank_scores")
    ddl = SCHEMA[start:SCHEMA.index("\n);", start) + 3].replace("IF NOT EXISTS universe_rank_scores",
                                                                  "universe_rank_scores_new")
    old = [r["name"] for r in conn.execute("PRAGMA table_info(universe_rank_scores)")]
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        with conn:
            conn.execute(ddl)
            conn.execute(f"INSERT INTO universe_rank_scores_new ({', '.join(old)}) "
                         f"SELECT {', '.join(old)} FROM universe_rank_scores")
            conn.execute("DROP TABLE universe_rank_scores")
            conn.execute("ALTER TABLE universe_rank_scores_new RENAME TO universe_rank_scores")
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def _rebuild_documents(conn: sqlite3.Connection) -> None:
    """Copy documents into a table whose status CHECK allows the extraction statuses."""
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        with conn:
            conn.execute(DOCUMENTS_TABLE.replace("__NAME__", "documents_new"))
            conn.execute("INSERT INTO documents_new SELECT id, sha256, original_filename, asset_id, "
                         "manager, doc_type, reference_month, status, reason, stored_path, "
                         "first_seen_at FROM documents")
            conn.execute("DROP TABLE documents")
            conn.execute("ALTER TABLE documents_new RENAME TO documents")
            conn.execute(DOCUMENTS_INDEX)
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def normalize_cnpj(text: str) -> str:
    """Digits only; must have 14 digits (raises ValueError otherwise)."""
    digits = "".join(ch for ch in text if ch.isdigit())
    if len(digits) != 14:
        raise ValueError(text)
    return digits


def normalize_cvm_code(text: str) -> str:
    """Digits without leading zeros (CVM files zero-pad to 6)."""
    digits = text.strip()
    if not digits.isdigit() or int(digits) == 0:
        raise ValueError(text)
    return str(int(digits))


def set_asset_ids(conn: sqlite3.Connection, ticker: str, cnpj: str | None,
                  cvm_code: str | None) -> None:
    """Set identifiers of an existing asset; only the given ones change."""
    row = conn.execute("SELECT id FROM assets WHERE ticker = ?", (ticker,)).fetchone()
    if row is None:
        raise LookupError(ticker)
    with conn:
        if cnpj is not None:
            conn.execute("UPDATE assets SET cnpj = ? WHERE id = ?", (normalize_cnpj(cnpj), row["id"]))
        if cvm_code is not None:
            conn.execute("UPDATE assets SET cvm_code = ? WHERE id = ?",
                         (normalize_cvm_code(cvm_code), row["id"]))


DEFAULT_POLL_SECONDS = 30


def get_poll_seconds(config_file: Path | None = None) -> int:
    """Inbox polling interval ('inbox_poll_seconds' in config/carteira.json)."""
    config_file = CONFIG_FILE if config_file is None else config_file
    cfg = json.loads(config_file.read_text(encoding="utf-8")) if config_file.exists() else {}
    return max(1, int(cfg.get("inbox_poll_seconds", DEFAULT_POLL_SECONDS)))


DEFAULT_STALE_PRICE_DAYS = 7
DEFAULT_STALE_CVM_DAYS = 120


def get_stale_thresholds(config_file: Path | None = None) -> tuple[int, int]:
    """(price_days, cvm_days) from config/carteira.json, with defaults."""
    config_file = CONFIG_FILE if config_file is None else config_file
    cfg = json.loads(config_file.read_text(encoding="utf-8")) if config_file.exists() else {}
    return (int(cfg.get("stale_price_days", DEFAULT_STALE_PRICE_DAYS)),
            int(cfg.get("stale_cvm_days", DEFAULT_STALE_CVM_DAYS)))


DEFAULT_UPLOAD_MAX_MB = 25


def get_upload_max_bytes(config_file: Path | None = None) -> int:
    """Size limit of a PDF uploaded through the web UI ('upload_max_mb' in config/carteira.json)."""
    config_file = CONFIG_FILE if config_file is None else config_file
    cfg = json.loads(config_file.read_text(encoding="utf-8")) if config_file.exists() else {}
    return max(1, int(cfg.get("upload_max_mb", DEFAULT_UPLOAD_MAX_MB))) * 1024 * 1024


# --- assets / positions -----------------------------------------------------
def upsert_asset(
    conn: sqlite3.Connection,
    ticker: str | None,
    name: str,
    asset_class: str,
    sector: str | None,
) -> int:
    """Insert or update an asset (key: ticker, or name when no ticker)."""
    if ticker:
        row = conn.execute("SELECT id, asset_class FROM assets WHERE ticker = ?", (ticker,)).fetchone()
    else:
        row = conn.execute(
            "SELECT id, asset_class FROM assets WHERE ticker IS NULL AND name = ?", (name,)
        ).fetchone()
    if row is None:
        cur = conn.execute(
            "INSERT INTO assets (ticker, name, asset_class, sector) VALUES (?, ?, ?, ?)",
            (ticker, name, asset_class, sector),
        )
        return cur.lastrowid
    if row["asset_class"] != asset_class:
        raise AssetConflictError(messages.ERR_CLASS_CONFLICT.format(key=ticker or name))
    conn.execute("UPDATE assets SET name = ?, sector = ? WHERE id = ?", (name, sector, row["id"]))
    return row["id"]


def upsert_position(
    conn: sqlite3.Connection,
    asset_id: int,
    quantity: float,
    avg_price: int,
    as_of_date: str,
    issuer: str | None = None,
    index_type: str | None = None,
    rate: float | None = None,
    maturity_date: str | None = None,
    invested_amount: int | None = None,
) -> None:
    """One position per (asset, as_of_date); re-importing replaces it."""
    conn.execute(
        """
        INSERT INTO positions (asset_id, quantity, avg_price, as_of_date, issuer,
                               index_type, rate, maturity_date, invested_amount)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (asset_id, as_of_date) DO UPDATE SET
            quantity = excluded.quantity, avg_price = excluded.avg_price,
            issuer = excluded.issuer, index_type = excluded.index_type,
            rate = excluded.rate, maturity_date = excluded.maturity_date,
            invested_amount = excluded.invested_amount
        """,
        (asset_id, quantity, avg_price, as_of_date, issuer, index_type, rate,
         maturity_date, invested_amount),
    )


LIQUIDITY_VALUES = ("daily", "at_maturity")


def set_fixed_income_fields(conn: sqlite3.Connection, asset_id: int, credit_rating: str | None = None,
                            fgc_covered: bool | None = None, liquidity: str | None = None) -> bool:
    """Set the manual fields on the latest position of a fixed income asset (only those given)."""
    row = conn.execute("SELECT id FROM positions WHERE asset_id = ? ORDER BY as_of_date DESC LIMIT 1",
                       (asset_id,)).fetchone()
    if row is None:
        return False
    for column, value in (("credit_rating", credit_rating),
                          ("fgc_covered", None if fgc_covered is None else int(fgc_covered)),
                          ("liquidity", liquidity)):
        if value is not None:
            conn.execute(f"UPDATE positions SET {column} = ? WHERE id = ?", (value, row["id"]))
    conn.commit()
    return True


def set_candidate(conn: sqlite3.Connection, asset_id: int, flag: bool) -> None:
    """Flag (or unflag) an asset as a candidate for new contributions."""
    with conn:
        conn.execute("UPDATE assets SET is_candidate = ? WHERE id = ?", (int(flag), asset_id))


def position_value_cents(row: sqlite3.Row) -> int:
    """Cost-basis value: invested_amount for fixed income, else quantity * avg_price."""
    if row["invested_amount"] is not None:
        return row["invested_amount"]
    value = Decimal(repr(row["quantity"])) * row["avg_price"]
    return int(value.to_integral_value())


def latest_positions(conn: sqlite3.Connection, until: str | None = None) -> list[sqlite3.Row]:
    """Latest position (by as_of_date) of each asset, joined with asset data.

    `until` (ISO date, point-in-time mode) ignores positions dated after it.
    """
    if until is None:
        return conn.execute(
            """
            SELECT a.ticker, a.name, a.asset_class, a.sector, p.*
            FROM positions p
            JOIN assets a ON a.id = p.asset_id
            WHERE p.as_of_date = (SELECT MAX(as_of_date) FROM positions WHERE asset_id = p.asset_id)
            ORDER BY a.asset_class, COALESCE(a.ticker, a.name)
            """
        ).fetchall()
    return conn.execute(
        """
        SELECT a.ticker, a.name, a.asset_class, a.sector, p.*
        FROM positions p
        JOIN assets a ON a.id = p.asset_id
        WHERE p.as_of_date = (SELECT MAX(as_of_date) FROM positions
                              WHERE asset_id = p.asset_id AND as_of_date <= ?)
        ORDER BY a.asset_class, COALESCE(a.ticker, a.name)
        """, (until,)
    ).fetchall()


# --- target allocation ------------------------------------------------------
def parse_pct(text: str) -> int:
    """Parse '25', '25.5' or '25,5' into hundredths of a percent (0..10000)."""
    try:
        value = Decimal(str(text).strip().replace(",", "."))
    except InvalidOperation:
        raise TargetError(messages.ERR_INVALID_PCT.format(value=text)) from None
    if not value.is_finite():
        raise TargetError(messages.ERR_INVALID_PCT.format(value=text))
    if not Decimal(0) <= value <= Decimal(100):
        raise TargetError(messages.ERR_PCT_RANGE)
    hundredths = value * 100
    if hundredths != hundredths.to_integral_value():
        raise TargetError(messages.ERR_PCT_PRECISION)
    return int(hundredths)


def get_targets(conn: sqlite3.Connection) -> dict[str, int]:
    """Targets in hundredths of a percent, by asset class."""
    rows = conn.execute("SELECT asset_class, target_pct FROM target_allocation").fetchall()
    return {r["asset_class"]: r["target_pct"] for r in rows}


def set_target(conn: sqlite3.Connection, asset_class: str, pct_hundredths: int) -> None:
    """Set one class target; the sum of all targets may not exceed 100%."""
    targets = get_targets(conn)
    targets[asset_class] = pct_hundredths
    total = sum(targets.values())
    if total > 10000:
        raise TargetError(messages.ERR_TARGETS_SUM_EXCEEDS.format(total=messages.format_decimal(Decimal(total) / 100)))
    with conn:
        conn.execute(
            "INSERT INTO target_allocation (asset_class, target_pct) VALUES (?, ?) "
            "ON CONFLICT (asset_class) DO UPDATE SET target_pct = excluded.target_pct",
            (asset_class, pct_hundredths),
        )


def set_targets(conn: sqlite3.Connection, targets: dict[str, int]) -> None:
    """Replace all targets at once; they must sum to exactly 100%."""
    total = sum(targets.values())
    if total != 10000:
        raise TargetError(messages.ERR_TARGETS_SUM_NOT_100.format(total=messages.format_decimal(Decimal(total) / 100)))
    with conn:
        conn.execute("DELETE FROM target_allocation")
        conn.executemany(
            "INSERT INTO target_allocation (asset_class, target_pct) VALUES (?, ?)",
            list(targets.items()),
        )
