---
name: write-extractor
description: Write a new deterministic indicator extractor (one per manager/layout) for PDFs in data/processed. Use when a document gets extraction_failed with "nenhum extrator" or a new manager's reports arrive.
---

# Writing an extractor

Rules (CLAUDE.md): no AI/LLM, no news. Regex / table parsing only. Every number carries page + snippet.

## 1. Inspect the PDF cheaply
- List `data/processed/<TICKER>/*.pdf` first. Read at most ONE report fully.
- Dump page texts to the scratchpad, never to the console:
  `pymupdf.open(p)`; write `=====PAGE n=====` + `page.get_text()` per page to a file.
- Per-page survey: `len(text)`, `len(page.find_tables().tables)`, first 70 chars.
- `grep -n -i` the dump for the target indicators (vacância, inadimplência, alavancagem,
  WAULT/WALE, "valor patrimonial", "rendimento", número de imóveis) and read only those pages.
- Compare other months only on those pages. Values drawn as charts/images are NOT text: leave null.

## 2. Interface (`src/carteira/extractors/`)
- `base.py`: `IndicatorResult(name, value, unit, source_page, source_snippet)`,
  `PdfPages` (1-based page texts), `find_value(pdf, name, unit, regex)` (group 1 = pt-BR number),
  `FII_INDICATORS` (name -> unit), `LayoutNotRecognized`.
- New file `<manager>.py` with a class: `name`, `managers`, `tickers`,
  `matches(document)` (manager or ticker; document has `manager`, `ticker`) and
  `extract(pdf)` returning ONE result per name in `FII_INDICATORS`.
- Raise `LayoutNotRecognized` when nothing is found (status becomes `extraction_failed`).
- Register it in `REGISTRY` in `extractors/__init__.py`. See `zagros.py` as the model.
- The inbox only reads 2 pages, so `documents.manager` may be NULL: match by `tickers` too.

## 3. Null rule
Not clearly found -> `IndicatorResult(name, None, unit, None, None)`. Never infer, estimate,
or compute from other numbers. No partial matches: anchor the regex on the label.

## 4. Fixture rule
- Save ONLY the relevant pages' text to `tests/fixtures/<manager>_<ticker>_<YYYY-MM>.txt`
  in the `=====PAGE n=====` format (keep real page numbers). Never commit PDFs.
- One fixture per month available; parametrize tests over them (`ZAGROS_MONTHS` in
  `tests/test_extractors.py`): expected value + page, snippet, and null for unpublished ones.
- Add a registry-match test and an unrecognized-layout test.

## Checklist
- [ ] Surveyed PDF; list of indicators found vs. not published
- [ ] Extractor + registered; units from `FII_INDICATORS`
- [ ] Fixtures for every month; tests pass (`.venv\Scripts\python -m pytest -q`)
- [ ] `carteira extract` then `carteira indicators <TICKER>` shows page + snippet for each value
- [ ] Nothing guessed; unpublished indicators are null
