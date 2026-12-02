"""Validation rules, status transitions, manual review and the usable-indicators view."""

import sqlite3

import pytest

from carteira import cli, db, indicators_view, validation

CONFIG = {
    "range": {"vacancy_financial": {"min": 0, "max": 100},
              "dividend_per_share": {"min": 0, "exclusive_min": True},
              "leverage": {"min": 0}},
    "required": {"fii": ["nav_per_share"]},
    "jump": {"default": 30, "dividend_per_share": 40},
    "cross_check": {"dividend_per_share": {"tolerance_pct": 15}, "nav_per_share": {"tolerance_pct": 5}},
    "blocking": {"non_blocking": []},
}


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "v.db")
    db.upsert_asset(c, "GGRC11", "GGR", "fii", None)
    c.commit()
    yield c
    c.close()


def add(conn, name, value, month="2025-05", doc_month="2025-05", page=3, snippet="trecho",
        sha=None, status="pending"):
    """Insert an indicator (and its document, reusing one per sha)."""
    sha = sha or f"doc{month}"
    doc = conn.execute("SELECT id FROM documents WHERE sha256 = ?", (sha,)).fetchone()
    if doc is None:
        conn.execute("INSERT INTO documents (sha256, original_filename, asset_id, reference_month, "
                     "status, stored_path, first_seen_at) VALUES (?, 'a.pdf', 1, ?, 'extracted', 'p', 't')",
                     (sha, doc_month))
        doc = conn.execute("SELECT id FROM documents WHERE sha256 = ?", (sha,)).fetchone()
    cur = conn.execute(
        "INSERT INTO indicators (asset_id, document_id, reference_month, name, value, unit, "
        "source_page, source_snippet, extracted_at, validation_status) "
        "VALUES (1, ?, ?, ?, ?, 'BRL', ?, ?, 'now', ?)",
        (doc["id"], month, name, value, page, snippet, status))
    conn.commit()
    return cur.lastrowid


def run(conn, config=CONFIG):
    validation.validate_pending(conn, config)


def status(conn, ind_id):
    return conn.execute("SELECT validation_status FROM indicators WHERE id = ?", (ind_id,)).fetchone()[0]


def rules(conn, ind_id):
    return {r["rule"] for r in conn.execute(
        "SELECT rule FROM validation_issues WHERE indicator_id = ?", (ind_id,))}


# --- rules ---------------------------------------------------------------------
def test_range_rule(conn):
    bad = add(conn, "vacancy_financial", 120, sha="a")
    zero = add(conn, "dividend_per_share", 0, sha="a")      # must be > 0
    neg = add(conn, "leverage", -1, sha="a")
    ok = add(conn, "vacancy_financial", 100, month="2025-04", sha="b", doc_month="2025-04")
    run(conn)
    assert rules(conn, bad) == rules(conn, zero) == rules(conn, neg) == {"range"}
    assert status(conn, ok) == "valid"
    assert conn.execute("SELECT severity FROM validation_issues WHERE indicator_id = ?",
                        (bad,)).fetchone()[0] == "error"


def test_required_rule_null_value(conn):
    missing = add(conn, "nav_per_share", None)
    optional = add(conn, "leverage", None)
    run(conn)
    assert rules(conn, missing) == {"required"} and status(conn, missing) == "needs_review"
    assert status(conn, optional) == "valid"  # not required for fii, nothing to flag


def test_jump_rule_is_warning_and_blocks_unless_non_blocking(conn):
    add(conn, "nav_per_share", 10.0, month="2025-04", doc_month="2025-04", status="valid")
    cur = add(conn, "nav_per_share", 14.0)  # +40% > 30
    run(conn)
    assert rules(conn, cur) == {"jump"} and status(conn, cur) == "needs_review"
    assert conn.execute("SELECT severity FROM validation_issues").fetchone()[0] == "warning"

    # same data, jump marked non-blocking: issue recorded, indicator valid
    conn.execute("UPDATE indicators SET validation_status = 'pending' WHERE id = ?", (cur,))
    conn.commit()
    run(conn, {**CONFIG, "blocking": {"non_blocking": ["jump"]}})
    assert rules(conn, cur) == {"jump"} and status(conn, cur) == "valid"


def test_jump_within_limit_and_per_indicator_override(conn):
    add(conn, "dividend_per_share", 0.10, month="2025-04", doc_month="2025-04", status="valid")
    cur = add(conn, "dividend_per_share", 0.13)  # +30%, limit for dividend is 40
    run(conn)
    assert status(conn, cur) == "valid" and not rules(conn, cur)


def test_cross_check_with_cvm(conn):
    conn.execute("INSERT INTO fii_monthly (asset_id, reference_date, net_worth_cents, "
                 "shares_outstanding, dividend_per_share_cents, source, fetched_at, source_file, "
                 "source_rows) VALUES (1, '2025-05-31', 1000000, 1000, 10, 's', 'f', 'z', 'r')")
    far = add(conn, "dividend_per_share", 0.20)      # CVM: R$ 0,10
    near = add(conn, "nav_per_share", 10.2)          # CVM: 1000000/100/1000 = 10.00 (2%)
    run(conn)
    assert rules(conn, far) == {"cross_check"} and status(conn, far) == "needs_review"
    assert status(conn, near) == "valid"


def test_cross_check_skipped_without_cvm_data(conn):
    ind = add(conn, "dividend_per_share", 0.20)
    run(conn)
    assert status(conn, ind) == "valid"


def test_consistency_missing_source_and_month_mismatch(conn):
    no_src = add(conn, "nav_per_share", 10.0, page=None, snippet=None, sha="a")
    wrong = add(conn, "dividend_per_share", 0.1, month="2025-05", doc_month="2025-06", sha="b")
    run(conn)
    assert rules(conn, no_src) == {"missing_source"}
    assert rules(conn, wrong) == {"month_mismatch"}
    assert status(conn, no_src) == status(conn, wrong) == "needs_review"


def test_consistency_conflicting_values_for_same_month(conn):
    a = add(conn, "nav_per_share", 10.0, sha="doc1")
    b = add(conn, "nav_per_share", 11.0, sha="doc2")
    run(conn)
    assert rules(conn, a) == rules(conn, b) == {"duplicate_conflict"}


def test_clean_indicator_is_valid_and_status_not_revalidated(conn):
    ind = add(conn, "nav_per_share", 11.23)
    run(conn)
    assert status(conn, ind) == "valid"
    conn.execute("UPDATE indicators SET value = 500 WHERE id = ?", (ind,))  # no longer pending
    run(conn)
    assert status(conn, ind) == "valid"


# --- review actions ---------------------------------------------------------------
def test_approve_reject_and_set_with_audit(conn):
    a = add(conn, "vacancy_financial", 120, sha="a")
    b = add(conn, "leverage", -3, sha="a")
    c = add(conn, "dividend_per_share", 0, sha="a")
    run(conn)
    assert all(status(conn, i) == "needs_review" for i in (a, b, c))
    validation.approve(conn, a)
    validation.reject(conn, b)
    validation.set_value(conn, c, "0,12")
    assert (status(conn, a), status(conn, b), status(conn, c)) == ("approved", "rejected", "approved")
    row = conn.execute("SELECT value, original_value FROM indicators WHERE id = ?", (c,)).fetchone()
    assert (row["value"], row["original_value"]) == (pytest.approx(0.12), 0)
    validation.set_value(conn, c, "0.15")  # second correction keeps the first extracted value
    row = conn.execute("SELECT value, original_value FROM indicators WHERE id = ?", (c,)).fetchone()
    assert (row["value"], row["original_value"]) == (pytest.approx(0.15), 0)


def test_review_errors(conn):
    null = add(conn, "nav_per_share", None)
    with pytest.raises(validation.ReviewError):
        validation.approve(conn, null)       # nothing to approve
    with pytest.raises(validation.ReviewError):
        validation.approve(conn, 999)
    with pytest.raises(validation.ReviewError):
        validation.set_value(conn, null, "abc")


# --- view: only valid/approved ----------------------------------------------------
def test_view_excludes_everything_but_valid_and_approved(conn):
    ids = {s: add(conn, f"ind_{s}", 1.0, sha="a", status=s)
           for s in ("pending", "valid", "needs_review", "approved", "rejected")}
    add(conn, "ind_null", None, sha="a", status="valid")
    names = {r["name"] for r in indicators_view.usable_indicators(conn, "GGRC11")}
    assert names == {"ind_valid", "ind_approved"}
    assert indicators_view.usable_indicators(conn, "GGRC11", "2030-01") == []
    assert indicators_view.usable_indicators(conn, "NADA11") == []
    # a rejected indicator never comes back, even after re-validation
    validation.reject(conn, ids["valid"])
    assert {r["name"] for r in indicators_view.usable_indicators(conn, "GGRC11")} == {"ind_approved"}


# --- CLI / schema ---------------------------------------------------------------
def test_cli_validate_review_flow(conn, tmp_path, capsys):
    bad = add(conn, "vacancy_financial", 120)
    dbp = str(tmp_path / "v.db")
    assert cli.main(["--db", dbp, "validate"]) == 0
    assert "1 em revisão" in capsys.readouterr().out
    assert cli.main(["--db", dbp, "review"]) == 0
    out = capsys.readouterr().out
    assert f"[{bad}] GGRC11" in out and "fora da faixa" in out and "página 3" in out
    assert cli.main(["--db", dbp, "review", "set", str(bad), "12,5"]) == 0
    assert "valor extraído original" in capsys.readouterr().out
    assert cli.main(["--db", dbp, "indicators", "GGRC11"]) == 0
    assert "aprovado" in capsys.readouterr().out
    assert cli.main(["--db", dbp, "review"]) == 0
    assert "Nenhum indicador em revisão" in capsys.readouterr().out
    assert cli.main(["--db", dbp, "review", "approve", "999"]) == 1
    assert cli.main(["--db", dbp, "review", "bogus"]) == 1


def test_migration_adds_validation_columns_keeping_data(tmp_path):
    path = tmp_path / "old.db"
    c = db.connect(path)
    db.upsert_asset(c, "GGRC11", "GGR", "fii", None)
    c.execute("INSERT INTO documents (sha256, original_filename, asset_id, status, stored_path, "
              "first_seen_at) VALUES ('h', 'a.pdf', 1, 'extracted', 'p', 't')")
    c.execute("INSERT INTO indicators (asset_id, document_id, name, value, extracted_at) "
              "VALUES (1, 1, 'nav_per_share', 11.2, 'now')")
    c.commit()
    # simulate the old schema: drop the new columns and the issues table
    c.executescript("ALTER TABLE indicators DROP COLUMN validation_status;"
                    "ALTER TABLE indicators DROP COLUMN original_value;"
                    "ALTER TABLE indicators DROP COLUMN manually_set;"
                    "DROP TABLE validation_issues;")
    c.close()
    c = db.connect(path)
    row = c.execute("SELECT value, validation_status FROM indicators").fetchone()
    assert (row["value"], row["validation_status"]) == (11.2, "pending")
    c.execute("SELECT * FROM validation_issues")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("UPDATE indicators SET validation_status = 'bogus'")
    c.close()
