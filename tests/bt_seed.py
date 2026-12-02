"""Synthetic DB shared by the backtest tests: stocks, FIIs, fixed income, prices, rates, targets.

Everything is deterministic and dated so that point-in-time edges can be checked by hand.
"""

from __future__ import annotations

from datetime import date, timedelta

from carteira import db

TODAY = date(2026, 12, 2)
QUARTER_ENDS = ((3, 31), (6, 30), (9, 30), (12, 31))
FII_MONTHS = [f"{y}-{m:02d}" for y in (2025, 2026) for m in range(1, 13)
              if (y, m) <= (2026, 10)]


def _statements(conn, asset_id, base_rev):
    for year in (2023, 2024, 2025, 2026):
        ytd = [0, 0, 0]
        for q in (1, 2, 3, 4):
            if year == 2026 and q == 4:
                break
            rev = base_rev + (year - 2023) * 5_000
            ni = 10_000 if (year, q) != (2025, 2) else -5_000
            ytd = [ytd[0] + rev, ytd[1] + ni, ytd[2] + 15_000]
            month, day = QUARTER_ENDS[q - 1]
            conn.execute(
                "INSERT INTO company_statements (asset_id, reference_date, period_type, period_start, "
                "revenue_cents, net_income_cents, ebit_cents, equity_cents, gross_debt_cents, cash_cents, "
                "source, fetched_at, source_file, source_rows) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 400000, 200000, 100000, 'cvm', 'x', 'f.zip', '1')",
                (asset_id, date(year, month, day).isoformat(), "DFP" if q == 4 else "ITR",
                 f"{year}-01-01", *ytd))


def _indicator(conn, asset_id, ticker, name, value, month, status="valid"):
    sha = f"{ticker}{month}"
    doc = conn.execute("SELECT id FROM documents WHERE sha256 = ?", (sha,)).fetchone()
    if doc is None:
        doc_id = conn.execute(
            "INSERT INTO documents (sha256, original_filename, asset_id, reference_month, status, "
            "stored_path, first_seen_at) VALUES (?, ?, ?, ?, 'extracted', 'p', 't')",
            (sha, f"{ticker}-{month}.pdf", asset_id, month)).lastrowid
    else:
        doc_id = doc["id"]
    conn.execute(
        "INSERT INTO indicators (asset_id, document_id, reference_month, name, value, unit, source_page, "
        "source_snippet, extracted_at, validation_status) VALUES (?, ?, ?, ?, ?, 'x', 3, 's', 't', ?)",
        (asset_id, doc_id, month, name, value, status))


def _prices(conn, asset_id, start_cents, step_cents):
    """One close per day from 2024-01-01 to 2026-12-01, a slow linear drift."""
    d, i = date(2024, 1, 1), 0
    rows = []
    while d <= date(2026, 12, 1):
        rows.append((asset_id, d.isoformat(), start_cents + step_cents * (i // 30)))
        d += timedelta(days=1)
        i += 1
    conn.executemany("INSERT INTO prices VALUES (?, ?, ?, 'test', 't')", rows)


def _bonds(conn):
    rows = []
    d = date(2024, 1, 1)
    while d <= date(2026, 12, 1):
        rows.append(("Tesouro Prefixado 2029", "2029-01-01", d.isoformat(), 11.0 + (d.month % 3) * 0.5))
        rows.append(("Tesouro IPCA+ 2029", "2029-05-15", d.isoformat(), 6.0))
        d += timedelta(days=1)
    conn.executemany("INSERT INTO treasury_bonds (bond_name, maturity_date, date, buy_rate, source, "
                     "fetched_at) VALUES (?, ?, ?, ?, 'tesouro', 'x')", rows)


def build(path) -> "db.sqlite3.Connection":
    conn = db.connect(path)
    with conn:
        acao = db.upsert_asset(conn, "ACAO3", "Acao SA", "stock", "Energia")
        outra = db.upsert_asset(conn, "OUTR3", "Outra SA", "stock", "Varejo")
        banco = db.upsert_asset(conn, "BANC4", "Banco SA", "stock", "Bancos")
        fiix = db.upsert_asset(conn, "FIIX11", "Fundo X", "fii", "Logistica")
        fiip = db.upsert_asset(conn, "FIIP11", "Fundo P", "fii", "Papel")
        cdb = db.upsert_asset(conn, None, "CDB Pre", "fixed_income", None)
        db.set_candidate(conn, outra, True)
        db.set_candidate(conn, fiip, True)

        _statements(conn, acao, 100_000)
        _statements(conn, outra, 80_000)
        _statements(conn, banco, 50_000)

        for i, m in enumerate(FII_MONTHS):
            _indicator(conn, fiix, "FIIX11", "dividend_per_share", 0.80, m)
            _indicator(conn, fiip, "FIIP11", "dividend_per_share", 1.00 - 0.01 * i, m)
            if m >= "2025-06":
                _indicator(conn, fiix, "FIIX11", "nav_per_share", 100.0, m)
                _indicator(conn, fiix, "FIIX11", "vacancy_financial", 3.0 + 0.2 * (i % 4), m)
                _indicator(conn, fiix, "FIIX11", "delinquency", 0.5, m)
                _indicator(conn, fiip, "FIIP11", "nav_per_share", 95.0, m)
                _indicator(conn, fiip, "FIIP11", "delinquency", 4.0, m)
        _indicator(conn, fiix, "FIIX11", "leverage", 99.0, "2026-10", status="pending")   # never usable

        for m in FII_MONTHS:
            ref = f"{m}-01"
            conn.execute("INSERT INTO fii_monthly (asset_id, reference_date, net_worth_cents, "
                         "dividend_yield_month, dividend_per_share_cents, source, fetched_at, source_file, "
                         "source_rows) VALUES (?, ?, 1000, 0.008, 80, 'cvm', 'x', 'f.zip', '1')", (fiix, ref))

        _prices(conn, acao, 3000, 10)
        _prices(conn, outra, 2000, -5)
        _prices(conn, banco, 1500, 0)
        _prices(conn, fiix, 9500, 5)
        _prices(conn, fiip, 9000, -10)
        d = date(2024, 1, 1)
        while d <= date(2026, 12, 1):
            conn.execute("INSERT INTO rates VALUES ('cdi', ?, ?, 'test', 't')",
                         (d.isoformat(), 10.0 + (d.toordinal() % 7) * 0.25))
            d += timedelta(days=1)
        _bonds(conn)

        db.upsert_position(conn, acao, 100, 2500, "2025-06-30")
        db.upsert_position(conn, acao, 120, 2600, "2026-11-30")
        db.upsert_position(conn, fiix, 40, 9000, "2026-11-30")
        db.upsert_position(conn, banco, 10, 1500, "2026-11-30")
        db.upsert_position(conn, cdb, 1, 1_000_000, "2026-11-30", "Banco X", "PRE", 13.0, "2029-03-01",
                           1_000_000)
    db.set_fixed_income_fields(conn, cdb, "AA", True, "daily")
    db.set_targets(conn, {"stock": 4000, "fii": 4000, "fixed_income": 2000, "fund": 0})
    return conn
