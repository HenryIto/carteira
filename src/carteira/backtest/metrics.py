"""Backtest metrics. Pure functions, no DB access, no randomness."""

from __future__ import annotations

from statistics import median


def average_ranks(values: list[float]) -> list[float]:
    """1-based ranks; ties get the average of the ranks they span."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def spearman(xs: list[float], ys: list[float]) -> float | None:
    """Pearson correlation of the average ranks; None with fewer than 3 pairs or no variation."""
    if len(xs) != len(ys) or len(xs) < 3:
        return None
    rx, ry = average_ranks(xs), average_ranks(ys)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = sum((a - mx) ** 2 for a in rx)
    vy = sum((b - my) ** 2 for b in ry)
    if vx == 0 or vy == 0:
        return None
    return cov / (vx * vy) ** 0.5


def thirds(rows: list[tuple[str, float, float]]) -> tuple[float, float] | None:
    """(mean return of the top third, of the bottom third) by score. rows = (label, score, return).

    Each third has n // 3 assets; ties in score are broken by label (deterministic). None if n < 3.
    """
    if len(rows) < 3:
        return None
    k = len(rows) // 3
    ranked = sorted(rows, key=lambda r: (-r[1], r[0]))
    top, bottom = ranked[:k], ranked[-k:]
    return sum(r[2] for r in top) / k, sum(r[2] for r in bottom) / k


def summarize(values: list[float]) -> dict | None:
    if not values:
        return None
    return {"mean": sum(values) / len(values), "median": median(values),
            "positive_share": sum(1 for v in values if v > 0) / len(values), "n": len(values)}


def max_drawdown(index: list[float]) -> float:
    """Largest peak-to-trough fall of a value index, as a negative fraction (0 if it never falls)."""
    peak, worst = float("-inf"), 0.0
    for v in index:
        peak = max(peak, v)
        if peak > 0:
            worst = min(worst, v / peak - 1)
    return worst


def irr(cashflows: list[float], tolerance: float = 1e-10) -> float | None:
    """Per-period internal rate of return (bisection). cashflows[t] at the end of period t."""
    def npv(rate: float) -> float:
        return sum(cf / (1 + rate) ** t for t, cf in enumerate(cashflows))

    lo, hi = -0.99, 1.0
    f_lo, f_hi = npv(lo), npv(hi)
    if f_lo == 0:
        return lo
    if f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        f_mid = npv(mid)
        if abs(f_mid) < tolerance or hi - lo < tolerance:
            return mid
        if f_lo * f_mid < 0:
            hi = mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2


def annualize_monthly(rate: float | None) -> float | None:
    return None if rate is None else (1 + rate) ** 12 - 1
