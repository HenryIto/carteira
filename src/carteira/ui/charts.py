"""Altair chart builders (rendered with Streamlit's built-in st.altair_chart)."""

from __future__ import annotations

import altair as alt

from .. import messages as m
from .style import CHART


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
