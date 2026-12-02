"""Histórico: past recommendations rebuilt from stored data, report files and comparison of two."""

import streamlit as st

from carteira import messages as m
from carteira.services import history
from carteira.ui import context, fmt, widgets


@st.cache_data(show_spinner=False)
def _document(db: str, rec_id: int):
    """Stored recommendations never change: safe to cache per database and id."""
    with context.connection() as conn:
        return history.document(conn, rec_id), history.render(conn, rec_id)


st.title(m.UI_PAGE_TITLES["historico"])
st.caption(m.UI_HIST_CAPTION)
widgets.show_flash()

with context.connection() as conn:
    rows = history.list_recommendations(conn)

if not rows:
    st.info(m.UI_HIST_EMPTY, icon=":material/info:")
    st.page_link("views/aporte.py", label=m.UI_LINK_APORTE, icon=":material/arrow_forward:")
    st.stop()

labels = {r.id: m.UI_HIST_OPTION.format(id=r.id, date=m.format_date(r.run_at), amount=fmt.brl(r.contribution_cents))
          for r in rows}
tab_list, tab_compare = st.tabs([m.UI_HIST_TAB_LIST, m.UI_HIST_TAB_COMPARE])

with tab_list:
    widgets.table([{m.UI_HIST_COL_ID: r.id, m.UI_HIST_COL_DATE: m.format_date(r.run_at),
                    m.UI_HIST_COL_AMOUNT: fmt.brl(r.contribution_cents), m.UI_HIST_COL_LINES: r.line_count,
                    m.UI_HIST_COL_HASH: r.config_hash[:12],
                    m.UI_HIST_COL_REPORT: m.UI_HIST_HAS_REPORT if r.has_report else m.UI_HIST_NO_REPORT}
                   for r in rows])
    rec_id = st.selectbox(m.UI_HIST_SELECT, [r.id for r in rows], format_func=labels.get, key="hist_rec")
    row = next(r for r in rows if r.id == rec_id)
    st.caption(m.UI_HIST_CONFIG.format(hash=row.config_hash[:12]))
    try:
        doc, rendered = _document(str(context.db_path()), rec_id)
    except history.ReportError as exc:
        st.warning(str(exc), icon=":material/warning:")
    else:
        c1, c2, c3 = st.columns(3)
        c1.download_button(m.UI_HIST_DOWNLOAD_HTML, rendered.html, file_name=f"{rendered.filename}.html",
                           mime="text/html", icon=":material/download:", width="stretch")
        c2.download_button(m.UI_HIST_DOWNLOAD_MD, rendered.markdown, file_name=f"{rendered.filename}.md",
                           mime="text/markdown", icon=":material/download:", width="stretch")
        if c3.button(m.UI_HIST_REGENERATE, icon=":material/description:", width="stretch"):
            with context.connection() as conn:
                md, page = history.write_report(conn, rec_id)
            widgets.flash(True, m.UI_HIST_REGENERATED.format(md=md, html=page))
            st.rerun()
        st.subheader(doc.title)
        for key, title, items in doc.sections:
            with st.container(border=key == "warnings"):
                st.markdown(f"#### {title}")
                widgets.blocks(items)

with tab_compare:
    if len(rows) < 2:
        st.info(m.UI_HIST_COMPARE_NEED_TWO, icon=":material/info:")
    else:
        ids = [r.id for r in rows]
        c1, c2 = st.columns(2)
        base = c1.selectbox(m.UI_HIST_COMPARE_BASE, ids, index=1, format_func=labels.get, key="hist_base")
        other = c2.selectbox(m.UI_HIST_COMPARE_OTHER, ids, index=0, format_func=labels.get, key="hist_other")
        if base == other:
            st.warning(m.UI_HIST_COMPARE_SAME, icon=":material/warning:")
        else:
            with context.connection() as conn:
                cmp = history.compare(conn, base, other)
            st.markdown(m.UI_HIST_TOTALS.format(a=fmt.brl(cmp.base_amount_cents), b=fmt.brl(cmp.other_amount_cents)))
            c1, c2 = st.columns(2)
            c1.markdown(f"**➕ {m.UI_HIST_ENTERED}:** {', '.join(cmp.entered) or m.UI_HIST_NONE}")
            c2.markdown(f"**➖ {m.UI_HIST_LEFT}:** {', '.join(cmp.left) or m.UI_HIST_NONE}")
            st.markdown(f"##### {m.UI_HIST_SCORES}")
            if cmp.scores:
                widgets.table([{m.UI_COL_ASSET: s.label, m.UI_COL_BEFORE: fmt.score(s.before),
                                m.UI_COL_AFTER: fmt.score(s.after), m.UI_COL_DELTA: fmt.score_delta(s.before, s.after)}
                               for s in cmp.scores])
            else:
                st.caption(m.UI_HIST_SCORES_NONE)
            st.markdown(f"##### {m.UI_HIST_AMOUNTS}")
            if cmp.amounts:
                widgets.table([{m.UI_COL_ASSET: a.label, m.UI_COL_BEFORE: fmt.brl(a.before_cents),
                                m.UI_COL_AFTER: fmt.brl(a.after_cents), m.UI_COL_DELTA: fmt.brl_delta(a.delta_cents)}
                               for a in cmp.amounts])
            else:
                st.caption(m.UI_HIST_AMOUNTS_NONE)
