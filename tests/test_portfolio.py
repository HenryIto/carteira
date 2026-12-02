from pathlib import Path

import pytest

from carteira import cli, db, importer, messages

EXAMPLE = Path(__file__).resolve().parents[1] / "data" / "example_portfolio.csv"
HEADER = ("ticker,name,asset_class,sector,quantity,avg_price,as_of_date,"
          "issuer,index_type,rate,maturity_date,invested_amount\n")


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "test.db")
    yield connection
    connection.close()


def counts(conn):
    return (conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0],
            conn.execute("SELECT COUNT(*) FROM positions").fetchone()[0])


def write_csv(tmp_path, body):
    path = tmp_path / "in.csv"
    path.write_text(HEADER + body, encoding="utf-8")
    return path


# --- schema -----------------------------------------------------------------
def test_schema_created_on_first_run(tmp_path):
    path = tmp_path / "sub" / "new.db"
    connection = db.connect(path)
    tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    connection.close()
    assert path.exists()
    assert {"assets", "positions", "target_allocation"} <= tables


def test_db_path_from_config(tmp_path):
    config = tmp_path / "c.json"
    config.write_text('{"db_path": "custom/x.db"}')
    assert db.get_db_path(config) == db.PROJECT_ROOT / "custom" / "x.db"
    assert db.get_db_path(tmp_path / "missing.json") == db.PROJECT_ROOT / "data" / "carteira.db"


# --- import -----------------------------------------------------------------
def test_import_example_and_money_in_cents(conn):
    result = importer.import_csv(conn, EXAMPLE)
    assert result.errors == []
    assert result.imported == 7
    row = conn.execute("SELECT avg_price FROM positions p JOIN assets a ON a.id=p.asset_id "
                       "WHERE a.ticker='AAAA3'").fetchone()
    assert row["avg_price"] == 3250
    assert isinstance(row["avg_price"], int)
    fixed = conn.execute("SELECT * FROM positions WHERE invested_amount IS NOT NULL "
                         "AND index_type='CDI'").fetchone()
    assert fixed["invested_amount"] == 500000
    assert fixed["rate"] == 110.0 and fixed["maturity_date"] == "2029-06-15"


def test_import_is_idempotent(conn):
    importer.import_csv(conn, EXAMPLE)
    before = counts(conn)
    importer.import_csv(conn, EXAMPLE)
    assert counts(conn) == before == (7, 7)


def test_invalid_rows_reported_with_line_number(conn, tmp_path):
    path = write_csv(tmp_path, "\n".join([
        "OK3,Valida,stock,,10,10.00,2026-01-01,,,,,",             # line 2 ok
        "BAD1,Classe errada,bond,,10,10.00,2026-01-01,,,,,",       # line 3
        "BAD2,Qtde ruim,stock,,abc,10.00,2026-01-01,,,,,",         # line 4
        "BAD3,Data ruim,stock,,10,10.00,2026-13-45,,,,,",          # line 5
        ",Sem ticker,fii,,10,10.00,2026-01-01,,,,,",               # line 6
        ",CDB sem taxa,fixed_income,,,,2026-01-01,Banco,CDI,,2030-01-01,100.00",  # line 7
        "OK4,Valida 2,fii,,5,20.00,2026-01-01,,,,,",               # line 8 ok
    ]) + "\n")
    result = importer.import_csv(conn, path)
    assert result.imported == 2
    assert [line for line, _ in result.errors] == [3, 4, 5, 6, 7]
    assert counts(conn) == (2, 2)


def test_missing_required_column_raises(conn, tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("ticker,name\nAAA3,X\n", encoding="utf-8")
    with pytest.raises(importer.RowError):
        importer.import_csv(conn, path)


def test_class_conflict_is_row_error(conn, tmp_path):
    importer.import_csv(conn, write_csv(tmp_path, "AAA3,A,stock,,1,10.00,2026-01-01,,,,,\n"))
    result = importer.import_csv(conn, write_csv(tmp_path, "AAA3,A,fii,,1,10.00,2026-02-01,,,,,\n"))
    assert result.imported == 0 and result.errors[0][0] == 2


# --- targets ----------------------------------------------------------------
def test_target_must_not_exceed_100(conn):
    db.set_target(conn, "stock", db.parse_pct("60"))
    with pytest.raises(db.TargetError):
        db.set_target(conn, "fii", db.parse_pct("40.01"))
    db.set_target(conn, "fii", db.parse_pct("40"))
    assert sum(db.get_targets(conn).values()) == 10000


def test_set_targets_requires_sum_100(conn):
    with pytest.raises(db.TargetError):
        db.set_targets(conn, {"stock": 5000, "fii": 4000})
    db.set_targets(conn, {"stock": 5000, "fii": 5000})
    assert db.get_targets(conn) == {"stock": 5000, "fii": 5000}


@pytest.mark.parametrize("text", ["-1", "100.5", "abc", "nan", "10.123"])
def test_parse_pct_rejects_invalid(text):
    with pytest.raises(db.TargetError):
        db.parse_pct(text)


def test_parse_pct_accepts_comma():
    assert db.parse_pct("12,5") == 1250


# --- formatting -------------------------------------------------------------
def test_format_brl():
    assert messages.format_brl(123456) == "R$ 1.234,56"
    assert messages.format_brl(5) == "R$ 0,05"
    assert messages.format_brl(100000000) == "R$ 1.000.000,00"


# --- CLI / show -------------------------------------------------------------
def run(capsys, db_path, *args):
    code = cli.main(["--db", str(db_path), *args])
    return code, capsys.readouterr().out


def test_show_percentages(capsys, tmp_path):
    db_path = tmp_path / "t.db"
    csv_path = write_csv(tmp_path, "\n".join([
        "AAA3,A,stock,,10,30.00,2026-01-01,,,,,",                      # R$ 300,00
        "FII11,F,fii,,10,10.00,2026-01-01,,,,,",                       # R$ 100,00
        ",CDB,fixed_income,,,,2026-01-01,Banco,CDI,100,2030-01-01,600.00",  # R$ 600,00
    ]) + "\n")
    assert run(capsys, db_path, "import", str(csv_path))[0] == 0
    assert run(capsys, db_path, "set-target", "stock", "50")[0] == 0
    code, out = run(capsys, db_path, "show")
    assert code == 0
    assert "Ações: R$ 300,00 | atual 30,00% | meta 50,00%" in out
    assert "FIIs: R$ 100,00 | atual 10,00% | meta —%" in out
    assert "Renda Fixa: R$ 600,00 | atual 60,00% | meta —%" in out
    assert "Total: R$ 1.000,00" in out
    assert "somam 50,00%" in out  # targets warning


def test_cli_import_reports_errors(capsys, tmp_path):
    path = write_csv(tmp_path, "X3,X,nope,,1,1.00,2026-01-01,,,,,\n")
    code, out = run(capsys, tmp_path / "t.db", "import", str(path))
    assert code == 1
    assert "linha 2" in out


def test_cli_set_target_errors(capsys, tmp_path):
    db_path = tmp_path / "t.db"
    assert run(capsys, db_path, "set-target", "bond", "10")[0] == 1
    assert run(capsys, db_path, "set-target", "stock", "150")[0] == 1
    assert run(capsys, db_path, "set-target", "stock", "70")[0] == 0
    code, out = run(capsys, db_path, "set-target", "fii", "40")
    assert code == 1 and "acima de 100%" in out
