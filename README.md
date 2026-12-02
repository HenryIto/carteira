# carteira

Local app that reads asset data (stocks, FIIs, fixed income), analyzes it with local rules and recommends
where to invest each new contribution. It uses only fundamentals, management reports, earnings releases,
prices and public rates — never news or market sentiment. Analysis runs 100% locally. Decision support only,
not investment advice. Project rules: see `CLAUDE.md`.

## Setup

```bat
python -m venv .venv
.venv\Scripts\pip install -e .[dev]
```

## Local web interface

Windows: double-click `carteira.bat` in the repository root (or run it from a terminal). It activates
`.venv` and runs `carteira ui`, which opens http://127.0.0.1:8501 in the browser.

Any platform, with the virtual environment active:

```bash
carteira ui                  # http://127.0.0.1:8501
carteira ui --port 8600 --no-browser
```

The server binds to 127.0.0.1 only, usage statistics are off and the pages make no external requests.
Pages: Painel, Carteira, Dados, Revisão, Análises, Aporte, Histórico, Backtest, Configurações, Ajuda.
Configuration edits made in the UI are validated, shown as a diff and backed up to `config/backups/`
before saving.

## Tests

```bash
pytest -q
```
