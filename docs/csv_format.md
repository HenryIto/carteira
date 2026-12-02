# CSV format

UTF-8, comma-separated, first line is the header. Numbers use a dot as decimal
separator (`32.50`); money is converted to integer cents on import. Dates are
ISO 8601 (`YYYY-MM-DD`). Empty cells are allowed where noted.

| Column | Required for | Notes |
|---|---|---|
| `ticker` | stock, fii, fund | Unique key of the asset. Empty for fixed income. |
| `name` | all | For fixed income it is the asset key (must be unique). |
| `asset_class` | all | `stock`, `fii`, `fund` or `fixed_income`. |
| `sector` | — | Optional. |
| `quantity` | stock, fii, fund | Greater than zero. Ignored for fixed income. |
| `avg_price` | stock, fii, fund | Average price per unit, in reais. |
| `as_of_date` | all | Date of the position. |
| `issuer` | fixed_income | |
| `index_type` | fixed_income | `CDI`, `IPCA`, `PRE` or `SELIC`. |
| `rate` | fixed_income | Percent (`110` = 110% of CDI; `6.2` = IPCA + 6.2%). |
| `maturity_date` | fixed_income | |
| `invested_amount` | fixed_income | In reais. |

Required header columns: `name`, `asset_class`, `as_of_date` (others may be omitted
when no row needs them).

## Idempotency

An asset is identified by `ticker` (or by `name` when there is no ticker); a position
by asset + `as_of_date`. Re-importing a file updates the same rows instead of
duplicating them. A new `as_of_date` adds a new snapshot; `show` uses the latest one.

## Invalid rows

Invalid rows are skipped and reported with their line number (header is line 1);
valid rows in the same file are still imported.

See `data/example_portfolio.csv`.
