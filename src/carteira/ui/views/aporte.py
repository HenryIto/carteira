"""Aporte: run the real allocation for a new contribution, explain it, save it, export the report."""

from decimal import Decimal
from pathlib import Path

import streamlit as st

from carteira import messages as m
from carteira.services import contribution
from carteira.ui import charts, context, fmt, widgets

STATE, SAVED, REPORT = "aporte_result", "aporte_saved_id", "aporte_report"

st.title(m.UI_PAGE_TITLES["aporte"])
st.caption(m.UI_APORTE_CAPTION)

with st.form("aporte"):
    value = st.text_input(m.UI_APORTE_VALUE, placeholder=m.UI_APORTE_VALUE_PLACEHOLDER, help=m.UI_APORTE_VALUE_HELP)
    submitted = st.form_submit_button(m.UI_APORTE_CALC, type="primary")

with context.connection() as conn:
    if submitted:
        for k in (STATE, SAVED, REPORT):
            st.session_state.pop(k, None)
        try:
            st.session_state[STATE] = contribution.compute(conn, value)
        except contribution.AllocationError as exc:
            st.error(m.ERR_PREFIX.format(message=exc), icon=":material/error:")

    result = st.session_state.get(STATE)
    if result is not None and result.empty:
        st.info(m.APORTE_NO_ASSETS, icon=":material/info:")
    elif result is not None:
        plan, cfg = result.plan, result.cfg
        # warnings first
        if plan.stale_warning:
            st.warning(m.UI_APORTE_STALE.format(
                share=m.format_decimal(float(plan.stale_share) * 100, 0), count=len(plan.stale_assets),
                total=len(plan.decisions), limit=m.format_decimal(float(cfg.max_stale_share) * 100, 0),
                items=", ".join(plan.stale_assets)))
        for ln in result.lines("reserve"):
            st.warning(m.UI_BADGE_WARN.format(text=m.RESERVE_TEXTS[ln.reasons[0]["code"]].format(
                class_name=m.CLASS_LABELS.get(ln.asset_class, ""), amount=fmt.brl(ln.amount_cents))))
        if result.has_approx:
            st.caption(m.UI_APORTE_APPROX)

        c1, c2, c3, c4 = st.columns(4)
        c1.metric(m.UI_CARD_CONTRIBUTION, fmt.brl(plan.contribution_cents), border=True)
        c2.metric(m.UI_CARD_BOUGHT, fmt.brl(result.bought_cents), border=True)
        c3.metric(m.UI_CARD_RESERVE, fmt.brl(result.reserve_cents), border=True)
        c4.metric(m.UI_CARD_LEFTOVER, fmt.brl(result.leftover_cents), border=True)
        st.caption(m.UI_APORTE_PORTFOLIO.format(portfolio=fmt.brl(plan.portfolio_cents),
                                                after=fmt.brl(plan.portfolio_cents + plan.contribution_cents)))

        st.subheader(m.UI_BUDGET_TITLE)
        classes = [c for c in plan.classes if c.target_bp or c.final_budget_cents]
        st.altair_chart(charts.budgets([{"classe": m.UI_BUDGET_LABEL.format(
                                             label=fmt.class_label(c.asset_class), amount=fmt.brl(c.final_budget_cents)),
                                         "valor": c.final_budget_cents / 100,
                                         "rotulo": fmt.brl(c.final_budget_cents)} for c in classes]),
                        width="stretch")

        st.subheader(m.UI_LINES_TITLE)
        st.caption(m.APORTE_LINES_TITLE)
        buys = result.lines(*contribution.BUY_KINDS)
        if buys:
            widgets.table([{
                m.UI_COL_ASSET: ln.label, m.UI_COL_CLASS: fmt.class_label(ln.asset_class),
                m.UI_COL_UNITS: m.APORTE_CLASS_VALUE_NOTE if ln.kind == "class_value" else str(ln.units),
                m.UI_COL_AMOUNT: fmt.brl(ln.amount_cents), m.UI_COL_SCORE: fmt.score(ln.score),
                m.UI_COL_COVERAGE: fmt.coverage(ln.coverage),
                m.UI_COL_REASON: m.format_line_reason(ln.kind, ln.reasons[0])} for ln in buys])
        else:
            st.info(m.REPORT_NO_LINES)
        leftovers = result.lines("leftover")
        if leftovers:
            st.markdown("**" + m.UI_RESERVE_TITLE + "**")
            for ln in leftovers:
                st.markdown("- " + m.LEFTOVER_TEXT.format(class_name=fmt.class_label(ln.asset_class),
                                                          amount=fmt.brl(ln.amount_cents)))

        with st.expander(m.UI_EXPLAIN, icon=":material/help:"):
            st.markdown("**" + m.EXPLAIN_CLASS_TITLE + "**")
            widgets.table([{
                m.UI_COL_CLASS: fmt.class_label(c.asset_class), m.UI_COL_TARGET: fmt.pct(Decimal(c.target_bp) / 100, 2),
                m.UI_COL_CURRENT: fmt.brl(c.value_cents), m.UI_COL_TARGET_AFTER: fmt.brl(c.target_value_cents),
                m.UI_COL_GAP: fmt.brl(c.gap_cents), m.UI_COL_BUDGET: fmt.brl(c.budget_cents),
                m.UI_COL_REASON: m.BASIS_LABELS[c.basis]} for c in plan.classes if c.target_bp or c.value_cents])
            for c in plan.classes:
                if c.budget_cents != c.final_budget_cents:
                    st.markdown("- " + m.EXPLAIN_CLASS_MOVED.strip().format(
                        class_name=fmt.class_label(c.asset_class), amount=fmt.brl(c.budget_cents)))
            st.markdown("**" + m.EXPLAIN_ASSETS_TITLE + "**")
            rows = []
            for d in plan.decisions:
                a = d.asset
                why = (m.EXPLAIN_ELIGIBLE_OK.format(score=m.format_decimal(a.score, 1),
                                                    coverage=m.format_decimal(a.coverage * 100, 0))
                       if d.eligible else "; ".join(m.format_exclusion(code, params) for code, params in d.reasons))
                rows.append({m.UI_COL_ASSET: a.label, m.UI_COL_CLASS: fmt.class_label(a.asset_class),
                             m.UI_COL_POSITION: (("≈ " if a.approx else "") + fmt.brl(a.value_cents))
                             if a.has_position else m.EXPLAIN_WITHOUT_POSITION,
                             m.UI_COL_DECISION: m.UI_DECISION_IN if d.eligible else m.UI_DECISION_OUT,
                             m.UI_COL_REASON: why})
            widgets.table(rows)

        b1, b2, _ = st.columns([1, 1, 2])
        saved_id = st.session_state.get(SAVED)
        if b1.button(m.UI_SAVE, disabled=saved_id is not None, icon=":material/save:"):
            st.session_state[SAVED] = contribution.save(conn, result)
            st.rerun()
        if b2.button(m.UI_REPORT, icon=":material/description:"):
            if saved_id is None:
                saved_id = st.session_state[SAVED] = contribution.save(conn, result)
            try:
                _, page = contribution.write_report(conn, saved_id)
                st.session_state[REPORT] = str(page)
                st.rerun()
            except contribution.ReportError as exc:
                st.error(m.ERR_PREFIX.format(message=exc))
        if saved_id is not None:
            st.success(m.UI_SAVED.format(id=saved_id))
        report_path = st.session_state.get(REPORT)
        if report_path:
            st.caption(m.UI_REPORT_DONE.format(path=report_path))
            with open(report_path, "rb") as f:
                st.download_button(m.UI_REPORT_DOWNLOAD, f.read(), file_name=Path(report_path).name,
                                   mime="text/html", icon=":material/download:")
