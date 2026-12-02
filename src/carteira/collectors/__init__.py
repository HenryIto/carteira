"""Data collectors run by `carteira update`. Each one isolates its own failures."""

from __future__ import annotations

import sqlite3
from typing import Callable

from .. import messages
from . import cvm, distributions, prices, rates, treasury, universe
from .common import CollectorResult, load_sources

COLLECTORS: dict[str, Callable[..., CollectorResult]] = {
    "prices": prices.collect,
    "distributions": distributions.collect,
    "treasury": treasury.collect,
    "rates": rates.collect,
    "universe": universe.collect,          # before cvm: it can fill missing CNPJ / CVM codes
    "cvm": cvm.collect,
}


def run(conn: sqlite3.Connection, only: str | None = None,
        sources: dict | None = None) -> list[CollectorResult]:
    """Run the selected collectors; one failing never stops the others."""
    sources = load_sources() if sources is None else sources
    results = []
    for name, collect in COLLECTORS.items():
        if only and name != only:
            continue
        try:
            results.append(collect(conn, sources))
        except Exception as exc:  # last-resort guard: never crash the whole run
            results.append(CollectorResult(name, failures=[
                messages.UPDATE_UNEXPECTED_ERROR.format(detail=exc)]))
    return results
