"""Gràfics Altair del quadre de comandament.

Reben les taules de dashboard_data ja calculades i no depenen de Streamlit.
Els colors del sentiment són fixos en tots els gràfics: blau positiu, gris
neutre i vermell negatiu (validats per a daltonisme sobre fons clar i fosc).
"""

import altair as alt
import pandas as pd

from sentiturbcn.dashboard_data import PERIODS, SENTIMENT_LABELS, SENTIMENT_ORDER

SENTIMENT_COLORS = {"negative": "#ec4647", "neutral": "#9c9c9c", "positive": "#257de0"}
BASELINE_COLOR = "#888888"
ROW_STEP = 28
# Els noms de tema i de districte són llargs: no s'han de retallar.
CATEGORY_AXIS = alt.Axis(labelLimit=240, title=None)

# Unitat de temps de Vega-Lite i format de les dates per a cada agregació.
PERIOD_FORMATS = {
    "month": ("yearmonth", "%m/%Y"),
    "quarter": ("yearquarter", "T%q %Y"),
    "year": ("year", "%Y"),
}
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


def _period_encodings(period: str) -> tuple[alt.X, alt.Tooltip]:
    unit, date_format = PERIOD_FORMATS[period]
    axis = alt.Axis(format=date_format, labelAngle=-45, title=None)
    return (
        alt.X(f"{unit}(period_start):T", axis=axis),
        alt.Tooltip(
            f"{unit}(period_start):T", title=PERIODS[period], format=date_format
        ),
    )


def period_labels(starts: pd.Series, period: str) -> pd.Series:
    """Text de cada període: 07/2025, T3 2025 o 2025."""
    if period == "month":
        return starts.dt.strftime("%m/%Y")
    if period == "quarter":
        return "T" + starts.dt.quarter.astype(str) + " " + starts.dt.year.astype(str)
    return starts.dt.year.astype(str)


def satisfaction_line(table: pd.DataFrame, period: str = "month") -> alt.LayerChart:
    """Índex de satisfacció per període sobre l'escala completa, amb la línia del 0."""
    frame = table.dropna(subset=["satisfaction"])
    x, when = _period_encodings(period)
    line = (
        alt.Chart(frame)
        .mark_line(point=alt.OverlayMarkDef(size=64, filled=True), strokeWidth=2)
        .encode(
            x=x,
            y=alt.Y(
                "satisfaction:Q",
                title="Satisfacció",
                scale=alt.Scale(domain=[-1, 1]),
                axis=alt.Axis(format="+.1f"),
            ),
            color=alt.value(SENTIMENT_COLORS["positive"]),
            tooltip=[
                when,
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


def period_volume(shares: pd.DataFrame, period: str = "month") -> alt.Chart:
    """Ressenyes per període, apilades per sentiment.

    L'eix és ordinal perquè cada etiqueta quedi centrada sota la seva barra.
    """
    frame = shares.sort_values("period_start").copy()
    frame["period_label"] = period_labels(frame["period_start"], period)
    _, when = _period_encodings(period)
    return (
        alt.Chart(frame)
        .mark_bar()
        .encode(
            x=alt.X(
                "period_label:O",
                sort=frame["period_label"].unique().tolist(),
                axis=alt.Axis(labelAngle=-45, labelOverlap=True, title=None),
            ),
            y=alt.Y("sentiment_count:Q", title="Ressenyes", stack="zero"),
            color=sentiment_color(),
            order=alt.Order("sentiment_order:Q"),
            tooltip=[
                when,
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
