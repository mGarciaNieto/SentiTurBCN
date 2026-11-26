import logging

import pandas as pd
import streamlit as st

from sentiturbcn import dashboard_data as data
from sentiturbcn.indicators_db import connect

st.set_page_config(page_title="SentiTurBCN", layout="wide")


logger = logging.getLogger(__name__)


# Una execució no canvia un cop carregada: es desa per run_id i, en cada
# visita, només es consulta quina és la més recent.
@st.cache_data(max_entries=4, show_spinner="Carregant indicadors...")
def run_data(_connection, run_id: int) -> data.RunData | None:
    return data.load_run(_connection, run_id)


def latest_run() -> data.RunData | None:
    with connect() as connection:
        run_id = data.latest_run_id(connection)
        return None if run_id is None else run_data(connection, run_id)


def percent(value: float | None) -> str:
    return "—" if value is None or pd.isna(value) else f"{value:.0%}"


def signed(value: float | None) -> str:
    return "—" if value is None or pd.isna(value) else f"{value:+.2f}"


def display(table: pd.DataFrame, columns: dict[str, str]) -> pd.DataFrame:
    """Selecciona i reanomena columnes; els percentatges passen a 0-100."""
    table = data.with_labels(table)[list(columns)].copy()
    for column in table.columns:
        if column.endswith("_share"):
            table[column] = table[column] * 100
    return table.rename(columns=columns)


NUMBER_FORMATS = {
    "Satisfacció": st.column_config.NumberColumn(format="%+.2f"),
    "% positives": st.column_config.NumberColumn(format="%.0f %%"),
    "% negatives": st.column_config.NumberColumn(format="%.0f %%"),
    "Mes": st.column_config.DateColumn(format="MM/YYYY"),
}
RATE_COLUMNS = {
    "review_count": "Ressenyes",
    "satisfaction": "Satisfacció",
    "positive_share": "% positives",
    "negative_share": "% negatives",
}


def table(frame: pd.DataFrame) -> None:
    st.dataframe(
        frame,
        hide_index=True,
        width="stretch",
        column_config={k: v for k, v in NUMBER_FORMATS.items() if k in frame},
    )


def summary_view(run: data.RunData) -> None:
    total = data.summarize(run.counts).iloc[0]
    columns = st.columns(4)
    columns[0].metric(
        "Ressenyes analitzades", f"{int(total['review_count']):,}".replace(",", ".")
    )
    columns[1].metric(
        "Índex de satisfacció",
        signed(total["satisfaction"]),
        help="(positives − negatives) / total, entre −1 i +1.",
    )
    columns[2].metric("Ressenyes negatives", percent(total["negative_share"]))
    columns[3].metric(
        "Ressenyes sense tema",
        percent(data.outlier_share(run.counts)),
        help="Criteri d'acceptació: menys del 30 %.",
    )

    st.subheader("Distribució del sentiment")
    shares = pd.DataFrame(
        {
            "Sentiment": ["Positiu", "Neutre", "Negatiu"],
            "Ressenyes": [
                total["positive_count"],
                total["neutral_count"],
                total["negative_count"],
            ],
        }
    )
    st.bar_chart(shares, x="Sentiment", y="Ressenyes", horizontal=True)


def evolution_view(run: data.RunData) -> None:
    months = data.monthly(run.counts)
    st.subheader("Evolució de la satisfacció")
    st.line_chart(
        months.rename(columns={"period_month": "Mes", "satisfaction": "Satisfacció"}),
        x="Mes",
        y="Satisfacció",
    )
    st.subheader("Ressenyes per mes")
    st.bar_chart(
        months.rename(columns={"period_month": "Mes", "review_count": "Ressenyes"}),
        x="Mes",
        y="Ressenyes",
    )
    with st.expander("Dades mensuals"):
        table(display(months, {"period_month": "Mes", **RATE_COLUMNS}))


def topic_chart(ranking: pd.DataFrame, column: str, title: str, empty: str) -> None:
    st.subheader(title)
    if ranking.empty:
        st.info(empty)
        return
    chart = ranking.rename(columns={"label": "Tema", column: "Ressenyes"})
    st.bar_chart(chart, x="Tema", y="Ressenyes", horizontal=True, sort="-Ressenyes")


def topics_view(run: data.RunData) -> None:
    left, right = st.columns(2)
    with left:
        topic_chart(
            data.topic_ranking(run.counts, run.topics, "negative"),
            "negative_count",
            "Motius de queixa",
            "No hi ha cap tema amb prou ressenyes negatives.",
        )
    with right:
        topic_chart(
            data.topic_ranking(run.counts, run.topics, "positive"),
            "positive_count",
            "Aspectes valorats",
            "No hi ha cap tema amb prou ressenyes positives.",
        )
    st.subheader("Detall per tema")
    topics = data.topic_summary(run.counts, run.topics)
    topics["keywords"] = topics["keywords"].map(
        lambda words: ", ".join(words) if isinstance(words, list) else ""
    )
    table(
        display(
            topics.sort_values("review_count", ascending=False),
            {"label": "Tema", "keywords": "Paraules clau", **RATE_COLUMNS},
        )
    )


def group_view(run: data.RunData, column: str, title: str, label: str) -> None:
    st.subheader(title)
    groups = data.with_labels(data.summarize(run.counts, [column]))
    groups = groups.sort_values("satisfaction", ascending=False, na_position="last")
    chart = groups.dropna(subset=["satisfaction"])
    chart = chart.rename(columns={column: label, "satisfaction": "Satisfacció"})
    st.bar_chart(chart, x=label, y="Satisfacció", horizontal=True, sort="-Satisfacció")
    table(display(groups, {column: label, **RATE_COLUMNS}))


def zones_view(run: data.RunData) -> None:
    group_view(run, "district", "Satisfacció per districte", "Districte")
    left, right = st.columns(2)
    with left:
        group_view(run, "establishment_type", "Per tipus d'establiment", "Tipus")
    with right:
        group_view(run, "establishment_subtype", "Per subtipus", "Subtipus")


def run_caption(run: data.RunData) -> str:
    sources = ", ".join(
        f"{row.data_source} ({row.source_capture_date:%d/%m/%Y})"
        if pd.notna(row.source_capture_date)
        else row.data_source
        for row in run.sources.itertuples()
    )
    return (
        f"Execució {run.run['run_id']} del "
        f"{run.run['created_at']:%d/%m/%Y %H:%M} · Fonts: {sources} · "
        f"Sentiment: {run.run['sentiment_model']} · "
        f"Embeddings: {run.run['embedding_model']}"
    )


st.title("SentiTurBCN")
st.caption("Indicadors agregats de les ressenyes d'allotjaments turístics de Barcelona")

try:
    run = latest_run()
except Exception:
    # El detall (servidor, usuari...) només va al registre del contenidor.
    logger.exception("No s'han pogut llegir els indicadors.")
    st.error(
        "No es pot connectar a la base de dades d'indicadors. "
        "Reviseu les variables POSTGRES_* del fitxer .env i el registre del "
        "servei (docker compose logs dashboard)."
    )
    st.stop()

if run is None or run.counts.empty:
    st.warning("Encara no hi ha cap execució carregada a la base de dades.")
    st.stop()

if run.is_synthetic:
    st.warning("Dades artificials: aquesta execució no correspon a ressenyes reals.")
st.caption(run_caption(run))

summary, evolution, topics, zones = st.tabs(
    ["Resum", "Evolució", "Temes", "Zones i establiments"]
)
with summary:
    summary_view(run)
with evolution:
    evolution_view(run)
with topics:
    topics_view(run)
with zones:
    zones_view(run)

st.divider()
st.caption(
    "Els sentiments i els temes els assigna un model d'intel·ligència artificial i "
    "poden contenir errors. Només es mostren dades agregades; els valors calculats "
    f"sobre menys de {data.MIN_REVIEWS} ressenyes no es mostren."
)
