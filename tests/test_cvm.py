"""CVM collector tests: tiny zips built on the fly with the real column layout; no network."""

import urllib.error
import zipfile
from datetime import date

import pytest

from carteira import cli, collectors, db
from carteira.collectors import cvm
from carteira.collectors.common import load_sources

TODAY = date(2026, 12, 2)
FII_CNPJ, OTHER_FII = "00.332.266/0001-31", "11.111.111/0001-11"

COMPL = ("CNPJ_Fundo_Classe;Data_Referencia;Versao;Valor_Ativo;Patrimonio_Liquido;Cotas_Emitidas;"
         "Valor_Patrimonial_Cotas;Percentual_Dividend_Yield_Mes\n"
         f"{FII_CNPJ};2026-09-01;1;100.00;90.00;10;9.0;0.01\n"
         f"{FII_CNPJ};2026-10-01;1;200.00;190.00;10;19.0;0.01\n"
         f"{FII_CNPJ};2026-10-01;2;259735756.51;258202136.67;2800149;92.5;0.004\n"
         f"{OTHER_FII};2026-10-01;1;1.00;1.00;1;1.0;0.01\n")
ATIVO = ("CNPJ_Fundo_Classe;Data_Referencia;Versao;Total_Passivo\n"
         f"{FII_CNPJ};2026-10-01;2;1533619.84\n{OTHER_FII};2026-10-01;1;5\n")

HDR = ("CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;CD_CVM;GRUPO_DFP;MOEDA;ESCALA_MOEDA;ORDEM_EXERC;"
       "DT_INI_EXERC;DT_FIM_EXERC;CD_CONTA;DS_CONTA;VL_CONTA;ST_CONTA_FIXA\n")


def line(cnpj, cvm_code, ref, ini, conta, value, ordem="ÚLTIMO", fim=None, versao=1, scale="MIL"):
    return (f"{cnpj};{ref};{versao};X;{cvm_code};g;REAL;{scale};{ordem};{ini};{fim or ref};"
            f"{conta};d;{value};S\n")


CO, CO_CVM = "02.635.522/0001-95", "025496"
REF = "2026-06-30"
DRE_CON = HDR + "".join([
    line(CO, CO_CVM, REF, "2026-01-01", "3.01", "1000"),
    line(CO, CO_CVM, REF, "2026-04-01", "3.01", "400"),            # quarter only: must lose
    line(CO, CO_CVM, REF, "2026-01-01", "3.05", "-50"),
    line(CO, CO_CVM, REF, "2026-01-01", "3.11", "100.5", versao=1),
    line(CO, CO_CVM, REF, "2026-01-01", "3.11", "120", versao=2),  # newer version wins
    line(CO, CO_CVM, REF, "2025-01-01", "3.01", "999", ordem="PENÚLTIMO", fim="2025-06-30"),
    line("99.999.999/0001-99", "000001", REF, "2026-01-01", "3.01", "5"),  # not ours
])
BPA_CON = HDR + "".join([
    line(CO, CO_CVM, REF, "", "1.01.01", "300"), line(CO, CO_CVM, REF, "", "1.01.02", "20")])
BPP_CON = HDR + "".join([
    line(CO, CO_CVM, REF, "", "2.01.04", "70"), line(CO, CO_CVM, REF, "", "2.02.01", "430"),
    line(CO, CO_CVM, REF, "", "2.03", "2000")])
DRE_IND = HDR + line(CO, CO_CVM, REF, "2026-01-01", "3.01", "1")  # consolidated must be preferred


def make_zip(path, members):
    with zipfile.ZipFile(path, "w") as zf:
        for name, text in members.items():
            zf.writestr(name, text.encode("latin-1"))


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    yield c
    c.close()


@pytest.fixture
def sources():
    return load_sources()


@pytest.fixture
def downloader():
    """Fake download: writes small zips; 2025 files are header-only, 2026 hold the data."""
    calls = []

    def fake(url, dest):
        calls.append(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        year = url[-8:-4]
        data = year == "2026"
        if "inf_mensal" in url:
            make_zip(dest, {
                f"inf_mensal_fii_complemento_{year}.csv": COMPL if data else COMPL.split("\n")[0] + "\n",
                f"inf_mensal_fii_ativo_passivo_{year}.csv": ATIVO if data else ATIVO.split("\n")[0] + "\n",
                f"inf_mensal_fii_geral_{year}.csv": "x\n"})
        else:
            kind = "dfp" if "dfp_" in url else "itr"
            make_zip(dest, {f"{kind}_cia_aberta_DRE_con_{year}.csv": DRE_CON if data else HDR,
                            f"{kind}_cia_aberta_DRE_ind_{year}.csv": DRE_IND if data else HDR,
                            f"{kind}_cia_aberta_BPA_con_{year}.csv": BPA_CON if data else HDR,
                            f"{kind}_cia_aberta_BPP_con_{year}.csv": BPP_CON if data else HDR,
                            f"{kind}_cia_aberta_DMPL_con_{year}.csv": "ignored\n"})
        return True

    fake.calls = calls
    return fake


def add_assets(conn):
    fii = db.upsert_asset(conn, "XPTO11", "Fundo", "fii", None)
    stock = db.upsert_asset(conn, "AAAA3", "Cia", "stock", None)
    db.upsert_asset(conn, "NOID11", "Sem id", "fii", None)
    conn.commit()
    db.set_asset_ids(conn, "XPTO11", FII_CNPJ, None)
    db.set_asset_ids(conn, "AAAA3", None, CO_CVM)
    return fii, stock


def run(conn, sources, downloader, tmp_path):
    return cvm.collect(conn, sources, download=downloader, raw_dir=tmp_path / "raw", today=TODAY)


# --- schema / set-id ---------------------------------------------------------
def test_migration_adds_id_columns_keeping_data(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript("CREATE TABLE assets (id INTEGER PRIMARY KEY, ticker TEXT UNIQUE, name TEXT NOT NULL,"
                      " asset_class TEXT NOT NULL, sector TEXT);"
                      "INSERT INTO assets (ticker, name, asset_class) VALUES ('AAAA3','A','stock');")
    old.commit()
    old.close()
    c = db.connect(path)
    row = c.execute("SELECT ticker, cnpj, cvm_code FROM assets").fetchone()
    assert tuple(row) == ("AAAA3", None, None)
    c.close()
    db.connect(path).close()  # migrating twice is harmless


def test_set_id_cli(conn, capsys):
    db.upsert_asset(conn, "XPTO11", "Fundo", "fii", None)
    conn.commit()
    args = cli.build_parser().parse_args(["set-id", "XPTO11", "--cnpj", FII_CNPJ, "--cvm-code", "0025496"])
    assert cli.cmd_set_id(args, conn) == 0
    row = conn.execute("SELECT cnpj, cvm_code FROM assets").fetchone()
    assert tuple(row) == ("00332266000131", "25496")
    bad = cli.build_parser().parse_args(["set-id", "XPTO11", "--cnpj", "123"])
    assert cli.cmd_set_id(bad, conn) == 1
    unknown = cli.build_parser().parse_args(["set-id", "ZZZZ3", "--cnpj", FII_CNPJ])
    assert cli.cmd_set_id(unknown, conn) == 1
    assert "Erro" in capsys.readouterr().out


# --- parsing / filtering -----------------------------------------------------
def test_fii_filters_by_cnpj_and_takes_newest_version(tmp_path):
    z = tmp_path / "f.zip"
    make_zip(z, {"inf_mensal_fii_complemento_2026.csv": COMPL, "inf_mensal_fii_ativo_passivo_2026.csv": ATIVO})
    rows = cvm.parse_fii(z, {"00332266000131": 7})
    assert {r["asset_id"] for r in rows} == {7}  # OTHER_FII ignored
    r = next(r for r in rows if r["reference_date"] == "2026-10-01")
    assert r["net_worth_cents"] == 25820213667
    assert r["total_assets_cents"] == 25973575651
    assert r["liabilities_cents"] == 153361984
    assert r["shares_outstanding"] == 2800149
    assert r["dividend_per_share_cents"] == round(0.004 * 92.5 * 100)  # derived: yield x NAV/share
    assert "complemento#4" in r["source_rows"]  # version 2 line, not version 1


def test_company_statements_parsing(tmp_path):
    z = tmp_path / "d.zip"
    make_zip(z, {"dfp_cia_aberta_DRE_con_2026.csv": DRE_CON, "dfp_cia_aberta_DRE_ind_2026.csv": DRE_IND,
                 "dfp_cia_aberta_BPA_con_2026.csv": BPA_CON, "dfp_cia_aberta_BPP_con_2026.csv": BPP_CON,
                 "dfp_cia_aberta_DMPL_con_2026.csv": "ignored\n"})
    rows = cvm.parse_statements(z, {}, {"25496": 3})  # CVM code matches despite zero padding
    assert len(rows) == 1
    r = rows[0]
    assert r["revenue_cents"] == 1000 * 1000 * 100          # MIL scale, accumulated row, consolidated
    assert r["net_income_cents"] == 120 * 1000 * 100        # newest version
    assert r["ebit_cents"] == -50 * 1000 * 100
    assert r["equity_cents"] == 2000 * 1000 * 100
    assert r["gross_debt_cents"] == 500 * 1000 * 100        # current + non-current
    assert r["cash_cents"] == 320 * 1000 * 100
    assert r["period_start"] == "2026-01-01"
    assert "revenue=DRE_con#2" in r["source_rows"]


def test_company_matches_by_cnpj_too(tmp_path):
    z = tmp_path / "d.zip"
    make_zip(z, {"itr_cia_aberta_DRE_con_2026.csv": DRE_CON})
    assert len(cvm.parse_statements(z, {"02635522000195": 1}, {})) == 1


def test_missing_columns_reported(tmp_path):
    z = tmp_path / "f.zip"
    make_zip(z, {"inf_mensal_fii_complemento_2026.csv": "CNPJ_Fundo_Classe;x\n",
                 "inf_mensal_fii_ativo_passivo_2026.csv": ATIVO})
    with pytest.raises(cvm.CollectorError):
        cvm.parse_fii(z, {})


# --- collector ---------------------------------------------------------------
def test_collect_loads_only_our_assets_and_warns_about_missing_ids(conn, sources, downloader, tmp_path):
    add_assets(conn)
    result = run(conn, sources, downloader, tmp_path)
    assert result.failures == []
    assert any("NOID11" in w for w in result.warnings)
    assert conn.execute("SELECT COUNT(*) FROM fii_monthly").fetchone()[0] == 2   # Sep + Oct of our FII
    types = [r[0] for r in conn.execute("SELECT period_type FROM company_statements ORDER BY 1")]
    assert types == ["DFP", "ITR"]
    assert result.added == 4
    row = conn.execute("SELECT source, source_file FROM fii_monthly").fetchone()
    assert row["source"] == "cvm-dados-abertos" and row["source_file"].startswith("inf_mensal_fii_")
    assert len(downloader.calls) == 6  # (fii + dfp + itr) x (2026, 2025)


def test_collect_is_idempotent(conn, sources, downloader, tmp_path):
    add_assets(conn)
    run(conn, sources, downloader, tmp_path)

    def snapshot():
        out = []
        for table in ("fii_monthly", "company_statements"):
            for r in conn.execute(f"SELECT * FROM {table} ORDER BY 1, 2"):
                out.append({k: r[k] for k in r.keys() if k != "fetched_at"})
        return out

    first = snapshot()
    second = run(conn, sources, downloader, tmp_path)
    assert second.added == 0
    assert snapshot() == first


def test_no_ids_means_no_download(conn, sources, downloader, tmp_path):
    db.upsert_asset(conn, "NOID11", "Sem id", "fii", None)
    result = run(conn, sources, downloader, tmp_path)
    assert downloader.calls == [] and len(result.warnings) == 1


def test_current_year_404_is_ignored_but_other_errors_fail(conn, sources, downloader, tmp_path):
    add_assets(conn)

    def flaky(url, dest):
        if url.endswith("2026.zip") and "inf_mensal" in url:
            raise urllib.error.HTTPError(url, 404, "nf", {}, None)
        if "itr_" in url:
            raise urllib.error.HTTPError(url, 500, "boom", {}, None)
        return downloader(url, dest)

    result = run(conn, sources, flaky, tmp_path)
    assert len(result.failures) == 2 and all("itr_cia_aberta" in f for f in result.failures)


def test_registered_in_update(conn, sources, downloader, tmp_path, monkeypatch):
    assert "cvm" in collectors.COLLECTORS
    monkeypatch.setitem(collectors.COLLECTORS, "cvm", lambda c, s: run(c, s, downloader, tmp_path))
    add_assets(conn)
    results = collectors.run(conn, only="cvm", sources=sources)
    assert [r.name for r in results] == ["cvm"] and results[0].added == 4


# --- download cache ----------------------------------------------------------
class FakeResp:
    def __init__(self, body, headers):
        self.body, self.headers = body, headers

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def test_download_cache_skips_unchanged(tmp_path):
    dest = tmp_path / "raw" / "f.zip"
    seen = []
    same = {"ETag": '"a"', "Last-Modified": "Sat, 28 Nov 2026 18:32:03 GMT", "Content-Length": "7"}

    def opener(req, timeout):
        seen.append(dict(req.header_items()))
        if "If-none-match" in seen[-1]:
            raise urllib.error.HTTPError(req.full_url, 304, "nm", {}, None)
        return FakeResp(b"zipdata", same)

    assert cvm.download_if_changed("http://x/f.zip", dest, opener) is True
    assert dest.read_bytes() == b"zipdata"
    assert cvm.download_if_changed("http://x/f.zip", dest, opener) is False  # 304
    assert seen[1]["If-none-match"] == '"a"'

    # server without conditional support, same headers/size -> still skipped
    assert cvm.download_if_changed("http://x/f.zip", dest, lambda r, timeout: FakeResp(b"zipdata", same)) is False

    changed = lambda r, timeout: FakeResp(b"newer!!", {"ETag": '"b"', "Content-Length": "7"})  # noqa: E731
    assert cvm.download_if_changed("http://x/f.zip", dest, changed) is True
    assert dest.read_bytes() == b"newer!!"


# --- status --------------------------------------------------------------------
def test_status_flags_stale_data(conn):
    fii, stock = add_assets(conn)
    db.upsert_asset(conn, None, "CDB X", "fixed_income", None)
    conn.executemany("INSERT INTO prices VALUES (?, ?, 100, 's', 'f')",
                     [(fii, "2026-11-30"), (stock, "2026-10-01")])
    conn.execute("INSERT INTO fii_monthly (asset_id, reference_date, source, fetched_at, source_file, source_rows)"
                 " VALUES (?, '2026-10-01', 's', 'f', 'z', 'r')", (fii,))
    conn.execute("INSERT INTO company_statements (asset_id, reference_date, period_type, source, fetched_at,"
                 " source_file, source_rows) VALUES (?, '2026-03-31', 'ITR', 's', 'f', 'z', 'r')", (stock,))
    rows = {r[0]: r for r in cli.status_rows(conn, TODAY, 7, 120)}
    assert rows["XPTO11"][1:] == ["2026-11-30", "2026-10-01", ""]                    # fresh
    assert rows["AAAA3"][3] == "desatualizado"                                       # old price and report
    assert rows["NOID11"][1:3] == ["sem dados", "sem dados"] and rows["NOID11"][3] == "desatualizado"
    assert rows["CDB X"][1:] == ["—", "—", ""]                                       # not applicable


def test_status_command_output_in_portuguese(conn, capsys):
    add_assets(conn)
    assert cli.cmd_status(None, conn, today=TODAY) == 0
    out = capsys.readouterr().out
    assert "Último preço" in out and "desatualizado" in out


def test_stale_thresholds_configurable(tmp_path):
    cfg = tmp_path / "c.json"
    assert db.get_stale_thresholds(cfg) == (7, 120)
    cfg.write_text('{"stale_price_days": 3, "stale_cvm_days": 30}')
    assert db.get_stale_thresholds(cfg) == (3, 30)
