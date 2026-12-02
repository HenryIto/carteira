"""Zagros Capital management report (GGRC11). Layout checked against the 2025-05 report."""

from __future__ import annotations

from .base import FII_INDICATORS, IndicatorResult, LayoutNotRecognized, PdfPages, find_value

NUM = r"(\d{1,3}(?:\.\d{3})*(?:,\d+)?)"

# name -> regex (group 1 = number). The fund fact sheet is on pages 3-4.
PATTERNS = {
    "dividend_per_share": rf"DIVIDENDO\s+[A-ZÇ]{{3}}/\d{{2}}\s*R\$\s*{NUM}",
    "nav_per_share": rf"VALOR PATRIMONIAL DA COTA\s*R\$\s*{NUM}",
    "property_count": r"(\d+)\s+\+?[\d.,]+\s*mil\s*m2\s+ativos imobili[áa]rios",
    "wale_years": rf"WAULT\d?\s+{NUM}\s*anos",
}
# Not published as numbers in this layout (2025-05): stored as null, never guessed.
# vacancy_financial, vacancy_physical, delinquency, leverage


class ZagrosExtractor:
    name = "zagros"
    managers = ("Zagros Capital",)
    tickers = ("GGRC11",)

    def matches(self, document) -> bool:
        return document["manager"] in self.managers or document["ticker"] in self.tickers

    def extract(self, pdf: PdfPages) -> list[IndicatorResult]:
        results = [find_value(pdf, name, unit, PATTERNS[name]) if name in PATTERNS
                   else IndicatorResult(name, None, unit, None, None)
                   for name, unit in FII_INDICATORS.items()]
        if all(r.value is None for r in results):
            raise LayoutNotRecognized(self.name)
        return results
