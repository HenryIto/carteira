"""Derived metrics (P/VP, 12m dividend yield, CDI 12m, dividend slope). Pure functions."""

from __future__ import annotations

from datetime import date, timedelta


def month_index(month: str) -> int:
    """'YYYY-MM' -> months since year 0 (consecutive months differ by 1)."""
    year, mon = month.split("-")
    return int(year) * 12 + int(mon) - 1


def month_end(month: str) -> date:
    year, mon = (int(p) for p in month.split("-"))
    nxt = date(year + (mon == 12), mon % 12 + 1, 1)
    return nxt - timedelta(days=1)


def pvp(close_cents: int, nav_per_share: float) -> float | None:
    """Last close / net asset value per share."""
    if nav_per_share is None or nav_per_share <= 0:
        return None
    return (close_cents / 100) / nav_per_share


def last_months(series: dict[str, float], months: int) -> dict[str, float]:
    """Entries within `months` calendar months ending at the latest month of the series."""
    if not series:
        return {}
    last = max(month_index(m) for m in series)
    return {m: v for m, v in series.items() if last - months < month_index(m) <= last}


def dy_12m(dividends: dict[str, float], close_cents: int, months: int = 12) -> float | None:
    """Sum of the last `months` monthly dividends / last close (fraction). All months required."""
    window = last_months(dividends, months)
    if len(window) < months or close_cents <= 0:
        return None
    return sum(window.values()) / (close_cents / 100)


def cdi_12m(observations: list[tuple[str, float]], min_observations: int) -> float | None:
    """12-month accumulated CDI (fraction) from daily '% a.a.' observations.

    Each business-day observation r compounds as (1 + r/100) ** (1/252).
    Uses the observations in the 365 days up to the latest one.
    """
    if not observations:
        return None
    last = date.fromisoformat(max(d for d, _ in observations))
    start = last - timedelta(days=365)
    window = [v for d, v in observations if start < date.fromisoformat(d) <= last]
    if len(window) < min_observations:
        return None
    acc = 1.0
    for rate in window:
        acc *= (1 + rate / 100) ** (1 / 252)
    return acc - 1


def dy_vs_cdi(dy: float | None, cdi: float | None) -> float | None:
    if dy is None or cdi is None or cdi <= 0:
        return None
    return dy / cdi


def dividend_slope(dividends: dict[str, float], months: int = 6, min_points: int = 4) -> float | None:
    """Least-squares slope of the dividend over the window, as % of the mean dividend per month."""
    window = last_months(dividends, months)
    if len(window) < min_points:
        return None
    xs = [month_index(m) for m in window]
    ys = list(window.values())
    mean_x, mean_y = sum(xs) / len(xs), sum(ys) / len(ys)
    if mean_y <= 0:
        return None
    den = sum((x - mean_x) ** 2 for x in xs)
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / den
    return slope / mean_y * 100


def trailing_run(series: dict[str, float], rising: bool) -> int:
    """Consecutive calendar-month steps at the end of the series that strictly rise (or fall)."""
    months = sorted(series, key=month_index)
    run = 0
    for prev, cur in zip(reversed(months[:-1]), reversed(months[1:])):
        step_ok = month_index(cur) - month_index(prev) == 1
        moved = series[cur] > series[prev] if rising else series[cur] < series[prev]
        if not (step_ok and moved):
            break
        run += 1
    return run
