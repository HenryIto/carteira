# Candidate search — roadmap

Goal: the app analyses the portfolio, the targets and the market (stocks, FIIs, fixed income) and
**suggests candidates**, showing the numbers used and the source of each one. Same rules as the rest of
the project (CLAUDE.md): fundamentals only, 100% local analysis, user-facing text in pt-BR in `messages.py`.

Work one step at a time, with tests. After each step, the user usually asks to put the commit on
`main` **and** on `demo` (cherry-pick onto `demo`; it has one extra commit with fictitious data for the
Streamlit Cloud preview). After a push to `demo`, remind the user to **Reboot app** in Streamlit Cloud:
it does not reload modules outside `src/carteira/ui/`, so changed modules (e.g. `messages.py`) raise
`KeyError` until a reboot.

## Done

### Step 1 — where candidates are missing
- `src/carteira/needs.py` (pure), `src/carteira/services/needs.py`, thresholds in `config/candidates.toml [diagnosis]`.
- Per class with a target (stock, fii, fixed_income): few eligible options (same eligibility as the contribution,
  candidates count), below target, one asset or one sector / issuer / index concentrating the class.
  Classes clearly above target do not ask for options.
- UI: Carteira → Candidatos → "Onde faltam candidatos". CLI: `carteira candidate needs`.

### Step 2 — market universe (CVM) and tickers
- Collector `src/carteira/collectors/universe.py` (runs in `carteira update`, before `cvm`), tables
  `universe_fii`, `universe_fii_monthly`, `universe_company`, `universe_ticker` (kept apart from `assets`).
- FIIs from INF_MENSAL (geral / complemento / ativo_passivo); ticker derived from the ISIN
  (`BR` + 4 letters + `CTF…` → 4 letters + `11`). Same ISIN in several funds: a fund silent for more than
  `superseded_after_months` (sources.toml) loses it, otherwise none gets it (`ambiguous`, never guessed).
- Companies from the FCA (geral + valor_mobiliario): sector, registration status, exchange tickers.
- Fills only EMPTY CNPJ / CVM code / stock sector of held assets.
- FII type (Tijolo / Papel / Fundo de fundos / Híbrido) computed from what the fund owns
  (`services/universe.py: fii_type`, threshold `config/candidates.toml [universe]`). The segment the fund
  reports to the CVM is unreliable (e.g. MXRF11, a CRI fund, reports "Logística"): FII candidates get the
  computed type as their sector.
- UI: Carteira → Candidatos → "Procurar no mercado". CLI: `carteira universe [texto] [--class]`.
  Adding a candidate by ticker fills class, name, CNPJ, CVM code and sector from the universe.

### Step 3a — market ranking of FIIs
- Config `config/candidates.toml [universe_filters]` (public "INVESTIDORES EM GERAL", not exclusive, FIAGRO out by
  name keyword "FIAGRO" — "AGRO" alone hits ZAGROS —, last report at most 3 months older than the newest, minimum
  net worth and holders) and `[universe_rank]` (universe `min_coverage`, `shortlist_per_class`). Parsed by
  `src/carteira/universe_rank.py` (pure: config, `exclusion`, `shortlist`); `needs.parse_config` ignores those sections.
- Inputs `analysis/universe_inputs.py` (pure) from `universe_fii_monthly`: NAV per share = net worth / shares;
  leverage = liabilities / net worth; dividend per share ESTIMATED = reported monthly DY (on NAV) x NAV (checked on
  HGLG11/KNCR11/MXRF11: matches the real dividends). Negative DY dropped; DY zero in every month = "not reported"
  (many funds, e.g. RBRR11, fill zeros). Same input names as the FII analyst, so the same criteria/weights apply.
- Flow `services/universe_rank.run_fii`: filter -> pre-score with the criteria that need no price (trend, leverage)
  -> shortlist -> last close for the shortlist only (`collectors/prices.latest_universe_closes`: reuses `prices` of
  held assets or `universe_prices`, else Yahoo) -> full score with `config/analysts/fii.toml` (criteria set from the
  computed FII type; hybrids have none). Stored in `universe_rank_runs/_scores/_criteria` (never `analysis_*`),
  with config hash (analyst + candidates.toml), exclusion counts and price failures.
- Coverage: brick funds lack vacancy/delinquency/WALE (PDF only), so with price they reach ~55% (below the analyst's
  60%); hence the separate universe `min_coverage = 0.5`. Coverage is always shown.
- UI: Carteira -> Candidatos -> "Ranking do mercado" (buttons with / without prices, table, numbers and sources per
  criterion). CLI: `carteira rank [--no-prices] [--last] [--all] [--detail]`.
- Real-file check (no prices, Yahoo blocked in the cloud session): 129 FIIs pass the filters out of 500.

### Step 3b — market ranking of stocks
- Statements of every listed company: `collectors/cvm.parse_statement_lines` (generic, any key; `parse_statements`
  for held assets is a thin wrapper, same rules: consolidated preferred, newest version, current period only) and
  `parse_share_counts` (member `composicao_capital` of the same DFP/ITR zips: ON/PN shares and treasury). Run by the
  universe collector for companies with an exchange ticker into `universe_company_statements` /
  `universe_company_shares` (keyed by CNPJ). `sources.toml [universe] statements_years_back = 2`: growth and the
  8-quarter consistency need the DFP two years back.
- Inputs `analysis/universe_inputs.build_stock_inputs`: the stock analyst's statement inputs
  (`stock_inputs.statement_inputs`, pure, shared with held assets) plus P/E and P/B from the market value =
  sum per class (ON, PN) of last close x shares outstanding (treasury excluded). A class without its own close uses
  the other class's price, flagged ESTIMATED. Units are never priced. `price_max_age_days` in `stock.toml [settings]`.
- Filters `config/candidates.toml [universe_stock_filters]`: registration "Ativo", issuer "Fase Operacional",
  sectors the analyst does not rate (banks, insurers: `unsupported_sector_keywords`), units only, no / old
  statements (`max_statement_age_months`), equity <= 0 or below `min_equity_brl`. Pure: `universe_rank.stock_exclusion`.
- Flow `services/universe_rank.run_stock` (dispatcher `run(conn, asset_class)`): one entry per COMPANY (its ON/PN
  tickers together, `ticker` = "PETR3, PETR4"); pre-score without P/E, P/B -> shortlist of companies -> closes of
  all their ON/PN tickers -> full score. A shortlisted company without a usable close is `no_price` (never rated):
  P/E, P/B are non_blocking, and the CVM register still lists some delisted tickers (e.g. IGTA3, merged into IGTI).
  `universe_rank_scores` gained status `no_price` and `market_cap_cents` (table rebuilt by `db._migrate`).
- UI: Carteira -> Candidatos -> "Ranking do mercado" with a class choice (FIIs / Ações). CLI:
  `carteira rank --class stock [--no-prices] [--last] [--all] [--detail]` (default class: fii).
- Real-file check (no prices, Yahoo blocked in the cloud session): 360 companies with statements; 201 pass the
  filters (excluded: 79 equity, 32 sector, 29 issuer status, 12 old statements, 4 registration, 3 units only).
  P/E and P/B checked with fake closes only.
- Not done: held stocks still have P/E and P/B unavailable (`stock_inputs.shares_outstanding` returns None); they
  could read `universe_company_shares` by CNPJ (point-in-time care needed for the backtest). No liquidity filter
  (no traded volume in the data).

## Next

### Step 3c — fixed income
- The public universe is Tesouro Direto (the `treasury` collector already stores every bond).
  CDB/LCI/LCA are not in public data; say so in the UI.

### Step 4 — suggestions
- "Sugestões" in Carteira → Candidatos, driven by step 1: classes that need candidates first, preferring
  sectors / issuers / indexes / FII types not concentrated in the portfolio.
- Each suggestion shows its numbers, source of each one, the reason ("classe abaixo da meta",
  "setor novo na carteira") and a button "Adicionar como candidato". Nothing is added automatically.
- CLI: `carteira candidate suggest`. Every page keeps its AppTest smoke test in `tests/test_ui.py`.

## Environment notes
- The cloud session needs `dados.cvm.gov.br` allowed (personal environment "carteira" was created for that).
- Real-file checks done in step 2: 500 listed FIIs with ticker, 14 ambiguous, 465 stock tickers (356 companies).
