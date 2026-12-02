"""Revisão: indicators in needs_review, checked against the rendered source PDF page."""

import streamlit as st

from carteira import messages as m
from carteira.services import review
from carteira.ui import context, fmt, widgets

st.title(m.UI_PAGE_TITLES["revisao"])
st.caption(m.UI_REVISAO_CAPTION)
widgets.show_flash()

with context.connection() as conn:
    items = review.pending(conn)
    st.metric(m.UI_REVIEW_COUNT, str(len(items)), border=True, width="content")
    if not items:
        st.success(m.UI_REVIEW_NONE)
        st.stop()

    widgets.table([{m.UI_COL_ID: i.id, m.UI_COL_ASSET: i.label, m.UI_COL_MONTH: fmt.month(i.reference_month),
                    m.UI_COL_INDICATOR: fmt.indicator_name(i.name), m.UI_REVIEW_VALUE: fmt.indicator(i.value, i.unit),
                    m.UI_COL_ISSUES: " | ".join(i.issues), m.UI_COL_DOCUMENT: i.document or m.UI_NONE,
                    m.UI_COL_PAGE: i.page or m.UI_NONE, m.UI_COL_SNIPPET: i.snippet or ""} for i in items])

    by_id = {i.id: i for i in items}
    chosen = st.selectbox(m.UI_REVIEW_SELECT, list(by_id), key="review_item", format_func=lambda k: m.UI_REVIEW_OPTION.format(
        id=k, ticker=by_id[k].label, reference=fmt.month(by_id[k].reference_month),
        name=fmt.indicator_name(by_id[k].name)))
    item = by_id[chosen]

    left, right = st.columns([1, 1], gap="large")
    with left:
        st.metric(m.UI_REVIEW_VALUE, fmt.indicator(item.value, item.unit), border=True)
        st.markdown("**" + m.UI_REVIEW_ISSUES + "**")
        if item.issues:
            for issue in item.issues:
                st.markdown("- " + m.UI_REVIEW_ISSUE_ITEM.format(issue=issue))
        else:
            st.caption(m.UI_REVIEW_NO_ISSUES)
        st.caption(m.UI_REVIEW_SOURCE.format(document=item.document or m.UI_NONE, page=item.page or m.UI_NONE))
        if item.snippet:
            st.markdown("**" + m.UI_REVIEW_SNIPPET + "**")
            st.text(item.snippet)

        b1, b2 = st.columns(2)
        if b1.button(m.UI_REVIEW_APPROVE, type="primary", icon=":material/check:", width="stretch",
                     disabled=item.value is None, key=f"approve_{item.id}"):
            out = review.approve(conn, item.id)
            widgets.changed(out.ok, out.message)
        if b2.button(m.UI_REVIEW_REJECT, icon=":material/close:", width="stretch", key=f"reject_{item.id}"):
            out = review.reject(conn, item.id)
            widgets.changed(out.ok, out.message)
        with st.form(f"correct_{item.id}"):
            value = st.text_input(m.UI_REVIEW_CORRECT_VALUE, help=m.UI_REVIEW_CORRECT_HELP)
            if st.form_submit_button(m.UI_REVIEW_CORRECT, icon=":material/edit:"):
                if not value.strip():
                    st.error(m.UI_REVIEW_CORRECT_EMPTY)
                else:
                    out = review.correct(conn, item.id, value)
                    if out.ok:
                        widgets.changed(True, out.message)
                    st.error(m.ERR_PREFIX.format(message=out.message), icon=":material/error:")

    with right:
        st.markdown("**" + m.UI_REVIEW_PAGE_TITLE + "**")
        png = review.page_image(item.stored_path, item.page)
        if png is None:
            st.info(m.UI_REVIEW_PAGE_MISSING, icon=":material/image_not_supported:")
        else:
            st.image(png, caption=m.UI_REVIEW_PAGE_CAPTION.format(document=item.document, page=item.page),
                     width="stretch")
