"""Service layer shared by the CLI and the local web UI.

Plain functions returning plain data (dataclasses / dicts). No printing, no Streamlit,
no money/percent formatting (that lives in `carteira.messages`).
"""

from . import (alerts, analysis, candidates, contribution, data_status, documents, identifiers, importing,
               portfolio, review, targets, updates)

__all__ = ["alerts", "analysis", "candidates", "contribution", "data_status", "documents", "identifiers",
           "importing", "portfolio", "review", "targets", "updates"]
