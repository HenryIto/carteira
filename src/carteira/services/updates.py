"""Market/CVM data update: runs the real collectors (same as `carteira update`), one source at a time."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Callable

from .. import collectors, messages


@dataclass(frozen=True)
class SourceResult:
    name: str                            # collector key (prices, treasury, rates, cvm, ...)
    added: int
    failures: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.failures


@dataclass(frozen=True)
class UpdateOutcome:
    results: tuple[SourceResult, ...] = ()
    fatal: str | None = None             # nothing ran (e.g. config/sources.toml unreadable)

    @property
    def failure_count(self) -> int:
        return sum(len(r.failures) for r in self.results) + (1 if self.fatal else 0)

    @property
    def ok(self) -> bool:
        return self.failure_count == 0


def sources() -> list[str]:
    """Collector keys, in run order."""
    return list(collectors.COLLECTORS)


def run_update(conn: sqlite3.Connection, only: str | None = None,
               progress: Callable[[str, int, int], None] | None = None,
               source_config: dict | None = None) -> UpdateOutcome:
    """Run every collector (or only one). `progress(name, index, total)` is called before each one.

    One failing collector never stops the others (see `collectors.run`).
    """
    names = [only] if only else sources()
    if only and only not in collectors.COLLECTORS:
        return UpdateOutcome(fatal=messages.UI_UPDATE_UNKNOWN_SOURCE.format(name=only))
    if source_config is None:
        try:
            source_config = collectors.load_sources()
        except Exception as exc:  # missing or malformed config/sources.toml
            return UpdateOutcome(fatal=messages.UPDATE_UNEXPECTED_ERROR.format(detail=exc))
    results = []
    for i, name in enumerate(names):
        if progress:
            progress(name, i, len(names))
        for r in collectors.run(conn, only=name, sources=source_config):
            results.append(SourceResult(r.name, r.added, tuple(r.failures), tuple(r.warnings)))
    return UpdateOutcome(tuple(results))
