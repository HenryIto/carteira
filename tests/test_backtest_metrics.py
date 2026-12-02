"""Backtest 10B: metrics on hand-computed examples, total return, CDI, simulation, period split."""

from datetime import date

import pytest

from carteira import allocation, db
from carteira.analysis.runner import ScoreOutcome
from carteira.analysis.scoring import AssetScore
from carteira.backtest import engine, metrics, returns, scores

D = date.fromisoformat


# --- pure metrics ---------------------------------------------------------------------
def test_average_ranks_with_ties():
    assert metrics.average_ranks([10, 20, 20, 30]) == [1, 2.5, 2.5, 4]


@pytest.mark.parametrize("xs,ys,expected", [
    ([1, 2, 3, 4], [10, 20, 30, 40], 1.0),
    ([1, 2, 3, 4], [40, 30, 20, 10], -1.0),
    ([1, 2, 3, 4], [1, 3, 2, 4], 0.8),             # 1 - 6*(0+1+1+0) / (4*(16-1))
    ([1, 2, 2, 3], [1, 2, 3, 4], 0.9486832980505138),   # ties: Pearson of average ranks
])
def test_spearman(xs, ys, expected):
    assert metrics.spearman(xs, ys) == pytest.approx(expected)


def test_spearman_needs_three_points_and_variation():
    assert metrics.spearman([1, 2], [1, 2]) is None
    assert metrics.spearman([5, 5, 5], [1, 2, 3]) is None


def test_thirds_hand_example():
    rows = [("A", 9, 0.10), ("B", 8, 0.20), ("C", 7, 0.0), ("D", 6, 0.05), ("E", 5, -0.10), ("F", 4, -0.20)]
    top, bottom = metrics.thirds(rows)
    assert top == pytest.approx(0.15) and bottom == pytest.approx(-0.15)
    # 4 assets -> thirds of 1; tie in score broken by label
    top, bottom = metrics.thirds([("B", 5, 0.3), ("A", 5, 0.1), ("C", 1, -0.4), ("D", 2, 0.0)])
    assert top == pytest.approx(0.1) and bottom == pytest.approx(-0.4)
    assert metrics.thirds([("A", 1, 0.1), ("B", 2, 0.2)]) is None


def test_summarize():
    s = metrics.summarize([0.5, -0.1, 0.2])
    assert s == {"mean": pytest.approx(0.2), "median": 0.2, "positive_share": pytest.approx(2 / 3), "n": 3}
    assert metrics.summarize([]) is None


def test_max_drawdown():
    assert metrics.max_drawdown([1, 1.2, 0.9, 1.3, 1.04]) == pytest.approx(-0.25)
    assert metrics.max_drawdown([1, 1.1, 1.2]) == 0


def test_irr_and_annualization():
    # -100 at t0, -100 at t1, +210 at t2  ->  x^2 + x - 2.1 = 0, x = 1 + r
    r = metrics.irr([-100, -100, 210])
    assert r == pytest.approx((-1 + 9.4 ** 0.5) / 2 - 1, abs=1e-8)
    assert metrics.irr([-100, 100]) == pytest.approx(0, abs=1e-8)
    assert metrics.annualize_monthly(0.01) == pytest.approx(1.01 ** 12 - 1)


# --- periods ---------------------------------------------------------------------------
def test_split_periods_and_forward_windows_do_not_cross():
    dates = scores.month_ends("2024-01", "2025-06")
    split = engine.split_periods(dates, "2025-01")
    assert split["calibration"][0] == D("2024-01-31") and split["calibration"][-1] == D("2024-12-31")
    assert split["test"][0] == D("2025-01-31") and split["test"][-1] == D("2025-06-30")
    assert engine.forward_dates(split["calibration"], 6) == scores.month_ends("2024-01", "2024-06")
    assert engine.forward_dates(split["calibration"], 12) == []        # would end in the test period
    assert engine.forward_dates(split["test"], 6) == []
    assert engine.forward_dates(split["test"], 3) == scores.month_ends("2025-01", "2025-03")


# --- total return with distributions, CDI ----------------------------------------------
@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "r.db")
    yield c
    c.close()


def _price(conn, aid, day, cents):
    conn.execute("INSERT INTO prices VALUES (?, ?, ?, 'test', 't')", (aid, day, cents))


def test_total_return_includes_fii_cvm_and_stock_provider_distributions(conn):
    with conn:
        fii = db.upsert_asset(conn, "FIIX11", "F", "fii", "Logistica")
        stock = db.upsert_asset(conn, "ACAO3", "A", "stock", "Energia")
        bare = db.upsert_asset(conn, "NADA3", "N", "stock", "Energia")
        for aid in (fii, stock, bare):
            _price(conn, aid, "2024-01-31", 10_000)
            _price(conn, aid, "2024-02-29", 10_000)
            _price(conn, aid, "2024-03-28", 9_900)          # last business day: 28/03 is within max age
        conn.execute("INSERT INTO fii_monthly (asset_id, reference_date, dividend_per_share_cents, source, "
                     "fetched_at, source_file, source_rows) VALUES (?, '2024-02-01', 100, 'cvm', 'x', 'f', '1')", (fii,))
        conn.execute("INSERT INTO distributions VALUES (?, '2024-03-15', 50.5, 'yfinance', 'x')", (stock,))
        conn.execute("INSERT INTO distributions VALUES (?, '2024-02-15', 999, 'yfinance', 'x')", (fii,))  # ignored: CVM wins
    assets = conn.execute("SELECT * FROM assets ORDER BY id").fetchall()
    book = returns.PriceBook(conn, [fii, stock, bare], 7)
    dist = returns.load_distributions(conn, assets)
    assert dist.method == {fii: "cvm", stock: "provider", bare: "none"}
    # FII: (10000 + 100) / 10000 * (9900 + 0) / 10000 - 1
    assert returns.total_return(book, dist, fii, D("2024-01-31"), 2) == pytest.approx(1.01 * 0.99 - 1)
    # stock: (10000 + 0) / 10000 * (9900 + 50.5) / 10000 - 1
    assert returns.total_return(book, dist, stock, D("2024-01-31"), 2) == pytest.approx(0.99505 - 1)
    assert returns.total_return(book, dist, bare, D("2024-01-31"), 2) == pytest.approx(-0.01)
    assert returns.total_return(book, dist, bare, D("2024-01-31"), 3) is None       # no April close
    assert returns.provider_vs_cvm(conn, fii, D("2024-01-31"), D("2024-03-31")) == (100.0, 999.0)


def test_price_book_respects_max_age(conn):
    with conn:
        aid = db.upsert_asset(conn, "ACAO3", "A", "stock", None)
        _price(conn, aid, "2024-01-10", 1000)
    book = returns.PriceBook(conn, [aid], 7)
    assert book.close(aid, D("2024-01-17")) == ("2024-01-10", 1000)
    assert book.close(aid, D("2024-01-18")) is None                   # 8 days old: not trading
    assert book.last(aid, D("2024-06-30")) == ("2024-01-10", 1000)
    assert book.close(aid, D("2024-01-09")) is None


def test_cdi_factor(conn):
    with conn:
        for day in ("2024-01-02", "2024-01-03", "2024-01-04"):
            conn.execute("INSERT INTO rates VALUES ('cdi', ?, 10.0, 'test', 't')", (day,))
    cdi = returns.CdiCurve(conn)
    assert cdi.factor(D("2024-01-02"), D("2024-01-04")) == pytest.approx(1.1 ** (2 / 252))
    assert cdi.factor(D("2024-01-05"), D("2024-01-31")) == 1.0


# --- simulation ------------------------------------------------------------------------
CFG = allocation.parse_config("""
[eligibility]
min_score = 0
min_coverage = 0
blocking_alerts = []
[split]
score_exponent = 1.0
max_pct_per_asset = 100
max_pct_of_class = 100
[orders]
min_order_cents = 0
[fallback]
mode = "reserve"
[data_guard]
max_stale_pct = 100
""")


def test_simulation_hand_example(conn):
    """One FII at R$ 100, R$ 1,00/cota of CVM income per month, 100% FII target, no CDI data.

    31/01: buy 10 (R$ 1.000).  29/02: +R$ 10 income; buy 10 more, R$ 10 leftover; 20 cotas.
    31/03: +R$ 20 income, close R$ 90 -> 20*90 + 10 + 20 = R$ 1.830 for R$ 2.000 invested.
    """
    with conn:
        aid = db.upsert_asset(conn, "FIIX11", "F", "fii", "Logistica")
        for day, cents in (("2024-01-31", 10_000), ("2024-02-29", 10_000), ("2024-03-29", 9_000)):
            _price(conn, aid, day, cents)
        for ref in ("2024-02-01", "2024-03-01"):
            conn.execute("INSERT INTO fii_monthly (asset_id, reference_date, dividend_per_share_cents, source, "
                         "fetched_at, source_file, source_rows) VALUES (?, ?, 100, 'cvm', 'x', 'f', '1')", (aid, ref))
    assets = conn.execute("SELECT * FROM assets").fetchall()
    dates = [D("2024-01-31"), D("2024-02-29"), D("2024-03-31")]
    rated = ScoreOutcome("rated", "brick", AssetScore(8.0, 1.0, "rated", []), ())
    hist = scores.ScoreHistory(dates, assets, {d: {aid: rated} for d in dates})
    book = returns.PriceBook(conn, [aid], 7)
    dist = returns.load_distributions(conn, assets)
    cdi = returns.CdiCurve(conn)
    out = engine.simulate("model", dates, hist, book, dist, cdi, {"fii": 10000}, CFG, 100_000, 7)
    assert out["invested_cents"] == 200_000 and out["final_cents"] == 183_000
    assert out["total_return"] == pytest.approx(-0.085)
    assert out["max_drawdown"] == pytest.approx(183_000 / 201_000 - 1)     # index: 1, 1.01, 1.01*183/201
    assert out["annualized"] == pytest.approx(metrics.annualize_monthly(metrics.irr([-100_000, -100_000, 183_000])))
    cdi_only = engine.simulate("cdi", dates, hist, book, dist, cdi, {"fii": 10000}, CFG, 100_000, 7)
    assert cdi_only["final_cents"] == 200_000 and cdi_only["max_drawdown"] == 0     # no CDI rows: 0%
    assert engine.simulate("model", dates[:1], hist, book, dist, cdi, {"fii": 10000}, CFG, 100_000, 7) is None


def test_equal_strategies_ignore_score_weights(conn):
    """Two FIIs at the same price, scores 9 and 3: the model splits 3:1, (i) and (ii) split equally."""
    with conn:
        a = db.upsert_asset(conn, "AAAA11", "A", "fii", "Logistica")
        b = db.upsert_asset(conn, "BBBB11", "B", "fii", "Logistica")
        for aid in (a, b):
            _price(conn, aid, "2024-01-31", 1_000)
            _price(conn, aid, "2024-02-29", 1_000)
    assets = conn.execute("SELECT * FROM assets").fetchall()
    dates = [D("2024-01-31"), D("2024-02-29")]

    def outcome(score):
        return ScoreOutcome("rated", "brick", AssetScore(score, 1.0, "rated", []), ())
    hist = scores.ScoreHistory(dates, assets, {d: {a: outcome(9.0), b: outcome(3.0)} for d in dates})
    book, cdi = returns.PriceBook(conn, [a, b], 7), returns.CdiCurve(conn)
    dist = returns.load_distributions(conn, assets)
    for strategy, expected in (("model", {a: 75, b: 25}), ("equal_eligible", {a: 50, b: 50}),
                               ("equal_all", {a: 50, b: 50})):
        assets_now = engine._sim_assets(strategy, dates[0], hist, book, {}, 0.0, 7)
        cfg = CFG if strategy == "model" else allocation.AllocConfig(**{**CFG.__dict__, "score_exponent": 0})
        plan = allocation.allocate(assets_now, {"fii": 10000}, 100_000, cfg)
        assert {ln.asset_id: ln.units for ln in plan.lines_of("buy")} == expected, strategy
