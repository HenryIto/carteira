"""Criterion scoring and weighted total with coverage. Pure functions, no DB access."""

from __future__ import annotations

from dataclasses import dataclass, field

HIGHER = "higher_is_better"
LOWER = "lower_is_better"
DIRECTIONS = (HIGHER, LOWER)


@dataclass(frozen=True)
class Criterion:
    name: str
    input: str                    # indicator name or derived metric
    direction: str
    worst: float
    best: float
    weight: float
    non_blocking: bool = False


@dataclass(frozen=True)
class InputValue:
    """A value feeding a criterion, with everything needed to trace it."""
    name: str
    value: float | None
    reference: str | None = None          # YYYY-MM (indicators) or ISO date (prices)
    indicator_id: int | None = None
    source_page: int | None = None
    note: str = ""                        # pt-BR description of the numbers and sources used
    stale: bool = False


@dataclass(frozen=True)
class CriterionResult:
    criterion: Criterion
    value: float | None
    score: float | None
    indicator_id: int | None
    source_page: int | None
    note: str
    stale: bool


@dataclass(frozen=True)
class AssetScore:
    total: float | None
    coverage: float
    status: str                           # 'rated' | 'not_rated'
    criteria: list[CriterionResult] = field(default_factory=list)


def score_criterion(value: float, c: Criterion) -> float:
    """Linear 0-10 between worst (0) and best (10), clamped. Works for both directions."""
    if c.best == c.worst:
        raise ValueError(f"criterion {c.name}: best and worst must differ")
    raw = (value - c.worst) / (c.best - c.worst) * 10
    return min(10.0, max(0.0, raw))


def score_asset(criteria: list[Criterion], inputs: dict[str, InputValue],
                min_coverage: float) -> AssetScore:
    """Weighted average over criteria with valid data; coverage = weight with data / total weight.

    A non-blocking criterion without data leaves the coverage denominator.
    Below min_coverage the asset is 'not_rated' and has no total.
    """
    results: list[CriterionResult] = []
    weight_with_data = 0.0
    weight_counted = 0.0
    weighted_sum = 0.0
    for c in criteria:
        inp = inputs.get(c.input)
        value = inp.value if inp is not None and not inp.stale else None
        score = score_criterion(value, c) if value is not None else None
        results.append(CriterionResult(
            c, value, score,
            inp.indicator_id if inp else None, inp.source_page if inp else None,
            inp.note if inp else "", bool(inp and inp.stale)))
        if score is not None:
            weight_with_data += c.weight
            weight_counted += c.weight
            weighted_sum += score * c.weight
        elif not c.non_blocking:
            weight_counted += c.weight
    coverage = weight_with_data / weight_counted if weight_counted else 0.0
    if weight_with_data == 0 or coverage < min_coverage:
        return AssetScore(None, coverage, "not_rated", results)
    return AssetScore(weighted_sum / weight_with_data, coverage, "rated", results)
