"""Small shared result type for service actions."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Outcome:
    """Result of an action: ok flag plus the pt-BR message to show (without the 'Erro:' prefix)."""
    ok: bool
    message: str
