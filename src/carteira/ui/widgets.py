"""Small reusable Streamlit pieces (no business logic)."""

from __future__ import annotations

import streamlit as st

from .. import messages as m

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


def table(rows: list[dict]) -> None:
    st.dataframe(rows, hide_index=True, width="stretch")
