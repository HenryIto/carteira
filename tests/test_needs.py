"""Candidate needs: where the portfolio needs new candidates (core, service and CLI)."""

from datetime import date
from decimal import Decimal

import pytest

from carteira import cli, db, messages as m, needs
from carteira.services import needs as needs_service
from test_allocation import CFG_TEXT, add_asset, make_db

NEEDS_TEXT = (needs.CONFIG_FILE).read_text(encoding="utf-8")
CFG = needs.parse_config("""
[diagnosis]
min_gap_pp = 2.0
min_eligible = 2
max_asset_pct_of_class = 40.0
max_group_pct_of_class = 50.0
[universe]
fii_type_min_share = 0.6
""")


def h(label, cls, value, **groups):
    return needs.Holding(label, cls, value, groups)


def by_class(result):
    return {c.asset_class: c for c in result}


# --- config -------------------------------------------------------------------------------
def test_repo_config_is_valid():
    cfg = needs.parse_config(NEEDS_TEXT)
    assert cfg.min_eligible >= 1 and cfg.config_hash


@pytest.mark.parametrize("old,new,fragment", [
    ("min_eligible = 3", "min_eligible = 2.5", "min_eligible"),
    ("min_gap_pp = 2.0", "min_gap_pp = -1", "min_gap_pp"),
    ("min_gap_pp = 2.0", "", "falta a chave"),
    ("[diagnosis]", "[other]\nx = 1\n[diagnosis]", "desconhecida"),
    ("max_asset_pct_of_class = 40.0", "max_asset_pct_of_class = true", "max_asset_pct_of_class"),
    ("fii_type_min_share = 0.6", "fii_type_min_share = 0.3", "fii_type_min_share"),
])
def test_config_errors_are_in_portuguese(old, new, fragment):
    with pytest.raises(needs.NeedsConfigError, match=fragment):
        needs.parse_config(NEEDS_TEXT.replace(old, new, 1))


# --- diagnose (pure) -------------------------------------------------------------------------
def test_class_below_target_with_few_options_needs_candidates_first():
    holdings = [h("AAAA3", "stock", 60_000, sector="Bancos"), h("BBBB3", "stock", 20_000, sector="Energia"),
                h("FIIX11", "fii", 20_000, sector="Logística")]
    result = needs.diagnose(holdings, {"stock": 5000, "fii": 5000}, {"stock": ["AAAA3", "BBBB3"],
                                                                     "fii": ["FIIX11"]}, CFG)
    assert [c.asset_class for c in result] == ["fii", "stock"]          # need first
    fii = result[0]
    assert fii.level == "need" and fii.current_pct == Decimal("20.00") and fii.gap_pct == Decimal("30.00")
    codes = [s.code for s in fii.signals]
    assert codes == ["few_eligible", "below_target", "asset_concentration", "group_concentration"]
    assert fii.signals[0].params == {"count": 1, "min": 2, "missing": 1}
    stock = result[1]
    assert stock.level == "attention"                                   # 75% in AAAA3 and in Bancos
    assert [s.code for s in stock.signals] == ["asset_concentration", "group_concentration"]
    assert stock.signals[1].params["group"] == "Bancos" and stock.signals[1].params["pct"] == Decimal("75.00")


def test_balanced_class_is_ok_and_classes_without_target_are_skipped():
    holdings = [h("A3", "stock", 30, sector="X"), h("B3", "stock", 30, sector="Y"), h("C3", "stock", 40, sector="Z")]
    result = needs.diagnose(holdings, {"stock": 10000, "fii": 0}, {"stock": ["A3", "B3", "C3"]}, CFG)
    assert len(result) == 1 and result[0].level == "ok" and not result[0].signals


def test_fixed_income_groups_by_issuer_and_index():
    holdings = [h("CDB X", "fixed_income", 70, issuer="Banco X", index="CDI"),
                h("LCI Y", "fixed_income", 20, issuer="Banco Y", index="CDI"),
                h("Tesouro", "fixed_income", 10, issuer=None, index="IPCA")]
    fi = needs.diagnose(holdings, {"fixed_income": 10000}, {"fixed_income": ["CDB X", "LCI Y"]}, CFG)[0]
    groups = [(s.params["kind"], s.params["group"]) for s in fi.signals if s.code == "group_concentration"]
    assert groups == [("issuer", "Banco X"), ("index", "CDI")]
    assert [(g.kind, g.name) for g in fi.groups][-1] == ("index", "IPCA")
    assert ("issuer", None) in [(g.kind, g.name) for g in fi.groups]      # unknown issuer listed, never flagged


def test_class_with_target_and_no_positions():
    result = needs.diagnose([h("A3", "stock", 100, sector="X")], {"stock": 5000, "fii": 5000}, {"stock": ["A3"]}, CFG)
    fii = by_class(result)["fii"]
    assert fii.level == "need" and fii.position_count == 0 and not fii.groups
    assert [s.code for s in fii.signals] == ["few_eligible", "below_target"]


def test_class_clearly_above_target_does_not_ask_for_options():
    holdings = [h("A3", "stock", 90, sector="X"), h("F11", "fii", 10, sector="Y")]
    stock = by_class(needs.diagnose(holdings, {"stock": 5000, "fii": 5000}, {}, CFG))["stock"]
    assert "few_eligible" not in [s.code for s in stock.signals] and stock.level == "attention"


def test_signal_texts_show_numbers():
    text = m.format_need("below_target", {"gap": Decimal("6.5"), "current": Decimal("13.5"), "target": Decimal(20)})
    assert text == "Está 6,5 p.p. abaixo da meta (13,5% hoje × 20,0% de meta)."
    look = m.format_need_look_for("group_concentration", {"kind": "sector", "group": "Logística",
                                                          "pct": Decimal(80), "max": Decimal(50)}, "fii")
    assert look == "FIIs de setor diferente de Logística."
    look = m.format_need_look_for("group_concentration", {"kind": "issuer", "group": "Banco X",
                                                          "pct": Decimal(80), "max": Decimal(50)}, "fixed_income")
    assert look == "Títulos de emissor diferente de Banco X."


# --- service + CLI ----------------------------------------------------------------------------
@pytest.fixture
def conn(tmp_path, monkeypatch):
    cfg = tmp_path / "allocation.toml"
    cfg.write_text(CFG_TEXT, encoding="utf-8")
    monkeypatch.setattr("carteira.allocation.CONFIG_FILE", cfg)
    c = make_db(tmp_path)
    add_asset(c, "AAAA3", "stock", 100, 3000, score=8, sector="Bancos")
    add_asset(c, "BBBB3", "stock", 100, 1000, score=3, sector="Energia")          # score below the minimum
    add_asset(c, "FIIX11", "fii", 10, 9000, score=7, sector="Logística")
    add_asset(c, "NEWW11", "fii", price=5000, score=6.5, candidate=True, sector="Papel")
    db.set_targets(c, {"stock": 4000, "fii": 4000, "fixed_income": 2000, "fund": 0})
    yield c
    c.close()


def test_service_uses_valuation_eligibility_and_latest_run(conn):
    report = needs_service.diagnose(conn, date.today())
    classes = by_class(report.classes)
    assert report.total_cents == 100 * 3000 + 100 * 1000 + 10 * 9000
    assert classes["stock"].eligible == ("AAAA3",)                      # BBBB3 excluded by score
    assert classes["fii"].eligible == ("FIIX11", "NEWW11")              # candidates count as options
    assert classes["fixed_income"].level == "need" and classes["fixed_income"].current_pct == 0
    assert report.analysis_run_id is not None
    assert "análise #" in report.source("few_eligible") and "nota mínima 5,0" in report.source("few_eligible")


def test_service_without_analysis_says_so(tmp_path, monkeypatch):
    cfg = tmp_path / "allocation.toml"
    cfg.write_text(CFG_TEXT, encoding="utf-8")
    monkeypatch.setattr("carteira.allocation.CONFIG_FILE", cfg)
    c = make_db(tmp_path)
    add_asset(c, "AAAA3", "stock", 100, 3000)
    db.set_targets(c, {"stock": 10000})
    report = needs_service.diagnose(c, date.today())
    assert report.classes[0].eligible == () and m.NEEDS_NO_RUN in report.source("few_eligible")
    c.close()


def test_cli_candidate_needs(conn, capsys):
    args = cli.build_parser().parse_args(["candidate", "needs"])
    assert cli.cmd_candidate(args, conn) == 0
    out = capsys.readouterr().out
    assert m.NEEDS_TITLE in out and f"{m.CLASS_LABELS['fixed_income']} · {m.NEEDS_LEVELS['need']}" in out
    assert f"{m.CLASS_LABELS['stock']} · {m.NEEDS_LEVELS['attention']}" in out      # far above target
    assert "Nenhum ativo pode receber aporte" in out
    assert "Fonte:" in out and "→" in out


def test_cli_candidate_add_still_requires_ticker(conn, capsys):
    args = cli.build_parser().parse_args(["candidate", "add"])
    assert cli.cmd_candidate(args, conn) == 1
    assert m.CANDIDATE_TICKER_REQUIRED in capsys.readouterr().out
