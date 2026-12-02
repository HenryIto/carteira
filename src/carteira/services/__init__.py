"""Service layer shared by the CLI and the local web UI.

Plain functions returning plain data (dataclasses / dicts). No printing, no Streamlit,
no money/percent formatting (that lives in `carteira.messages`).
"""

from . import alerts, candidates, contribution, data_status, importing, portfolio, targets

__all__ = ["alerts", "candidates", "contribution", "data_status", "importing", "portfolio", "targets"]
