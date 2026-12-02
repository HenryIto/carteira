"""Painel: overview of the portfolio, alerts and latest recommendation."""

import streamlit as st

from carteira import messages as m
from carteira.services import alerts, contribution, data_status, onboarding, portfolio
from carteira.ui import charts, context, fmt, widgets

st.title(m.UI_PAGE_TITLES["painel"])
st.caption(m.UI_PAINEL_CAPTION)

with context.connection() as conn:
    ov = portfolio.overview(conn)
    status = data_status.status(conn)
    top = alerts.top_alerts(conn)
    latest = contribution.latest_recommendation(conn)
    steps = onboarding.checklist(conn)

if not steps.complete:
    with st.container(border=True):
        st.subheader(m.UI_STEPS_TITLE)
        st.caption(m.UI_STEPS_CAPTION.format(done=steps.done_count, total=len(steps.steps)))
        st.page_link("views/tutorial.py", label=m.UI_STEPS_TUTORIAL_LINK, icon=":material/school:")
        for step in steps.steps:
            left, mid, right = st.columns([5, 2, 2], vertical_alignment="center")
            left.markdown(m.UI_STEP_LABELS[step.key])
            mid.markdown(m.UI_STEP_DONE if step.done else m.UI_STEP_TODO)
            right.page_link(f"views/{step.page}.py", label=m.UI_STEP_GO.format(page=m.UI_PAGE_TITLES[step.page]),
                            icon=":material/arrow_forward:")

if status.stale_count:
    st.warning(m.UI_STALE_BANNER.format(count=status.stale_count, price_days=status.price_days,
                                        cvm_days=status.cvm_days))
    st.page_link("views/dados.py", label=m.UI_STALE_LINK, icon=":material/arrow_forward:")

if ov.empty:
    st.info(m.UI_EMPTY_PORTFOLIO, icon=":material/info:")
    st.page_link("views/carteira.py", label=m.UI_LINK_CARTEIRA, icon=":material/arrow_forward:")
else:
    total = fmt.brl(ov.total_cents)
    c1, c2, c3 = st.columns(3)
    c1.metric(m.UI_CARD_TOTAL, m.UI_CARD_TOTAL_APPROX.format(value=total) if ov.approx_cents else total,
              help=m.UI_CARD_TOTAL_HELP, border=True)
    c2.metric(m.UI_CARD_POSITIONS, str(ov.position_count), border=True)
    c3.metric(m.UI_CARD_TARGETS, m.UI_CARD_TARGETS_OK if ov.targets_ok
              else m.UI_CARD_TARGETS_BAD.format(total=fmt.pct(ov.target_sum_pct)), border=True)
    if ov.approx_cents:
        st.caption(m.UI_APPROX_NOTE.format(amount=fmt.brl(ov.approx_cents)))

    st.subheader(m.UI_ALLOC_TITLE)
    shown = [c for c in ov.classes if c.value_cents or c.target_pct]
    left, right = st.columns([1, 1], gap="large")
    chart_rows = []
    for c in shown:
        label = fmt.class_label(c.asset_class)
        chart_rows.append({"classe": label, "serie": m.UI_SERIES_CURRENT, "valor": float(c.current_pct),
                           "rotulo": fmt.pct(c.current_pct)})
        chart_rows.append({"classe": label, "serie": m.UI_SERIES_TARGET, "valor": float(c.target_pct or 0),
                           "rotulo": fmt.pct(c.target_pct)})
    left.altair_chart(charts.allocation(chart_rows), width="stretch")
    with right:
        widgets.table([{m.UI_COL_CLASS: fmt.class_label(c.asset_class),
                        m.UI_COL_VALUE: ("≈ " if c.approx_cents else "") + fmt.brl(c.value_cents),
                        m.UI_COL_CURRENT: fmt.pct(c.current_pct), m.UI_COL_TARGET: fmt.pct(c.target_pct),
                        m.UI_COL_GAP: fmt.gap(c.gap_pct)} for c in shown])
        if not ov.targets_ok:
            st.caption(m.UI_TARGETS_SUM_WARNING.format(total=fmt.pct(ov.target_sum_pct)))

left, right = st.columns(2, gap="large")
with left:
    st.subheader(m.UI_ALERTS_TITLE)
    if not top:
        st.caption(m.UI_ALERTS_NONE)
    for a in top:
        badge = (m.UI_BADGE_BLOCK.format(text=m.UI_ALERT_BLOCKING) if a.blocking
                 else m.UI_BADGE_WARN.format(text=m.UI_ALERT_ATTENTION))
        st.markdown(m.UI_ALERT_ITEM.format(badge=badge, label=a.label, message=a.message))
with right:
    st.subheader(m.UI_LAST_REC_TITLE)
    if latest is None:
        st.caption(m.UI_LAST_REC_NONE)
    else:
        st.markdown(m.UI_LAST_REC_SUMMARY.format(id=latest.id, date=m.format_date(latest.run_at),
                                                 amount=fmt.brl(latest.contribution_cents)))
        if latest.buys:
            widgets.table([{m.UI_COL_ASSET: ln.label, m.UI_COL_CLASS: fmt.class_label(ln.asset_class),
                            m.UI_COL_UNITS: m.APORTE_CLASS_VALUE_NOTE if ln.units is None else str(ln.units),
                            m.UI_COL_AMOUNT: fmt.brl(ln.amount_cents)} for ln in latest.buys])
        else:
            st.caption(m.REPORT_NO_LINES)
    st.page_link("views/aporte.py", label=m.UI_LINK_APORTE, icon=":material/arrow_forward:")
