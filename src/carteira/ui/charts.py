"""Altair chart builders (rendered with Streamlit's built-in st.altair_chart)."""

from __future__ import annotations

import altair as alt

from .. import messages as m
from .style import CHART, STRATEGY_STYLE


def allocation(rows: list[dict]) -> alt.Chart:
    """Grouped horizontal bars, current vs target per class.

    rows: {"classe", "serie", "valor" (percent, float), "rotulo" (formatted pt-BR)}.
    """
    series = [m.UI_SERIES_CURRENT, m.UI_SERIES_TARGET]
    return (
        alt.Chart(alt.Data(values=rows))
        .mark_bar(cornerRadiusEnd=4, height={"band": 0.8})
        .encode(
            y=alt.Y("classe:N", title=None, sort=None),
            yOffset=alt.YOffset("serie:N", sort=series),
            x=alt.X("valor:Q", title="%", axis=alt.Axis(format="d", tickCount=5),
                    scale=alt.Scale(domainMin=0)),
            color=alt.Color("serie:N", title=None, sort=series,
                            scale=alt.Scale(domain=series, range=[CHART["current"], CHART["target"]]),
                            legend=alt.Legend(orient="top")),
            tooltip=[alt.Tooltip("classe:N", title=m.UI_COL_CLASS), alt.Tooltip("serie:N", title=" "),
                     alt.Tooltip("rotulo:N", title=m.UI_COL_PCT)],
        )
        .properties(height=alt.Step(18))
    )


def budgets(rows: list[dict]) -> alt.Chart:
    """Horizontal bars of the contribution budget per class.

    rows: {"classe" (label already including the pt-BR amount), "valor" (reais, float), "rotulo"}.
    Amounts go in the axis labels (themed by Streamlit in light and dark mode), not in text marks.
    """
    return (
        alt.Chart(alt.Data(values=rows))
        .mark_bar(cornerRadiusEnd=4, color=CHART["budget"], height={"band": 0.7})
        .encode(
            y=alt.Y("classe:N", title=None, sort=None, axis=alt.Axis(labelLimit=260)),
            x=alt.X("valor:Q", title=None, axis=None, scale=alt.Scale(domainMin=0)),
            tooltip=[alt.Tooltip("classe:N", title=m.UI_COL_CLASS), alt.Tooltip("rotulo:N", title=m.UI_COL_BUDGET)],
        )
        .properties(height=alt.Step(36))
    )


def criteria_scores(rows: list[dict]) -> alt.Chart:
    """Horizontal bars of each criterion score (0-10).

    rows: {"criterio" (label), "nota" (float), "rotulo" (pt-BR score), "valor" (pt-BR value used),
           "peso" (pt-BR weight)}.
    """
    return (
        alt.Chart(alt.Data(values=rows))
        .mark_bar(cornerRadiusEnd=4, color=CHART["score"], height={"band": 0.7})
        .encode(
            y=alt.Y("criterio:N", title=None, sort=None, axis=alt.Axis(labelLimit=320)),
            x=alt.X("nota:Q", title=m.UI_COL_SCORE, scale=alt.Scale(domain=[0, 10]),
                    axis=alt.Axis(tickCount=5)),
            tooltip=[alt.Tooltip("criterio:N", title=m.UI_COL_CRITERION),
                     alt.Tooltip("rotulo:N", title=m.UI_COL_SCORE),
                     alt.Tooltip("valor:N", title=m.UI_COL_VALUE_USED),
                     alt.Tooltip("peso:N", title=m.UI_COL_WEIGHT)],
        )
        .properties(height=alt.Step(28))
    )


def score_history(rows: list[dict]) -> alt.Chart:
    """Total score of one asset across analysis runs.

    rows: {"analise" (run label, chronological), "nota" (float), "rotulo" (pt-BR score), "data" (pt-BR date)}.
    """
    return (
        alt.Chart(alt.Data(values=rows))
        .mark_line(point=True, color=CHART["history"])
        .encode(
            x=alt.X("analise:N", title=m.UI_COL_RUN, sort=None, axis=alt.Axis(labelAngle=0)),
            y=alt.Y("nota:Q", title=m.UI_COL_SCORE, scale=alt.Scale(domain=[0, 10])),
            tooltip=[alt.Tooltip("analise:N", title=m.UI_COL_RUN), alt.Tooltip("data:N", title=" "),
                     alt.Tooltip("rotulo:N", title=m.UI_COL_SCORE)],
        )
        .properties(height=240)
    )


def cumulative(rows: list[dict], strategies: list[tuple[str, str]]) -> alt.Chart:
    """Portfolio value over time, one line per strategy (color + dash + point shape).

    rows: {"mes" (YYYY-MM), "estrategia" (label), "valor" (reais, float), "rotulo" (pt-BR amount)}.
    strategies: (key, label) order; keys index STRATEGY_STYLE.
    """
    keys, labels = zip(*strategies)
    scale = {"domain": list(labels)}
    legend = alt.Legend(orient="top", columns=2, labelLimit=320)   # one merged legend: color + dash + shape
    return (
        alt.Chart(alt.Data(values=rows))
        .mark_line(point=True, strokeWidth=2)
        .encode(
            x=alt.X("mes:N", title=m.UI_BT_SERIES_MONTH, sort=None, axis=alt.Axis(labelAngle=-45)),
            y=alt.Y("valor:Q", title=m.UI_BT_SERIES_VALUE,   # pt-BR thousands separator
                    axis=alt.Axis(labelExpr="replace(format(datum.value, ',.0f'), regexp(',', 'g'), '.')")),
            color=alt.Color("estrategia:N", title=None, legend=legend,
                            scale=alt.Scale(**scale, range=[STRATEGY_STYLE[k][0] for k in keys])),
            strokeDash=alt.StrokeDash("estrategia:N", title=None, legend=legend,
                                      scale=alt.Scale(**scale, range=[STRATEGY_STYLE[k][1] for k in keys])),
            shape=alt.Shape("estrategia:N", title=None, legend=legend,
                            scale=alt.Scale(**scale, range=[STRATEGY_STYLE[k][2] for k in keys])),
            tooltip=[alt.Tooltip("mes:N", title=m.UI_BT_SERIES_MONTH),
                     alt.Tooltip("estrategia:N", title=m.UI_BT_SERIES_STRATEGY),
                     alt.Tooltip("rotulo:N", title=m.UI_BT_SERIES_VALUE)],
        )
        .properties(height=300)
    )
