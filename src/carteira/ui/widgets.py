"""Small reusable Streamlit pieces (no business logic)."""

from __future__ import annotations

import streamlit as st

from .. import messages as m
from . import style

_FLASH = "_flash"


def placeholder(page: str) -> None:
    st.title(m.UI_PAGE_TITLES[page])
    st.info(m.UI_PLACEHOLDER.format(hint=m.UI_PLACEHOLDER_HINTS[page]), icon=":material/construction:")


def flash(ok: bool, message: str) -> None:
    """Keep a result message across st.rerun()."""
    st.session_state[_FLASH] = (ok, message)


def show_flash() -> None:
    item = st.session_state.pop(_FLASH, None)
    if item:
        ok, message = item
        (st.success if ok else st.error)(message, icon=":material/check_circle:" if ok else ":material/error:")


def table(rows: list[dict], tone_column: str | None = None, tones: list[str | None] | None = None,
          column_config: dict | None = None) -> None:
    """Read-only table. With `tones` (one per row), the `tone_column` cells get a status background."""
    if tone_column and tones and rows:
        import pandas as pd  # Streamlit dependency; only needed for cell styling

        css = [style.tone_css(t) for t in tones]
        data = pd.DataFrame(rows).style.apply(
            lambda col: css if col.name == tone_column else [""] * len(col), axis=0)
        st.dataframe(data, hide_index=True, width="stretch", column_config=column_config)
    else:
        st.dataframe(rows, hide_index=True, width="stretch", column_config=column_config)


def changed(ok: bool, message: str) -> None:
    """After an action that changed data: drop cached values, keep the message, redraw the page."""
    st.cache_data.clear()
    flash(ok, message)
    st.rerun()
