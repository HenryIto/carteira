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
