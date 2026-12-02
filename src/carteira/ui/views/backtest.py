"""Backtest: run form, limitations first, metrics per period, cumulative chart, past runs and comparison."""

import streamlit as st

from carteira import messages as m
from carteira.services import backtest
from carteira.ui import charts, context, fmt, widgets

PERIOD_LABEL = m.BT_PERIOD_LABELS
STRATEGY_LABEL = m.BT_STRATEGY_LABELS


@st.cache_data(show_spinner=False)
def _view(db: str, run_id: int):
    """Stored runs never change: safe to cache per database and id."""
    with context.connection() as conn:
        return backtest.view(conn, run_id)


def metric_text(metric: str, value) -> str:
    return fmt.cents(value) if metric.endswith("_cents") else fmt.ratio_pct(value)


def show_numbers(shown: dict) -> None:
    """Metrics, rank table and charts of the periods with a sufficient sample, side by side."""
    st.markdown(f"#### {m.UI_BT_METRICS}")
    widgets.table([{m.UI_BT_COL_STRATEGY: STRATEGY_LABEL[s], m.UI_BT_COL_METRIC: m.UI_BT_METRIC_LABELS[k],
                    **{PERIOD_LABEL[n]: metric_text(k, getattr(p.sims.get(s), k, None)) for n, p in shown.items()}}
                   for s in backtest.STRATEGIES for k in ("annualized", "total_return", "max_drawdown", "final_cents")])
    st.markdown(f"#### {m.UI_BT_RANK}")
    ranks = {}
    for n, p in shown.items():
        for cls, h, r in p.rank:
            ranks.setdefault(f"{m.CLASS_LABELS[cls]} · {h}m", {})[PERIOD_LABEL[n]] = m.UI_BT_RANK_CELL.format(
                rho=fmt.num((r["spearman"] or {}).get("mean"), 2), spread=fmt.ratio_pct((r["spread"] or {}).get("mean")))
    widgets.table([{m.UI_BT_COL_CLASS_H: key, **cells} for key, cells in ranks.items()])
    for n, p in shown.items():
        st.markdown(f"#### {m.UI_BT_CHART} · {PERIOD_LABEL[n]}")
        if p.series:
            strategies = [(s, STRATEGY_LABEL[s]) for s in backtest.STRATEGIES if s in p.sims]
            rows = [{"mes": pt["month"], "estrategia": STRATEGY_LABEL[pt["strategy"]],
                     "valor": pt["value_cents"] / 100, "rotulo": fmt.brl(pt["value_cents"])} for pt in p.series]
            st.altair_chart(charts.cumulative(rows, strategies), width="stretch")
        else:
            st.caption(m.UI_BT_CHART_NONE)


def show_run(v: backtest.RunView) -> None:
    st.markdown(f"#### :material/warning: {m.UI_BT_LIMITS}")
    with st.container(border=True):
        st.markdown("\n".join(f"- {line}" for line in v.limitations))
    if v.report_path:
        st.caption(m.UI_BT_REPORT.format(path=v.report_path))
    if v.refused:
        st.warning(m.UI_BT_REFUSED, icon=":material/block:")
    shown = {}                                         # periods with a sufficient sample
    cols = st.columns(len(backtest.PERIODS))
    for col, name in zip(cols, backtest.PERIODS):
        p, label = v.periods.get(name), PERIOD_LABEL[name]
        with col:
            if p is None:
                st.info(m.UI_BT_PERIOD_NONE.format(period=label))
            elif not p.sufficient:
                st.warning(m.UI_BT_PERIOD_SMALL.format(period=label, assets=p.assets, months=p.months),
                           icon=":material/block:")
            else:
                st.success(m.UI_BT_PERIOD_HEAD.format(period=label, start=p.start, end=p.end, months=p.months,
                                                      assets=p.assets), icon=":material/check_circle:")
                shown[name] = p
    if shown:
        show_numbers(shown)
    if not v.refused:
        st.markdown(f"#### {m.UI_BT_READING}")
        st.markdown("\n".join(f"- {line}" for line in v.reading))
    st.markdown(f"#### {m.UI_BT_CRITERIA}")
    widgets.table([{m.UI_BT_COL_ANALYST: a, m.UI_BT_COL_SET: s, m.UI_BT_COL_CRIT: fmt.criterion_name(c),
                    m.UI_BT_COL_OBS: n} for a, s, c, n in v.tested])
    if v.untested:
        st.warning(m.UI_BT_UNTESTED.format(items=", ".join(f"{a}/{s}/{fmt.criterion_name(c)}" for a, s, c in v.untested)),
                   icon=":material/warning:")
    else:
        st.caption(m.UI_BT_UNTESTED_NONE)


st.title(m.UI_PAGE_TITLES["backtest"])
st.caption(m.UI_BT_CAPTION)
widgets.show_flash()

with context.connection() as conn:
    runs = backtest.list_runs(conn)
versions = backtest.config_versions()
run_labels = {r.id: m.UI_BT_OPTION.format(id=r.id, date=m.format_date(r.run_at), start=r.start, end=r.end)
              for r in runs}

tab_run, tab_runs, tab_compare = st.tabs([m.UI_BT_TAB_RUN, m.UI_BT_TAB_RUNS, m.UI_BT_TAB_COMPARE])

with tab_run:
    with st.form("bt_form", enter_to_submit=True):
        c1, c2, c3 = st.columns(3)
        start = c1.text_input(m.UI_BT_START, placeholder="2024-01", help=m.UI_BT_RANGE_HELP)
        end = c2.text_input(m.UI_BT_END, placeholder="2026-10", help=m.UI_BT_RANGE_HELP)
        split = c3.text_input(m.UI_BT_SPLIT, value=backtest.default_split() or "", help=m.UI_BT_SPLIT_HELP)
        version_labels = {None: m.UI_BT_VERSION_LIVE, **{
            v.id: m.UI_BT_VERSION_OPTION.format(date=m.format_date(v.created_at), id=v.id, files=", ".join(v.files))
            for v in versions}}
        version = st.selectbox(m.UI_BT_VERSION, list(version_labels), format_func=version_labels.get,
                               help=m.UI_BT_VERSION_HELP)
        submitted = st.form_submit_button(m.UI_BT_RUN, type="primary", icon=":material/play_arrow:")
    if submitted:
        with st.status(m.UI_BT_RUNNING, expanded=False) as status:
            with context.connection() as conn:
                result = backtest.run(conn, start.strip(), end.strip(), split.strip(), version)
            status.update(state="complete" if result.ok else "error")
        if result.ok:
            st.session_state["bt_run"] = result.run_id
            widgets.changed(True, m.UI_BT_DONE.format(message=result.message))
        else:
            st.error(m.UI_ERROR_ACTION.format(message=result.message), icon=":material/error:")
    if not runs:
        st.info(m.UI_BT_EMPTY, icon=":material/info:")
    else:
        last = st.session_state.get("bt_run", runs[0].id)
        v = _view(str(context.db_path()), last if last in run_labels else runs[0].id)
        st.subheader(run_labels[v.id])
        show_run(v)

with tab_runs:
    if not runs:
        st.info(m.UI_BT_EMPTY, icon=":material/info:")
    else:
        widgets.table([{m.UI_HIST_COL_ID: r.id, m.UI_HIST_COL_DATE: m.format_date(r.run_at),
                        m.UI_BT_COL_PERIOD: f"{fmt.month(r.start)} a {fmt.month(r.end)}",
                        m.UI_HIST_COL_HASH: r.config_hash[:12],
                        **{PERIOD_LABEL[p]: m.UI_BT_SAMPLE[r.samples[p]] for p in backtest.PERIODS}}
                       for r in runs])
        chosen = st.selectbox(m.UI_BT_SELECT, [r.id for r in runs], format_func=run_labels.get, key="bt_pick")
        show_run(_view(str(context.db_path()), chosen))

with tab_compare:
    if len(runs) < 2:
        st.info(m.UI_BT_COMPARE_NEED_TWO, icon=":material/info:")
    else:
        ids = [r.id for r in runs]
        c1, c2 = st.columns(2)
        a = c1.selectbox(m.UI_BT_COMPARE_A, ids, index=1, format_func=run_labels.get, key="bt_a")
        b = c2.selectbox(m.UI_BT_COMPARE_B, ids, index=0, format_func=run_labels.get, key="bt_b")
        with context.connection() as conn:
            cmp = backtest.compare_runs(conn, a, b)
        col_a, col_b = m.UI_BT_COL_A.format(id=a), m.UI_BT_COL_B.format(id=b)
        st.markdown(f"#### {m.UI_BT_COMPARE_METRICS}")
        widgets.table([{m.UI_BT_COL_PERIOD: PERIOD_LABEL[x.period], m.UI_BT_COL_STRATEGY: STRATEGY_LABEL[x.strategy],
                        m.UI_BT_COL_METRIC: m.UI_BT_METRIC_LABELS[x.metric],
                        col_a: metric_text(x.metric, x.a), col_b: metric_text(x.metric, x.b)} for x in cmp.metrics])
        st.markdown(f"#### {m.UI_BT_COMPARE_CONFIG}")
        if cmp.config:
            widgets.table([{m.UI_BT_COL_KEY: d.key, col_a: str(d.a if d.a is not None else m.UI_NONE),
                            col_b: str(d.b if d.b is not None else m.UI_NONE)} for d in cmp.config])
        else:
            st.success(m.UI_BT_COMPARE_CONFIG_NONE, icon=":material/check_circle:")
