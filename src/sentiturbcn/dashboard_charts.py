"""Gràfics Altair del quadre de comandament.

Reben les taules de dashboard_data ja calculades i no depenen de Streamlit.
Els colors del sentiment són fixos en tots els gràfics: blau positiu, gris
neutre i vermell negatiu (validats per a daltonisme sobre fons clar i fosc).
"""

import altair as alt
import pandas as pd

from sentiturbcn.dashboard_data import SENTIMENT_LABELS, SENTIMENT_ORDER

SENTIMENT_COLORS = {"negative": "#ec4647", "neutral": "#9c9c9c", "positive": "#257de0"}
BASELINE_COLOR = "#888888"
ROW_STEP = 28
# Els noms de tema i de districte són llargs: no s'han de retallar.
CATEGORY_AXIS = alt.Axis(labelLimit=240, title=None)

MONTH = alt.Axis(format="%m/%Y", labelAngle=-45, title=None)
TOOLTIP_COUNT = alt.Tooltip("sentiment_count:Q", title="Ressenyes", format=",d")
TOOLTIP_SHARE = alt.Tooltip("share:Q", title="Percentatge", format=".0%")
TOOLTIP_TOTAL = alt.Tooltip("review_count:Q", title="Total", format=",d")
TOOLTIP_SATISFACTION = alt.Tooltip("satisfaction:Q", title="Satisfacció", format="+.2f")


def sentiment_color(legend: bool = True) -> alt.Color:
    """Color per sentiment amb l'ordre i els colors fixos del projecte."""
    return alt.Color(
        "sentiment_label:N",
        title="Sentiment",
        scale=alt.Scale(
            domain=[SENTIMENT_LABELS[s] for s in SENTIMENT_ORDER],
            range=[SENTIMENT_COLORS[s] for s in SENTIMENT_ORDER],
        ),
        legend=alt.Legend(orient="top") if legend else None,
    )


def sentiment_split(shares: pd.DataFrame) -> alt.LayerChart:
    """Barra única amb el repartiment total del sentiment i el % a cada tram."""
    frame = shares.sort_values("sentiment_order").copy()
    frame["end"] = frame["share"].cumsum()
    frame["start"] = frame["end"] - frame["share"]
    frame["middle"] = (frame["start"] + frame["end"]) / 2
    frame["row"] = "Total"
    base = alt.Chart(frame).encode(y=alt.Y("row:N", axis=None, title=None))
    bars = base.mark_bar().encode(
        x=alt.X("start:Q", scale=alt.Scale(domain=[0, 1]), axis=None),
        x2="end:Q",
        color=sentiment_color(),
        tooltip=["sentiment_label:N", TOOLTIP_COUNT, TOOLTIP_SHARE],
    )
    labels = (
        base.transform_filter("datum.share >= 0.06")
        .mark_text(fontWeight="bold", fontSize=14)
        .encode(
            x="middle:Q",
            text=alt.Text("share:Q", format=".0%"),
            color=alt.condition(
                "datum.sentiment == 'neutral'", alt.value("#0b0b0b"), alt.value("white")
            ),
        )
    )
    return (bars + labels).properties(height=alt.Step(48))


def satisfaction_line(months: pd.DataFrame) -> alt.LayerChart:
    """Índex de satisfacció mensual sobre l'escala completa, amb la línia del 0."""
    frame = months.dropna(subset=["satisfaction"])
    line = (
        alt.Chart(frame)
        .mark_line(point=alt.OverlayMarkDef(size=64, filled=True), strokeWidth=2)
        .encode(
            x=alt.X("period_month:T", axis=MONTH),
            y=alt.Y(
                "satisfaction:Q",
                title="Satisfacció",
                scale=alt.Scale(domain=[-1, 1]),
                axis=alt.Axis(format="+.1f"),
            ),
            color=alt.value(SENTIMENT_COLORS["positive"]),
            tooltip=[
                alt.Tooltip("period_month:T", title="Mes", format="%m/%Y"),
                TOOLTIP_SATISFACTION,
                TOOLTIP_TOTAL,
            ],
        )
    )
    zero = (
        alt.Chart(pd.DataFrame({"y": [0]}))
        .mark_rule(color=BASELINE_COLOR, strokeWidth=1)
        .encode(y="y:Q")
    )
    return (zero + line).properties(height=280)


def monthly_volume(shares: pd.DataFrame) -> alt.Chart:
    """Ressenyes per mes, apilades per sentiment."""
    return (
        alt.Chart(shares)
        .mark_bar()
        .encode(
            x=alt.X("yearmonth(period_month):T", axis=MONTH),
            y=alt.Y("sentiment_count:Q", title="Ressenyes", stack="zero"),
            color=sentiment_color(),
            order=alt.Order("sentiment_order:Q"),
            tooltip=[
                alt.Tooltip("period_month:T", title="Mes", format="%m/%Y"),
                "sentiment_label:N",
                TOOLTIP_COUNT,
                TOOLTIP_SHARE,
                TOOLTIP_TOTAL,
            ],
        )
        .properties(height=280)
    )


def sentiment_by_group(shares: pd.DataFrame, column: str, title: str) -> alt.Chart:
    """Repartiment del sentiment per grup (100 %), de més a menys satisfacció."""
    order = (
        shares.drop_duplicates(column)
        .sort_values(["satisfaction", column], ascending=[False, True])[column]
        .tolist()
    )
    return (
        alt.Chart(shares)
        .mark_bar()
        .encode(
            x=alt.X(
                "share:Q",
                stack="normalize",
                title=None,
                axis=alt.Axis(format="%", tickCount=5),
            ),
            y=alt.Y(f"{column}:N", axis=CATEGORY_AXIS, sort=order),
            color=sentiment_color(),
            order=alt.Order("sentiment_order:Q"),
            tooltip=[
                alt.Tooltip(f"{column}:N", title=title),
                "sentiment_label:N",
                TOOLTIP_COUNT,
                TOOLTIP_SHARE,
                TOOLTIP_SATISFACTION,
                TOOLTIP_TOTAL,
            ],
        )
        .properties(height=alt.Step(ROW_STEP))
    )


def topic_ranking(ranking: pd.DataFrame, sentiment: str) -> alt.Chart:
    """Temes amb més ressenyes d'un sentiment, amb el color d'aquest sentiment."""
    column = f"{sentiment}_count"
    share = f"{sentiment}_share"
    return (
        alt.Chart(ranking)
        .mark_bar(color=SENTIMENT_COLORS[sentiment], cornerRadiusEnd=4)
        .encode(
            x=alt.X(
                f"{column}:Q",
                title=f"Ressenyes ({SENTIMENT_LABELS[sentiment].lower()})",
                axis=alt.Axis(tickCount=5),
            ),
            y=alt.Y("label:N", axis=CATEGORY_AXIS, sort="-x"),
            tooltip=[
                alt.Tooltip("label:N", title="Tema"),
                alt.Tooltip(f"{column}:Q", title="Ressenyes", format=",d"),
                alt.Tooltip(share, title="% del tema", format=".0%"),
                TOOLTIP_TOTAL,
            ],
        )
        .properties(height=alt.Step(ROW_STEP))
    )
