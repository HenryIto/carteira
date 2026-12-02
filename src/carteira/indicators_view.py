"""The only door through which the analysis engine may read extracted indicators.

Only indicators that passed validation ('valid') or were manually 'approved' are returned;
pending, needs_review and rejected ones, and values not found (NULL), never are.
"""

from __future__ import annotations

import sqlite3

USABLE_STATUSES = ("valid", "approved")


def usable_indicators(conn: sqlite3.Connection, ticker: str,
                      reference_month: str | None = None, pit=None) -> list[sqlite3.Row]:
    """Valid/approved indicators of an asset, newest reference month first.

    With reference_month, only that month is returned. With `pit` (carteira.pit.PointInTime),
    only indicators already public on pit.as_of (undated ones are never public).
    """
    sql = ("SELECT i.* FROM indicators i JOIN assets a ON a.id = i.asset_id "
           "WHERE a.ticker = ? AND i.value IS NOT NULL "
           f"AND i.validation_status IN ({','.join('?' * len(USABLE_STATUSES))})")
    params: list = [ticker, *USABLE_STATUSES]
    if reference_month is not None:
        sql += " AND i.reference_month = ?"
        params.append(reference_month)
    if pit is not None:
        sql += " AND i.reference_month IS NOT NULL AND i.reference_month <= ?"
        params.append(pit.indicator_month_until)
    return conn.execute(sql + " ORDER BY i.reference_month DESC, i.id", params).fetchall()
