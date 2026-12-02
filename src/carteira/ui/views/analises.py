"""Análises: run the analysts, ranking per class, asset drill-down and fixed income manual fields."""

import streamlit as st

from carteira import db
from carteira import messages as m
from carteira.services import analysis
from carteira.ui import charts, context, fmt, widgets

st.title(m.UI_PAGE_TITLES["analises"])
st.caption(m.UI_ANALISES_CAPTION)
widgets.show_flash()

STATUS_TONES = {"rated": "ok", "not_analyzed": "muted"}       # every other status: not rated -> warn


def alerts_text(alerts) -> str:
    if not alerts:
        return m.UI_NO_ALERTS
    return " · ".join((m.UI_ALERT_SHORT_BLOCK if a.blocking else m.UI_ALERT_SHORT_WARN).format(
        text=m.ALERT_SHORT.get(a.code, a.code)) for a in alerts)


with context.connection() as conn:
    if st.button(m.UI_ANALYZE_BUTTON, type="primary", icon=":material/play_arrow:"):
        with st.spinner(m.UI_ANALYZE_RUNNING):
            out = analysis.run_all(conn)
        if not out.ok:
            widgets.changed(False, out.error)
        widgets.changed(True, m.UI_ANALYZE_DONE.format(count=out.scored) if out.runs else m.UI_ANALYZE_NO_ASSETS)

    tab_rank, tab_drill, tab_fi = st.tabs([m.UI_TAB_RANKING, m.UI_TAB_DRILL, m.UI_TAB_FI_FIELDS])

    # --- ranking -------------------------------------------------------------------------------
    rankings = analysis.rankings(conn)
    with tab_rank:
        if not rankings:
            st.info(m.UI_RANKING_EMPTY, icon=":material/info:")
        for ranking in rankings:
            rows = ranking.rows
            st.subheader(m.UI_RANKING_TITLE.format(class_name=m.UI_CLASS_NAMES_PLURAL[ranking.asset_class],
                                                   count=len(rows)))
            last = max((r for r in rows if r.run_id), key=lambda r: r.run_id, default=None)
            if last is not None:
                st.caption(m.UI_RANKING_LAST_RUN.format(run=last.run_id, date=m.format_date(last.run_at)))
            widgets.table(
                [{m.UI_COL_RANK: str(i) if r.rated else m.UI_NONE, m.UI_COL_ASSET: r.label,
                  m.UI_COL_SECTOR: r.sector or m.UI_NONE, m.UI_COL_SCORE: r.score,
                  m.UI_COL_COVERAGE: fmt.coverage(r.coverage) if r.run_id else m.UI_NONE,
                  m.UI_COL_SITUATION: m.UI_SCORE_STATUS[r.status], m.UI_COL_ALERTS: alerts_text(r.alerts)}
                 for i, r in enumerate(rows, 1)],
                tone_column=m.UI_COL_SITUATION, tones=[STATUS_TONES.get(r.status, "warn") for r in rows],
                column_config={m.UI_COL_SCORE: st.column_config.ProgressColumn(
                    m.UI_COL_SCORE, min_value=0, max_value=10, format="%.1f")})
        if rankings:
            st.info(m.UI_RANKING_NOTE, icon=":material/info:")

    # --- drill-down ------------------------------------------------------------------------------
    with tab_drill:
        analyzed = {r.asset_id: r for c in rankings for r in c.rows if r.run_id}
        if not analyzed:
            st.info(m.UI_DRILL_NONE, icon=":material/info:")
        else:
            asset_id = st.selectbox(m.UI_DRILL_SELECT, list(analyzed), key="drill_asset",
                                    format_func=lambda k: analyzed[k].label)
            ex = analysis.explain(conn, asset_id)
            if ex is not None:
                st.caption(m.UI_DRILL_HEADER.format(run=ex.run_id, date=m.format_date(ex.run_at),
                                                    criteria_set=ex.criteria_set or m.UI_NONE,
                                                    config_hash=ex.config_hash[:8]))
                c1, c2, c3 = st.columns([1, 1, 2])
                c1.metric(m.UI_CARD_SCORE, fmt.score(ex.score), border=True)
                c2.metric(m.UI_CARD_COVERAGE, fmt.coverage(ex.coverage), border=True)
                c3.metric(m.UI_CARD_STATUS, m.UI_SCORE_STATUS[ex.status], border=True)
                if ex.status == "no_criteria_set":
                    st.caption(m.UI_DRILL_NO_SET.format(sector=ex.sector or m.UI_NONE))

                st.subheader(m.UI_DRILL_CRITERIA)
                if not ex.criteria:
                    st.caption(m.UI_DRILL_NO_CRITERIA)
                else:
                    def value_text(c) -> str:
                        if c.value is not None:
                            return m.format_decimal(c.value)
                        return m.EXPLAIN_STALE if c.stale else m.EXPLAIN_NO_DATA

                    def source_text(c) -> str:
                        if c.document:
                            return (m.UI_SOURCE_DOC.format(document=c.document, page=c.page) if c.page
                                    else c.document)
                        return m.UI_SOURCE_NONE

                    widgets.table([{m.UI_COL_CRITERION: fmt.criterion_name(c.input_name),
                                    m.UI_COL_VALUE_USED: value_text(c), m.UI_COL_SCORE: fmt.score(c.score),
                                    m.UI_COL_WEIGHT: m.format_decimal(c.weight, 0),
                                    m.UI_COL_SOURCE_DOC: source_text(c), m.UI_COL_SOURCE_NOTE: c.note}
                                   for c in ex.criteria])
                    st.markdown("**" + m.UI_DRILL_CHART_TITLE + "**")
                    st.altair_chart(charts.criteria_scores([
                        {"criterio": fmt.criterion_name(c.input_name), "nota": c.score or 0.0,
                         "rotulo": fmt.score(c.score), "valor": value_text(c),
                         "peso": m.format_decimal(c.weight, 0)} for c in ex.criteria]), width="stretch")

                st.subheader(m.UI_DRILL_ALERTS)
                if not ex.alerts:
                    st.caption(m.UI_NO_ALERTS)
                for a in ex.alerts:
                    badge = (m.UI_BADGE_BLOCK.format(text=m.UI_ALERT_BLOCKING) if a.blocking
                             else m.UI_BADGE_WARN.format(text=m.UI_ALERT_ATTENTION))
                    st.markdown(m.UI_ALERT_ITEM.format(badge=badge, label=ex.label, message=a.message))

                st.subheader(m.UI_DRILL_HISTORY)
                points = [p for p in ex.history if p.score is not None]
                if len(points) < 2:
                    st.caption(m.UI_DRILL_HISTORY_ONE)
                else:
                    st.altair_chart(charts.score_history([
                        {"analise": f"#{p.run_id}", "nota": p.score, "rotulo": fmt.score(p.score),
                         "data": m.format_date(p.run_at)} for p in points]), width="stretch")

    # --- fixed income manual fields --------------------------------------------------------------
    with tab_fi:
        st.caption(m.UI_FI_HELP)
        fields = analysis.fixed_income_positions(conn)
        if not fields:
            st.info(m.UI_FI_NONE, icon=":material/info:")
        else:
            widgets.table([{m.UI_COL_NAME: f.name, m.UI_COL_ISSUER: f.issuer or m.UI_NONE,
                            m.UI_COL_RATING: f.credit_rating or m.UI_NONE,
                            m.UI_COL_FGC: m.UI_NONE if f.fgc_covered is None else fmt.yes_no(f.fgc_covered),
                            m.UI_COL_LIQUIDITY: m.LIQUIDITY_LABELS.get(f.liquidity or "", m.UI_NONE),
                            m.UI_COL_AS_OF: m.format_date(f.as_of_date)} for f in fields])
            by_id = {f.asset_id: f for f in fields}
            chosen = st.selectbox(m.UI_FI_SELECT, list(by_id), format_func=lambda k: by_id[k].name, key="fi_asset")
            current = by_id[chosen]
            with st.form(f"fi_{chosen}"):
                rating = st.text_input(m.UI_FI_RATING, value=current.credit_rating or "", help=m.UI_FI_RATING_HELP)
                fgc_options = [None, True, False]
                fgc = st.selectbox(m.UI_FI_FGC, fgc_options, index=fgc_options.index(current.fgc_covered),
                                   format_func=lambda v: m.UI_FI_UNCHANGED if v is None else fmt.yes_no(v))
                liq_options = [None, *db.LIQUIDITY_VALUES]
                liquidity = st.selectbox(m.UI_FI_LIQUIDITY, liq_options, index=liq_options.index(current.liquidity),
                                         format_func=lambda v: m.UI_FI_UNCHANGED if v is None
                                         else m.LIQUIDITY_LABELS[v])
                if st.form_submit_button(m.UI_FI_SAVE, type="primary", icon=":material/save:"):
                    out = analysis.set_fixed_income(conn, chosen, rating, fgc, liquidity)
                    if out.ok:
                        widgets.changed(True, out.message + " " + m.UI_FI_ANALYZE_HINT)
                    st.error(m.ERR_PREFIX.format(message=out.message), icon=":material/error:")
