"""Market universe: CVM parsers (tiny zips with the real column layout), ticker rules, collector, services, CLI."""

import urllib.error
import zipfile
from datetime import date
from decimal import Decimal

import pytest

from carteira import cli, collectors, db, messages as m, needs
from carteira.collectors import universe
from carteira.collectors.common import load_sources
from carteira.services import candidates, universe as universe_service

TODAY = date(2026, 12, 2)
HGLG, KNCR, OLD, TWIN_A, TWIN_B, PRIVATE = (
    "11.728.688/0001-47", "16.706.958/0001-32", "22.222.222/0001-22", "33.333.333/0001-33", "44.444.444/0001-44",
    "55.555.555/0001-55")

GERAL_H = ("Tipo_Fundo_Classe;CNPJ_Fundo_Classe;Data_Referencia;Versao;Nome_Fundo_Classe;Publico_Alvo;Codigo_ISIN;"
           "Fundo_Exclusivo;Segmento_Atuacao;Mercado_Negociacao_Bolsa\n")


def geral(cnpj, ref, name, isin, segment="Multicategoria", listed="S", version=1):
    return f"Fundo;{cnpj};{ref};{version};{name};INVESTIDORES EM GERAL;{isin};N;{segment};{listed}\n"


COMPL_H = ("CNPJ_Fundo_Classe;Data_Referencia;Versao;Total_Numero_Cotistas;Valor_Ativo;Patrimonio_Liquido;"
           "Cotas_Emitidas;Valor_Patrimonial_Cotas;Percentual_Dividend_Yield_Mes\n")


def compl(cnpj, ref, net_worth, version=1, dy="0.008"):
    return f"{cnpj};{ref};{version};1000;{net_worth};{net_worth};10;1;{dy}\n"


AP_COLS = ["Total_Passivo", "Total_Investido", *universe.REAL_ESTATE, *universe.RECEIVABLES, *universe.FII_SHARES]
AP_H = "CNPJ_Fundo_Classe;Data_Referencia;Versao;" + ";".join(AP_COLS) + "\n"


def ativo(cnpj, ref, real_estate=0, cri=0, fii=0, version=1):
    values = {c: "" for c in AP_COLS}
    values.update(Total_Passivo="5", Total_Investido=str(real_estate + cri + fii),
                  Direitos_Bens_Imoveis=str(real_estate), CRI=str(cri), FII=str(fii))
    return f"{cnpj};{ref};{version};" + ";".join(values[c] for c in AP_COLS) + "\n"


FII_2026 = {
    "geral": GERAL_H + geral(HGLG, "2026-09-01", "PATRIA LOG FII", "BRHGLGCTF004")
    + geral(HGLG, "2026-10-01", "PÁTRIA LOG FII", "BRHGLGCTF004")
    + geral(KNCR, "2026-10-01", "KINEA RENDIMENTOS FII", "BRKNCRCTF000", segment="Logística")
    + geral(TWIN_A, "2026-10-01", "FUNDO A", "BRTWINCTF001") + geral(TWIN_B, "2026-09-01", "FUNDO B", "BRTWINCTF001")
    + geral(PRIVATE, "2026-10-01", "FUNDO FECHADO", "BR09XMCTF001", listed="N"),
    "complemento": COMPL_H + compl(HGLG, "2026-10-01", "100.00") + compl(HGLG, "2026-10-01", "150.00", version=2)
    + compl(KNCR, "2026-10-01", "80.00") + compl(PRIVATE, "2026-10-01", "1.00"),
    "ativo_passivo": AP_H + ativo(HGLG, "2026-10-01", real_estate=98, cri=2)
    + ativo(KNCR, "2026-10-01", cri=85, fii=15) + ativo(PRIVATE, "2026-10-01", real_estate=1),
}
FII_2025 = {
    "geral": GERAL_H + geral(OLD, "2025-12-01", "VELHO FII", "BRHGLGCTF004")    # stale twin of HGLG11
    + geral(HGLG, "2025-12-01", "PATRIA LOG FII", "BRHGLGCTF004"),
    "complemento": COMPL_H + compl(HGLG, "2025-12-01", "90.00"),
    "ativo_passivo": AP_H + ativo(HGLG, "2025-12-01", real_estate=50, cri=50),
}

WEG, BANK, GONE = "84.429.695/0001-11", "60.872.504/0001-23", "66.666.666/0001-66"
FCA_GERAL_H = ("CNPJ_Companhia;Data_Referencia;Versao;ID_Documento;Nome_Empresarial;Codigo_CVM;Setor_Atividade;"
               "Situacao_Registro_CVM;Situacao_Emissor\n")
FCA_VM_H = ("CNPJ_Companhia;Data_Referencia;Versao;ID_Documento;Nome_Empresarial;Valor_Mobiliario;Codigo_Negociacao;"
            "Mercado;Data_Inicio_Negociacao;Data_Fim_Negociacao;Segmento\n")


def vm(cnpj, ticker, security="Ações Ordinárias", market="Bolsa", end="", version=1, ref="2025-01-01"):
    return f"{cnpj};{ref};{version};1;X;{security};{ticker};{market};2000-01-01;{end};Novo Mercado\n"


FCA_2025 = {
    "geral": FCA_GERAL_H + f"{WEG};2025-01-01;1;1;WEG S.A.;005410;Máquinas e Equipamentos;Ativo;Fase Operacional\n"
    + f"{BANK};2025-01-01;1;2;BANCO X;019348;Bancos;Ativo;Fase Operacional\n"
    + f"{BANK};2025-01-01;2;3;BANCO X S.A.;019348;Bancos;Ativo;Fase Operacional\n"
    + f"{GONE};2025-01-01;1;4;CANCELADA;000999;Comércio;Cancelado;Fase Operacional\n",
    "valor_mobiliario": FCA_VM_H + vm(WEG, "WEGE3") + vm(WEG, "", security="Debêntures", market="Balcão Organizado")
    + vm(BANK, "BNKX3") + vm(BANK, "BNKX4", "Ações Preferenciais", version=2) + vm(BANK, "BNKX11", "Units", version=2)
    + vm(BANK, "BNKX5", "Ações Preferenciais", end="2024-12-31", version=2) + vm(GONE, "GONE3"),
}


def make_zip(path, prefix, year, members):
    with zipfile.ZipFile(path, "w") as zf:
        for part, text in members.items():
            zf.writestr(f"{prefix}_{part}_{year}.csv", text.encode("latin-1"))


STMT_H = ("CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;CD_CVM;GRUPO_DFP;MOEDA;ESCALA_MOEDA;ORDEM_EXERC;DT_INI_EXERC;"
          "DT_FIM_EXERC;CD_CONTA;DS_CONTA;VL_CONTA;ST_CONTA_FIXA\n")
SHARES_H = ("CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;QT_ACAO_ORDIN_CAP_INTEGR;QT_ACAO_PREF_CAP_INTEGR;"
            "QT_ACAO_TOTAL_CAP_INTEGR;QT_ACAO_ORDIN_TESOURO;QT_ACAO_PREF_TESOURO;QT_ACAO_TOTAL_TESOURO\n")


def stmt(cnpj, ref, code, value, start=""):
    return f"{cnpj};{ref};1;X;005410;g;REAL;MIL;ÚLTIMO;{start};{ref};{code};d;{value};S\n"


def company_files(kind, year):
    """DFP/ITR members: WEG (listed) and an unlisted company that must be skipped."""
    ref = f"{year}-12-31" if kind == "dfp" else f"{year}-09-30"
    other = "77.777.777/0001-77"
    return {
        "DRE_con": STMT_H + stmt(WEG, ref, "3.01", "1000", f"{year}-01-01") + stmt(WEG, ref, "3.11", "150",
                                                                                     f"{year}-01-01")
        + stmt(other, ref, "3.01", "5", f"{year}-01-01"),
        "BPP_con": STMT_H + stmt(WEG, ref, "2.03", "4000"),
        "composicao_capital": SHARES_H + f"{WEG};{ref};1;WEG;4197317998;0;4197317998;1488307;0;1488307\n"
        + f"{WEG};{ref};2;WEG;4197317998;0;4197317998;1000;0;1000\n" + f"{other};{ref};1;X;1;0;1;0;0;0\n",
    }


def fake_download(url, dest):
    """Writes tiny zips: FII data for 2025/2026; FCA for 2025 only (2026 answers 404, not published yet);
    DFP up to 2025 and ITR up to 2026."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    year = url[-8:-4]
    if "dfp_" in url or "itr_" in url:
        kind = "dfp" if "dfp_" in url else "itr"
        if kind == "dfp" and year == "2026":
            raise urllib.error.HTTPError(url, 404, "not found", None, None)
        make_zip(dest, f"{kind}_cia_aberta", year, company_files(kind, year))
    elif "inf_mensal" in url:
        make_zip(dest, "inf_mensal_fii", year, FII_2026 if year == "2026" else FII_2025)
    elif year == "2026":
        raise urllib.error.HTTPError(url, 404, "not found", None, None)
    else:
        make_zip(dest, "fca_cia_aberta", year, FCA_2025)
    return True


def fill_universe(conn, raw_dir):
    return universe.collect(conn, load_sources(), download=fake_download, raw_dir=raw_dir, today=TODAY)


@pytest.fixture
def downloader():
    return fake_download


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "u.db")
    yield c
    c.close()


def collect(conn, downloader, tmp_path):
    return universe.collect(conn, load_sources(), download=downloader, raw_dir=tmp_path / "raw", today=TODAY)


# --- ticker rules --------------------------------------------------------------------------
@pytest.mark.parametrize("isin,ticker", [("BRHGLGCTF004", "HGLG11"), (" brkncrctf000 ", "KNCR11"),
                                         ("BR09XMCTF001", None), ("BRPETRACNPR6", None), ("", None)])
def test_fii_ticker_from_isin(isin, ticker):
    assert universe.fii_ticker(isin) == ticker


def fund(ref, ticker="TWIN11"):
    return {"ticker": ticker, "reference_date": ref}


def test_same_isin_rules():
    stale, fresh = fund("2025-12-01"), fund("2026-10-01")
    universe.resolve_tickers([stale, fresh], 6)
    assert (stale["ticker"], stale["ticker_status"]) == (None, "superseded")
    assert (fresh["ticker"], fresh["ticker_status"]) == ("TWIN11", "derived")
    late, on_time = fund("2026-09-01"), fund("2026-10-01")             # one month late: never guess
    universe.resolve_tickers([late, on_time], 6)
    assert late["ticker"] is on_time["ticker"] is None
    assert late["ticker_status"] == on_time["ticker_status"] == "ambiguous"
    alone, none = fund("2026-10-01", "ALON11"), fund("2026-10-01", None)
    universe.resolve_tickers([alone, none], 6)
    assert alone["ticker_status"] == "derived" and none["ticker_status"] == "none"


# --- collector -----------------------------------------------------------------------------
def test_collect_stores_fiis_companies_and_tickers(conn, downloader, tmp_path):
    result = collect(conn, downloader, tmp_path)
    assert result.failures == [] and result.added > 0
    fiis = {r["cnpj"]: r for r in conn.execute("SELECT * FROM universe_fii")}
    hglg = fiis[db.normalize_cnpj(HGLG)]
    assert (hglg["ticker"], hglg["name"], hglg["reference_date"]) == ("HGLG11", "PÁTRIA LOG FII", "2026-10-01")
    assert hglg["source_file"] == "inf_mensal_fii_2026.zip" and hglg["source_rows"].startswith("inf_mensal_fii_geral")
    assert fiis[db.normalize_cnpj(OLD)]["ticker_status"] == "superseded"
    assert {fiis[db.normalize_cnpj(c)]["ticker_status"] for c in (TWIN_A, TWIN_B)} == {"ambiguous"}
    assert fiis[db.normalize_cnpj(PRIVATE)]["listed"] == 0 and fiis[db.normalize_cnpj(PRIVATE)]["ticker"] is None
    month = conn.execute("SELECT * FROM universe_fii_monthly WHERE cnpj = ? AND reference_date = '2026-10-01'",
                         (db.normalize_cnpj(HGLG),)).fetchone()
    assert month["net_worth_cents"] == 15000 and month["holders"] == 1000            # newest version wins
    assert (month["invested_cents"], month["real_estate_cents"], month["receivables_cents"]) == (10000, 9800, 200)
    # only listed funds get monthly rows
    assert conn.execute("SELECT COUNT(*) FROM universe_fii_monthly WHERE cnpj = ?",
                        (db.normalize_cnpj(PRIVATE),)).fetchone()[0] == 0
    tickers = {r["ticker"]: r for r in conn.execute("SELECT * FROM universe_ticker")}
    assert set(tickers) == {"WEGE3", "BNKX4", "BNKX11", "GONE3"}    # newest FCA version; no debentures/ended
    assert tickers["BNKX11"]["security"] == "Units"
    bank = conn.execute("SELECT * FROM universe_company WHERE cnpj = ?", (db.normalize_cnpj(BANK),)).fetchone()
    assert (bank["name"], bank["cvm_code"], bank["sector"]) == ("BANCO X S.A.", "19348", "Bancos")


def test_collect_stores_statements_and_share_counts_of_listed_companies(conn, downloader, tmp_path):
    result = collect(conn, downloader, tmp_path)
    assert result.failures == []
    rows = conn.execute("SELECT * FROM universe_company_statements ORDER BY reference_date").fetchall()
    assert {r["cnpj"] for r in rows} == {db.normalize_cnpj(WEG)}                 # unlisted company skipped
    assert [(r["reference_date"], r["period_type"]) for r in rows] == [
        ("2024-09-30", "ITR"), ("2024-12-31", "DFP"), ("2025-09-30", "ITR"), ("2025-12-31", "DFP"),
        ("2026-09-30", "ITR")]                                                    # statements_years_back = 2
    last = rows[-1]
    assert (last["revenue_cents"], last["net_income_cents"], last["equity_cents"]) == (1_000_000_00, 150_000_00,
                                                                                      4_000_000_00)
    assert last["source_file"] == "itr_cia_aberta_2026.zip" and "revenue=DRE_con#2" in last["source_rows"]
    share = conn.execute("SELECT * FROM universe_company_shares WHERE reference_date = '2026-09-30'").fetchone()
    assert (share["ordinary"], share["treasury"], share["period_type"]) == (4197317998, 1000, "ITR")  # newest version
    assert share["source_rows"] == "itr_cia_aberta_composicao_capital_2026.csv#3"


def test_collect_fills_only_empty_ids_of_held_assets(conn, downloader, tmp_path):
    db.upsert_asset(conn, "HGLG11", "Pátria", "fii", "Logística")
    db.upsert_asset(conn, "WEGE3", "WEG", "stock", None)
    db.upsert_asset(conn, "BNKX4", "Banco", "stock", "Meu setor")
    conn.commit()
    db.set_asset_ids(conn, "BNKX4", "99.999.999/0001-99", None)       # user's CNPJ is never overwritten
    result = collect(conn, downloader, tmp_path)
    rows = {r["ticker"]: r for r in conn.execute("SELECT * FROM assets")}
    assert rows["HGLG11"]["cnpj"] == db.normalize_cnpj(HGLG) and rows["HGLG11"]["sector"] == "Logística"
    assert (rows["WEGE3"]["cnpj"], rows["WEGE3"]["cvm_code"], rows["WEGE3"]["sector"]) == (
        db.normalize_cnpj(WEG), "5410", "Máquinas e Equipamentos")
    assert rows["BNKX4"]["cnpj"] == "99999999000199" and rows["BNKX4"]["sector"] == "Meu setor"
    assert rows["BNKX4"]["cvm_code"] == "19348"
    assert any("WEGE3 (CNPJ, código CVM, setor)" in w for w in result.warnings)


def test_partial_download_keeps_the_stored_universe(conn, downloader, tmp_path):
    collect(conn, downloader, tmp_path)

    def broken(url, dest):
        raise urllib.error.URLError("offline")

    result = collect(conn, broken, tmp_path)
    assert result.failures and conn.execute("SELECT COUNT(*) FROM universe_fii").fetchone()[0] > 0
    assert conn.execute("SELECT COUNT(*) FROM universe_ticker").fetchone()[0] == 4


def test_missing_columns_are_reported(conn, tmp_path):
    def bad(url, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        make_zip(dest, "inf_mensal_fii" if "inf_mensal" in url else "fca_cia_aberta", url[-8:-4],
                 {"geral": "x;y\n1;2\n", "complemento": "x\n", "ativo_passivo": "x\n", "valor_mobiliario": "x\n"})

    result = universe.collect(conn, load_sources(), download=bad, raw_dir=tmp_path / "raw", today=TODAY)
    assert len(result.failures) == 4 and all(m.UPDATE_MISSING_COLUMNS.split("{")[0] in f for f in result.failures)
    assert conn.execute("SELECT COUNT(*) FROM universe_fii").fetchone()[0] == 0


def test_universe_runs_before_cvm_in_update():
    names = list(collectors.COLLECTORS)
    assert names.index("universe") < names.index("cvm") and "universe" in m.UPDATE_LABELS


# --- services ------------------------------------------------------------------------------
CFG = needs.parse_config(needs.CONFIG_FILE.read_text(encoding="utf-8"))


@pytest.fixture
def filled(conn, downloader, tmp_path):
    collect(conn, downloader, tmp_path)
    return conn


def test_summary(filled, conn):
    s = universe_service.summary(conn)
    assert (s.fii_count, s.fii_ambiguous, s.stock_tickers, s.company_count) == (2, 2, 3, 2)   # GONE3 cancelled
    assert s.fii_reference == "2026-10-01" and not s.empty


def test_empty_universe_summary(conn):
    assert universe_service.summary(conn).empty


def test_search_and_types(filled, conn):
    items = universe_service.search(conn, cfg=CFG)
    assert [i.ticker for i in items] == ["HGLG11", "KNCR11", "BNKX11", "BNKX4", "WEGE3"]
    hglg, kncr = items[0], items[1]
    assert hglg.fii_type == "brick" and hglg.mix.real_estate == Decimal("0.98")
    assert kncr.fii_type == "paper" and "inf_mensal_fii_2026.zip" in kncr.source
    assert [i.ticker for i in universe_service.search(conn, "patria", cfg=CFG)] == ["HGLG11"]     # no accents
    assert [i.ticker for i in universe_service.search(conn, "papel", cfg=CFG)] == ["KNCR11"]      # by type
    assert [i.ticker for i in universe_service.search(conn, "", "stock", cfg=CFG)] == ["BNKX11", "BNKX4", "WEGE3"]
    assert len(universe_service.search(conn, limit=2, cfg=CFG)) == 2
    weg = universe_service.lookup(conn, "wege3", cfg=CFG)
    assert (weg.asset_class, weg.cvm_code, weg.group) == ("stock", "5410", "Máquinas e Equipamentos")
    assert universe_service.lookup(conn, "GONE3", cfg=CFG) is None and universe_service.lookup(conn, "TWIN11") is None


@pytest.mark.parametrize("mix,kind", [
    ((Decimal("0.6"), Decimal("0.4"), None), "brick"), ((Decimal("0.5"), Decimal("0.5"), None), "hybrid"),
    ((None, None, Decimal("0.9")), "fof"), ((None, None, None), "unknown")])
def test_fii_type(mix, kind):
    assert universe_service.fii_type(universe_service.FiiMix("2026-10-01", *mix), Decimal("0.6")) == kind


def test_add_candidate_from_universe(filled, conn):
    out = candidates.add_candidate(conn, "kncr11")
    assert out.ok and "CVM" in out.message
    row = conn.execute("SELECT * FROM assets WHERE ticker = 'KNCR11'").fetchone()
    # FII sector = computed type, not the reported 'Logística'
    assert (row["asset_class"], row["sector"], row["cnpj"], row["is_candidate"]) == (
        "fii", "Papel", db.normalize_cnpj(KNCR), 1)
    out = candidates.add_candidate(conn, "WEGE3", None, "Minha WEG", "Indústria")
    row = conn.execute("SELECT * FROM assets WHERE ticker = 'WEGE3'").fetchone()
    assert (row["name"], row["sector"], row["cvm_code"]) == ("Minha WEG", "Indústria", "5410")    # user wins
    out = candidates.add_candidate(conn, "HGLG11", "stock")
    assert not out.ok and "FIIs" in out.message
    assert not candidates.add_candidate(conn, "ZZZZ3").ok                                         # unknown


def test_cli_universe(filled, conn, capsys):
    assert cli.cmd_universe(cli.build_parser().parse_args(["universe", "kinea", "--class", "fii"]), conn) == 0
    out = capsys.readouterr().out
    assert "2 FIIs e 3 tickers" in out and "KNCR11" in out and "Papel" in out and "HGLG11" not in out
    assert "2 FII(s) ficaram sem ticker" in out


def test_cli_universe_empty(conn, capsys):
    assert cli.cmd_universe(cli.build_parser().parse_args(["universe"]), conn) == 0
    assert m.UNIVERSE_EMPTY in capsys.readouterr().out
