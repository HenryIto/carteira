"""Extractor interface: deterministic (regex / table parsing) indicator extraction from PDFs."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Protocol

import pymupdf

PAGE_MARKER = re.compile(r"^=====PAGE (\d+)=====$", re.MULTILINE)
SNIPPET_MAX = 90

# Indicators looked for in a FII report. Each extractor returns one result per name.
FII_INDICATORS = {
    "vacancy_financial": "%",
    "vacancy_physical": "%",
    "delinquency": "%",
    "dividend_per_share": "BRL",
    "nav_per_share": "BRL",
    "property_count": "count",
    "leverage": "%",
    "wale_years": "years",
}


class LayoutNotRecognized(Exception):
    """The PDF is not in the layout this extractor knows."""


@dataclass(frozen=True)
class IndicatorResult:
    name: str
    value: float | None          # None: looked for and not clearly found
    unit: str
    source_page: int | None      # 1-based; None only when value is None
    source_snippet: str | None


class PdfPages:
    """Page texts of a PDF (page numbers are 1-based). Extractors never touch pymupdf directly."""

    def __init__(self, texts: dict[int, str]):
        self._texts = texts

    @classmethod
    def from_path(cls, path: Path) -> "PdfPages":
        with pymupdf.open(path) as doc:
            return cls({i + 1: page.get_text() for i, page in enumerate(doc)})

    @classmethod
    def from_marked_text(cls, text: str) -> "PdfPages":
        """Parse '=====PAGE n=====' sections (the format of tests/fixtures/*.txt)."""
        parts = PAGE_MARKER.split(text)
        return cls({int(n): body.strip("\n") for n, body in zip(parts[1::2], parts[2::2])})

    def pages(self) -> Iterator[tuple[int, str]]:
        return iter(sorted(self._texts.items()))


class Extractor(Protocol):
    name: str

    def matches(self, document) -> bool:
        """document: row of documents joined with assets.ticker (keys: manager, ticker)."""

    def extract(self, pdf: PdfPages) -> list[IndicatorResult]:
        """One result per target indicator; raise LayoutNotRecognized if nothing is found."""


def parse_br_number(text: str) -> float:
    """'1.234,56' -> 1234.56."""
    return float(text.replace(".", "").replace(",", "."))


def snippet_of(match: re.Match) -> str:
    text = re.sub(r"\s+", " ", match.group(0)).strip()
    return text if len(text) <= SNIPPET_MAX else text[:SNIPPET_MAX - 1] + "…"


def find_value(pdf: PdfPages, name: str, unit: str, pattern: str) -> IndicatorResult:
    """First page where `pattern` matches; group 1 is the number (pt-BR format).
    No match -> value None. Never guesses."""
    regex = re.compile(pattern, re.IGNORECASE)
    for number, text in pdf.pages():
        m = regex.search(text)
        if m:
            return IndicatorResult(name, parse_br_number(m.group(1)), unit, number, snippet_of(m))
    return IndicatorResult(name, None, unit, None, None)
