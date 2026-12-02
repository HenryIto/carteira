# carteira — project rules

## Goal
Read asset data, analyze it with local rules, and recommend where to invest each new contribution.
Assets: stocks, REITs/FIIs, fixed income.

## Fixed rules
- Use ONLY fundamentals, management reports and earnings releases.
- NEVER use news, rumors or market sentiment.
- Analysts run 100% locally. No AI/LLM calls, no external APIs in the analysis.
- Every recommendation must show the numbers used and the source of each one.

## Language
- Code, identifiers, comments, commit messages and docs: English.
- Everything user-facing (reports, messages, alerts, CLI output): Brazilian Portuguese (pt-BR).
- All user-facing strings live in one module so they are easy to edit.

## Stack
Python 3.11+, SQLite, pytest.

## Layout
- `src/carteira/` — package code
- `tests/` — pytest tests
- `data/inbox/` — incoming raw files (not versioned)
- `data/processed/` — processed output (not versioned)
- `config/` — local configuration

## UI (local web interface, `carteira ui`)
- Streamlit app in `src/carteira/ui/` (entry `app.py`, one file per page in `ui/views/`).
- Pages call `carteira.services` only: no SQL, no business logic, no calculations in pages.
  CLI commands use the same services, so CLI and UI never diverge.
- Services (`src/carteira/services/`) return plain data (dataclasses); no printing, no Streamlit imports.
- All visible text in `messages.py` (UI section); money via `format_brl`, percent via `format_pct`.
- Colors/styles only in `ui/style.py` (mirrored in `.streamlit/config.toml`, kept in sync by a test).
  Never convey meaning by color alone: add an icon and a label.
- Local only: bind to 127.0.0.1, usage statistics off, no external requests, fonts or CDNs.
- Charts: Streamlit built-ins (Altair) only. Every page gets an AppTest smoke test in `tests/test_ui.py`.

## Ongoing work
- Candidate search (steps 1–2 and 3a done; 3b, 3c, 4 next): read `docs/candidate_search.md` before continuing it.

## Tests
```bash
.venv\Scripts\activate
pytest -q
```
(Without activating: `.venv\Scripts\python -m pytest -q`)

## Workflow
- One step at a time; every step comes with tests.
- Keep command output short (use `-q`, `--tb=short`, `| Select-Object -Last N`).
- Do not scan the whole project unless necessary.
