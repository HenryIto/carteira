"""Zagros Capital management report (GGRC11).

Layouts checked: 2025-05 to 2025-07 (fact sheet label then value) and 2026-07 to 2026-10
(page 3 prints the value first, then the label).
"""

from __future__ import annotations

from .base import FII_INDICATORS, IndicatorResult, LayoutNotRecognized, PdfPages, find_value

NUM = r"(\d{1,3}(?:\.\d{3})*(?:,\d+)?)"

# name -> regexes tried in order (group 1 = number). The fund fact sheet is on pages 3-4.
PATTERNS = {
    "dividend_per_share": (rf"DIVIDENDO\s+[A-ZÇ]{{3}}/\d{{2}}\s*R\$\s*{NUM}",),
    # A footnoted label ("VALOR PATRIMONIAL DA COTA1", 2026-09) refers to an earlier base date: not taken.
    "nav_per_share": (rf"VALOR PATRIMONIAL DA COTA\s*R\$\s*{NUM}",),
    "property_count": (
        r"(\d+)\s+\+?[\d.,]+\s*mil\s*m2\s+ativos imobili[áa]rios",          # 2025: "33 / +605 mil m2 / ativos imobiliários"
        r"(?m)^(\d+)[ \t]*\n[ \t]*ATIVOS IMOBILI[ÁA]RIOS\d?[ \t]*$",        # 2026: "42 / ATIVOS IMOBILIÁRIOS1"
    ),
    "wale_years": (
        rf"WAULT\d?\s+{NUM}\s*anos",                                        # 2025: "WAULT1 / 5,89 anos"
        rf"(?m)^{NUM}(?:[ \t]*anos)?[ \t]*\n[ \t]*WAULT\d?[ \t]*$",          # 2026: "4,47 anos / WAULT2"
    ),
}
# Not published as numbers in these layouts: stored as null, never guessed.
# vacancy_financial, vacancy_physical, delinquency, leverage
# (2026 page 25 has an occupancy chart whose labels are not anchored to "vago"/"vacância": not taken.)


def _first(pdf: PdfPages, name: str, unit: str) -> IndicatorResult:
    for pattern in PATTERNS[name]:
        result = find_value(pdf, name, unit, pattern)
        if result.value is not None:
            return result
    return IndicatorResult(name, None, unit, None, None)


class ZagrosExtractor:
    name = "zagros"
    managers = ("Zagros Capital",)
    tickers = ("GGRC11",)

    def matches(self, document) -> bool:
        return document["manager"] in self.managers or document["ticker"] in self.tickers

    def extract(self, pdf: PdfPages) -> list[IndicatorResult]:
        results = [_first(pdf, name, unit) if name in PATTERNS
                   else IndicatorResult(name, None, unit, None, None)
                   for name, unit in FII_INDICATORS.items()]
        if all(r.value is None for r in results):
            raise LayoutNotRecognized(self.name)
        return results
