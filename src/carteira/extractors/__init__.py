"""Indicator extractors and their registry."""

from __future__ import annotations

from .base import FII_INDICATORS, Extractor, IndicatorResult, LayoutNotRecognized, PdfPages
from .zagros import ZagrosExtractor

# Add new extractors here (see .claude/skills/write-extractor).
REGISTRY: list[Extractor] = [ZagrosExtractor()]


def find_extractor(document) -> Extractor | None:
    """First registered extractor whose matches() accepts the document."""
    return next((e for e in REGISTRY if e.matches(document)), None)


__all__ = ["FII_INDICATORS", "Extractor", "IndicatorResult", "LayoutNotRecognized", "PdfPages",
           "REGISTRY", "find_extractor"]
