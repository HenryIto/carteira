"""Contribution allocation: class budgets, caps, whole units, fallback, guards, CLI and history."""

import sqlite3
from datetime import date
from fractions import Fraction

import pytest

from carteira import allocation, cli, db
from carteira.allocation import Asset, AllocationError, allocate, apportion, parse_config, split_capped

CFG_TEXT = """
[eligibility]
min_score = 5.0
min_coverage = 0.6
blocking_alerts = ["delinquency_high"]
[split]
score_exponent = 1.0
max_pct_per_asset = 100.0
max_pct_of_class = 100.0
[orders]
min_order_cents = 1000
[fallback]
mode = "reserve"
[data_guard]
max_stale_pct = 30.0
"""


def cfg(**changes):
    text = CFG_TEXT
    for old, new in changes.items():
        key, _, section = old.partition("__")
        lines = []
        for line in text.splitlines():
            lines.append(f"{key} = {new}" if line.startswith(f"{key} =") else line)
        text = "\n".join(lines)
    return parse_config(text)


def asset(aid, label, cls, value=0, score=8.0, coverage=0.9, price=1000, status="rated", alerts=(),
          stale=False, position=None, approx=False, run_id=1):
    fixed = cls == "fixed_income"
    return Asset(aid, label, cls, value > 0 if position is None else position, value, approx or fixed,
                 None if fixed else price, None if fixed else "2026-12-01", score, coverage, status, run_id,
                 tuple(alerts), stale)


TARGETS = {"stock": 5000, "fii": 3000, "fixed_income": 2000}


# --- parsing / config ---------------------------------------------------------
@pytest.mark.parametrize("text,cents", [("1.500,00", 150000), ("1500,5", 150050), ("1500", 150000),
                                        ("R$ 2.000,00", 200000), ("0,01", 1), ("1.234.567,89", 123456789)])
def test_parse_brl(text, cents):
    assert allocation.parse_brl(text) == cents


@pytest.mark.parametrize("text", ["abc", "1500.50", "1,500.00", "-10", "", "1.50", "10,005"])
def test_parse_brl_rejects(text):
    with pytest.raises(AllocationError):
        allocation.parse_brl(text)


def test_parse_brl_rejects_zero():
    with pytest.raises(AllocationError):
        allocation.parse_brl("0,00")


def test_repo_config_loads():
    c = allocation.load_config()
    assert c.fallback == "reserve" and len(c.config_hash) == 64


def test_config_validation():
    with pytest.raises(AllocationError):
        parse_config(CFG_TEXT.replace('mode = "reserve"', 'mode = "x"'))
    with pytest.raises(AllocationError):
        parse_config(CFG_TEXT.replace('["delinquency_high"]', '["nope"]'))
    with pytest.raises(AllocationError):
        parse_config(CFG_TEXT.replace("min_coverage = 0.6", "min_coverage = 7"))
    with pytest.raises(AllocationError):
        parse_config(CFG_TEXT.replace("[orders]", "extra = 1\n[orders]"))
    with pytest.raises(AllocationError):
        parse_config(CFG_TEXT.replace("min_score = 5.0\n", ""))


# --- arithmetic ---------------------------------------------------------------
def test_apportion_sums_exactly_and_is_stable():
    out = apportion(100, {"a": Fraction(1), "b": Fraction(1), "c": Fraction(1)})
    assert sum(out.values()) == 100 and out == {"a": 34, "b": 33, "c": 33}


def test_split_capped_redistributes_excess():
    alloc, left = split_capped(1600, {1: Fraction(8), 2: Fraction(4), 3: Fraction(4)},
                               {1: 600, 2: 10000, 3: 10000})
    assert alloc == {1: 600, 2: 500, 3: 500} and left == 0


def test_split_capped_reports_unallocatable():
    alloc, left = split_capped(1000, {1: Fraction(1), 2: Fraction(1)}, {1: 100, 2: 200})
    assert alloc == {1: 100, 2: 200} and left == 700


# --- class budget -------------------------------------------------------------
def test_class_budget_is_proportional_to_gap():
    assets = [asset(1, "AAA3", "stock", 600000), asset(2, "FII1", "fii", 200000),
              asset(3, "CDB", "fixed_income", 200000)]
    plan = allocate(assets, TARGETS, 200000, cfg())
    by = {c.asset_class: c for c in plan.classes}
    # after = 1.200.000: stock target 600k (gap 0), fii 360k (gap 160k), fixed income 240k (gap 40k)
    assert (by["stock"].gap_cents, by["fii"].gap_cents, by["fixed_income"].gap_cents) == (0, 160000, 40000)
    assert (by["stock"].budget_cents, by["fii"].budget_cents, by["fixed_income"].budget_cents) == (0, 160000, 40000)


def test_all_targets_met_splits_by_target():
    targets = {"stock": 3000, "fii": 2000}       # sums 50%: both classes already above target
    assets = [asset(1, "AAA3", "stock", 600000), asset(2, "FII1", "fii", 400000)]
    plan = allocate(assets, targets, 100000, cfg())
    by = {c.asset_class: c for c in plan.classes}
    assert by["stock"].gap_cents == by["fii"].gap_cents == 0
    assert (by["stock"].budget_cents, by["fii"].budget_cents) == (60000, 40000)
    assert by["stock"].basis == "target"


def test_no_targets_keeps_everything_as_reserve():
    plan = allocate([asset(1, "AAA3", "stock", 1000)], {}, 5000, cfg())
    assert [(ln.kind, ln.amount_cents) for ln in plan.lines] == [("reserve", 5000)]


# --- split inside the class, units, leftover ----------------------------------
def test_whole_units_and_leftover_carry():
    assets = [asset(1, "FIIA11", "fii", price=3000, score=8), asset(2, "FIIB11", "fii", price=2500, score=6)]
    plan = allocate(assets, {"fii": 10000}, 20000, cfg())
    buys = {ln.label: ln for ln in plan.lines_of("buy")}
    assert (buys["FIIA11"].units, buys["FIIB11"].units) == (4, 3)      # 3+1 carried / 3
    assert buys["FIIA11"].amount_cents == 12000 and buys["FIIB11"].amount_cents == 7500
    assert [ln.amount_cents for ln in plan.lines_of("leftover")] == [500]
    assert plan.total_cents == 20000


def test_min_order_drops_small_order_and_carries_cash():
    assets = [asset(1, "FIIA11", "fii", price=3000, score=8), asset(2, "FIIB11", "fii", price=2500, score=6)]
    plan = allocate(assets, {"fii": 10000}, 20000, cfg(min_order_cents=9000))
    buys = {ln.label: ln for ln in plan.lines_of("buy")}
    assert set(buys) == {"FIIA11"} and buys["FIIA11"].units == 6
    assert plan.lines_of("leftover")[0].amount_cents == 2000


def test_caps_limit_position_and_report_leftover():
    # one eligible asset, capped at 20% of the portfolio after the contribution (R$ 10.000)
    plan = allocate([asset(1, "FIIA11", "fii", price=1000)], {"fii": 10000}, 10000,
                    cfg(max_pct_per_asset=20.0))
    assert plan.lines_of("buy")[0].amount_cents == 2000
    assert plan.lines_of("leftover")[0].amount_cents == 8000
    assert plan.lines_of("buy")[0].reasons[0]["cap"] == "asset"


def test_existing_position_counts_toward_cap():
    plan = allocate([asset(1, "FIIA11", "fii", value=1500, price=100)], {"fii": 10000}, 5000,
                    cfg(max_pct_per_asset=40.0))      # cap 40% of 6.500 = 2.600; room 1.100
    assert plan.lines_of("buy")[0].amount_cents == 1100


def test_split_proportional_to_score_with_exponent():
    assets = [asset(1, "FIIA11", "fii", score=9, price=100), asset(2, "FIIB11", "fii", score=6, price=100)]
    flat = {ln.label: ln.amount_cents for ln in allocate(assets, {"fii": 10000}, 15000, cfg()).lines_of("buy")}
    assert flat == {"FIIA11": 9000, "FIIB11": 6000}
    sharp = {ln.label: ln.amount_cents
             for ln in allocate(assets, {"fii": 10000}, 15000, cfg(score_exponent=3.0)).lines_of("buy")}
    assert sharp["FIIA11"] > flat["FIIA11"]


def test_fixed_income_is_class_value_for_best_scored():
    assets = [asset(1, "CDB-A", "fixed_income", 1000, score=7), asset(2, "CDB-B", "fixed_income", score=9,
                                                                   position=False)]
    plan = allocate(assets, {"fixed_income": 10000}, 30000, cfg())
    (line,) = plan.lines_of("class_value")
    assert (line.label, line.units, line.amount_cents) == ("CDB-B", None, 30000)


# --- eligibility, fallback ----------------------------------------------------
@pytest.mark.parametrize("kwargs,code", [
    (dict(score=4.0), "score_below"), (dict(coverage=0.3), "coverage_below"),
    (dict(status="not_rated", score=None), "not_rated"), (dict(status=None, score=None), "no_analysis"),
    (dict(alerts=("delinquency_high",)), "blocking_alert"), (dict(price=None), "no_price")])
def test_exclusion_reasons(kwargs, code):
    (d,) = allocate([asset(1, "FIIA11", "fii", **kwargs)], {"fii": 10000}, 5000, cfg()).decisions
    assert not d.eligible and code in [r[0] for r in d.reasons]


def test_non_blocking_alert_keeps_asset_eligible():
    (d,) = allocate([asset(1, "FIIA11", "fii", alerts=("pvp_high",))], {"fii": 10000}, 5000, cfg()).decisions
    assert d.eligible


def test_fund_class_never_eligible():
    (d,) = allocate([asset(1, "FUND1", "fund", 1000)], {"fund": 10000}, 5000, cfg()).decisions
    assert not d.eligible


def test_class_without_eligible_asset_goes_to_reserve():
    assets = [asset(1, "AAA3", "stock", score=3.0), asset(2, "FIIA11", "fii", price=100)]
    plan = allocate(assets, {"stock": 5000, "fii": 5000}, 10000, cfg())
    (reserve,) = plan.lines_of("reserve")
    assert (reserve.asset_class, reserve.amount_cents) == ("stock", 5000)
    assert reserve.reasons[0]["code"] == "no_eligible_asset"
    assert not any(ln.asset_class == "stock" for ln in plan.lines_of("buy"))
    assert plan.total_cents == 10000


def test_redistribute_fallback_moves_budget_to_other_classes():
    text = CFG_TEXT.replace('mode = "reserve"', 'mode = "redistribute"')
    assets = [asset(1, "AAA3", "stock", score=3.0), asset(2, "FIIA11", "fii", price=100)]
    plan = allocate(assets, {"stock": 5000, "fii": 5000}, 10000, parse_config(text))
    assert not plan.lines_of("reserve")
    assert sum(ln.amount_cents for ln in plan.lines_of("buy")) == 10000


# --- data guard, invariants ---------------------------------------------------
def test_stale_warning_above_limit():
    assets = [asset(1, "A", "fii", stale=True), asset(2, "B", "fii", stale=True), asset(3, "C", "fii")]
    plan = allocate(assets, {"fii": 10000}, 5000, cfg())
    assert plan.stale_warning and plan.stale_assets == ("A", "B")
    assert plan.lines_of("buy")                       # result is still produced


def test_no_stale_warning_within_limit():
    plan = allocate([asset(1, "A", "fii", stale=True)] + [asset(i, f"X{i}", "fii") for i in range(2, 9)],
                    {"fii": 10000}, 5000, cfg())
    assert not plan.stale_warning                     # 1 of 8 = 12.5% <= 30%


@pytest.mark.parametrize("contribution", [1, 99, 1000, 12345, 200000, 987654321])
def test_never_sells_and_never_exceeds_contribution(contribution):
    assets = [asset(1, "AAA3", "stock", 900000, price=3210), asset(2, "BBB4", "stock", 100, price=777, score=6.5),
              asset(3, "FIIA11", "fii", 50000, price=9990, score=7.7), asset(4, "CDB", "fixed_income", 40000),
              asset(5, "NEW11", "fii", price=1050, score=5.5, position=False)]
    plan = allocate(assets, TARGETS, contribution, cfg(max_pct_per_asset=25.0, max_pct_of_class=60.0))
    assert all(ln.amount_cents >= 0 and (ln.units is None or ln.units >= 0) for ln in plan.lines)
    assert plan.total_cents == contribution
    assert sum(ln.amount_cents for ln in plan.lines_of("buy") + plan.lines_of("class_value")) <= contribution


def test_overweight_asset_gets_nothing_not_a_sale():
    plan = allocate([asset(1, "BIG3", "stock", 900000, price=1000), asset(2, "OK3", "stock", 1000, price=1000)],
                    {"stock": 10000}, 10000, cfg(max_pct_per_asset=50.0))
    assert all(ln.label != "BIG3" for ln in plan.lines_of("buy"))


def test_determinism():
    assets = [asset(1, "A", "fii", 5000, price=3333, score=7.1), asset(2, "B", "fii", 0, price=2777,
                                                                       score=7.1, position=False),
              asset(3, "C", "stock", 100, price=1999, score=6.2)]
    assert allocate(assets, TARGETS, 77777, cfg()) == allocate(list(reversed(assets)), TARGETS, 77777, cfg())


# --- DB: candidates, migration, CLI, history -----------------------------------
def make_db(tmp_path):
    return db.connect(tmp_path / "a.db")


def add_asset(conn, ticker, cls, qty=None, price=None, score=None, coverage=0.9, candidate=False, name=None,
              alerts=(), invested=None, sector=None):
    aid = db.upsert_asset(conn, ticker, name or ticker or "x", cls, sector)
    if candidate:
        db.set_candidate(conn, aid, True)
    if qty is not None:
        db.upsert_position(conn, aid, qty, price or 100, "2026-11-30", invested_amount=invested)
    if price is not None and cls != "fixed_income":
        conn.execute("INSERT INTO prices VALUES (?, ?, ?, 'test', 'now')", (aid, date.today().isoformat(), price))
    if score is not None:
        run = conn.execute("INSERT INTO analysis_runs (run_at, config_hash) VALUES ('now', 'h')").lastrowid
        sid = conn.execute("INSERT INTO analysis_scores (run_id, asset_id, analyst, total_score, coverage, status) "
                           "VALUES (?, ?, 'x', ?, ?, 'rated')", (run, aid, score, coverage)).lastrowid
        for code in alerts:
            conn.execute("INSERT INTO analysis_alerts (score_id, code, message) VALUES (?, ?, 'm')", (sid, code))
    conn.commit()
    return aid


def seed(conn):
    add_asset(conn, "AAAA3", "stock", 100, 3000, score=8)
    add_asset(conn, "FIIX11", "fii", 40, 9000, score=7)
    add_asset(conn, None, "fixed_income", 1, 100000, score=7, name="CDB Banco X", invested=100000)
    add_asset(conn, "NEWW11", "fii", price=5000, score=6.5, candidate=True)       # candidate, no position
    db.set_targets(conn, {"stock": 4000, "fii": 4000, "fixed_income": 2000, "fund": 0})


def test_candidate_without_position_is_included(tmp_path):
    conn = make_db(tmp_path)
    seed(conn)
    plan = allocation.run(conn, 10_000_00, allocation.parse_config(CFG_TEXT), date.today())
    assert "NEWW11" in [d.asset.label for d in plan.decisions if not d.asset.has_position]
    assert "NEWW11" in [ln.label for ln in plan.lines_of("buy")]


def test_assets_without_position_or_flag_are_ignored(tmp_path):
    conn = make_db(tmp_path)
    seed(conn)
    add_asset(conn, "OTHR3", "stock", score=9)
    labels = [a.label for a in allocation.load_assets(conn, date.today(), 7)]
    assert "OTHR3" not in labels


def test_valuation_uses_last_close_and_flags_fixed_income(tmp_path):
    conn = make_db(tmp_path)
    seed(conn)
    got = {a.label: a for a in allocation.load_assets(conn, date.today(), 7)}
    assert got["AAAA3"].value_cents == 100 * 3000 and not got["AAAA3"].approx
    assert got["CDB Banco X"].value_cents == 100000 and got["CDB Banco X"].approx


def test_migration_adds_column_and_keeps_data(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript("""CREATE TABLE assets (id INTEGER PRIMARY KEY, ticker TEXT UNIQUE, name TEXT NOT NULL,
        asset_class TEXT NOT NULL, sector TEXT, cnpj TEXT, cvm_code TEXT);
        INSERT INTO assets (ticker, name, asset_class) VALUES ('OLD3', 'Old', 'stock');""")
    old.commit()
    old.close()
    conn = db.connect(path)
    row = conn.execute("SELECT ticker, is_candidate FROM assets").fetchone()
    assert (row["ticker"], row["is_candidate"]) == ("OLD3", 0)


@pytest.fixture
def cli_db(tmp_path, monkeypatch):
    path = tmp_path / "c.db"
    conn = db.connect(path)
    seed(conn)
    conn.close()
    cfg_file = tmp_path / "allocation.toml"
    cfg_file.write_text(CFG_TEXT, encoding="utf-8")
    monkeypatch.setattr(allocation, "CONFIG_FILE", cfg_file)
    return path


def run_cli(db_path, *argv, capsys):
    code = cli.main(["--db", str(db_path), *argv])
    return code, capsys.readouterr().out


def test_cli_aporte_explain_and_history(cli_db, capsys):
    code, out = run_cli(cli_db, "aporte", "1.000,00", "--explain", capsys=capsys)
    assert code == 0
    for text in ("Orçamento por classe", "Lacunas por classe", "Elegibilidade dos ativos", "valor para a classe",
                 "NEWW11", "R$ 1.000,00", "gravada"):
        assert text in out
    run_cli(cli_db, "aporte", "1000", capsys=capsys)
    conn = db.connect(cli_db)
    assert conn.execute("SELECT COUNT(*) FROM recommendations").fetchone()[0] == 2     # history kept
    rec = conn.execute("SELECT * FROM recommendations ORDER BY id").fetchone()
    assert rec["contribution_cents"] == 100000 and len(rec["config_hash"]) == 64
    lines = conn.execute("SELECT * FROM recommendation_lines WHERE recommendation_id = ?", (rec["id"],)).fetchall()
    assert sum(r["amount_cents"] for r in lines) == 100000 and all(r["reasons"].startswith("[") for r in lines)


def test_cli_aporte_output_is_deterministic(cli_db, capsys):
    _, first = run_cli(cli_db, "aporte", "1.234,56", "--explain", capsys=capsys)
    _, second = run_cli(cli_db, "aporte", "1.234,56", "--explain", capsys=capsys)
    assert first.rsplit("\n", 2)[0] == second.rsplit("\n", 2)[0]


def test_cli_aporte_rejects_bad_value(cli_db, capsys):
    code = cli.main(["--db", str(cli_db), "aporte", "mil"])
    assert code == 1 and "valor inválido" in capsys.readouterr().err


def test_cli_aporte_stale_warning_is_prefixed(cli_db, capsys):
    conn = db.connect(cli_db)
    conn.execute("UPDATE prices SET date = '2020-01-01'")
    conn.commit()
    conn.close()
    code, out = run_cli(cli_db, "aporte", "500,00", capsys=capsys)
    assert code == 0 and out.startswith("!!! ATENÇÃO") and "desatualizado: AAAA3" in out
    assert "Compras recomendadas" in out                 # result still shown


def test_cli_candidate_add_remove(cli_db, capsys):
    assert run_cli(cli_db, "candidate", "add", "AAAA3", capsys=capsys)[0] == 0
    assert run_cli(cli_db, "candidate", "add", "ZZZZ11", capsys=capsys)[0] == 1          # unknown: needs --class
    assert run_cli(cli_db, "candidate", "add", "ZZZZ11", "--class", "fii", capsys=capsys)[0] == 0
    conn = db.connect(cli_db)
    assert conn.execute("SELECT is_candidate FROM assets WHERE ticker = 'ZZZZ11'").fetchone()[0] == 1
    conn.close()
    code, out = run_cli(cli_db, "candidate", "remove", "ZZZZ11", capsys=capsys)
    assert code == 0 and "não é mais candidato" in out
    assert run_cli(cli_db, "candidate", "remove", "NOPE3", capsys=capsys)[0] == 1
