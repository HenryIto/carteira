"""Small reusable Streamlit pieces (no business logic)."""

from __future__ import annotations

import streamlit as st

from .. import messages as m
from . import style

_FLASH = "_flash"


def friendly_error(exc: BaseException) -> None:
    """Short pt-BR message; the technical details stay folded (never a raw traceback on screen)."""
    import traceback

    st.error(m.UI_ERROR_GENERIC, icon=":material/error:")
    with st.expander(m.UI_ERROR_DETAILS):
        st.code("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)), language="text")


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


def blocks(items: list) -> None:
    """Render report blocks (report.build_document): p, h, ul, table, details."""
    for block in items:
        kind = block[0]
        if kind == "p":
            st.markdown(_md(block[1]))
        elif kind == "h":
            st.markdown(f"**{_md(block[1])}**")
        elif kind == "ul":
            st.markdown("\n".join(f"- {_md(t)}" for t in block[1]))
        elif kind == "table":
            table([dict(zip(_unique(block[1]), map(str, row))) for row in block[2]])
        elif kind == "details":
            for title, inner in block[1]:
                with st.expander(title):
                    blocks(inner)


def _md(text: str) -> str:
    """Plain text shown through st.markdown: escape characters Markdown would interpret."""
    return str(text).replace("\\", "\\\\").replace("*", "\\*").replace("_", "\\_").replace("$", "\\$")


def _unique(headers: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for h in headers:
        seen[h] = seen.get(h, 0) + 1
        out.append(h if seen[h] == 1 else f"{h} ({seen[h]})")
    return out
