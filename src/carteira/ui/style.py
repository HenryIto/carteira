"""Single source of colors and styles for the web UI.

`.streamlit/config.toml` repeats THEME below (Streamlit reads it from there); a test keeps both in sync.
Meaning is never conveyed by color alone: every status also has an icon and a text label (messages.py).
"""

from __future__ import annotations

import streamlit as st

# Streamlit theme tokens, light and dark (mirrored in .streamlit/config.toml).
THEME = {
    "light": {
        "primaryColor": "#1f6fd1",
        "backgroundColor": "#ffffff",
        "secondaryBackgroundColor": "#f4f6f9",
        "textColor": "#1b2430",
        "borderColor": "#dde2ea",
    },
    "dark": {
        "primaryColor": "#4c9bef",
        "backgroundColor": "#11161d",
        "secondaryBackgroundColor": "#1a212b",
        "textColor": "#e8edf3",
        "borderColor": "#2c3542",
    },
}

# Chart colors (validated categorical slot 1 + a neutral gray, readable on both surfaces).
CHART = {
    "current": "#257de0",
    "target": "#9aa3ae",
    "budget": "#257de0",
    "score": "#257de0",
    "history": "#257de0",
}

# Backtest strategies: color + line dash + point shape, so lines differ without color too.
STRATEGY_STYLE = {
    "model": ("#257de0", [1, 0], "circle"),
    "equal_eligible": ("#d9822b", [6, 3], "square"),
    "equal_all": ("#8f6ad8", [2, 2], "triangle-up"),
    "cdi": ("#9aa3ae", [8, 4, 2, 4], "diamond"),
}

# Status tones for table cells: translucent backgrounds readable in light and dark mode. Always paired
# with an icon + text label in the cell itself (messages.py), so color is never the only signal.
TONES = {
    "ok": "rgba(46, 160, 67, 0.18)",
    "warn": "rgba(210, 153, 34, 0.22)",
    "block": "rgba(218, 54, 51, 0.20)",
    "muted": "rgba(128, 128, 128, 0.14)",
}


def tone_css(tone: str | None) -> str:
    """CSS for one table cell of the given tone ('' for none)."""
    return f"background-color: {TONES[tone]}" if tone in TONES else ""

CSS = """
<style>
/* Comfortable reading width and spacing on laptops; full width on small screens. */
.block-container { max-width: 1200px; padding-top: 2.5rem; padding-bottom: 3rem; }
h1 { font-weight: 700; letter-spacing: -0.01em; }
h3 { margin-top: 0.75rem; }
/* KPI cards (st.metric with border=True). */
[data-testid="stMetric"] { padding: 0.9rem 1.1rem; }
[data-testid="stMetricLabel"] p { font-size: 0.82rem; text-transform: uppercase; letter-spacing: 0.04em; opacity: 0.8; }
[data-testid="stMetricValue"] { font-size: 1.65rem; font-weight: 650; font-variant-numeric: tabular-nums; }
/* Tables: aligned digits. */
[data-testid="stDataFrame"] { font-variant-numeric: tabular-nums; }
@media (max-width: 640px) {
  .block-container { padding-left: 1rem; padding-right: 1rem; padding-top: 3.5rem; }
  [data-testid="stMetricValue"] { font-size: 1.35rem; }
}
</style>
"""


def inject() -> None:
    """Add the shared CSS to the current page."""
    st.html(CSS)
