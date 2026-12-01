import dataclasses
import logging

import pandas as pd
import streamlit as st

from sentiturbcn import dashboard_charts as charts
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
    "Trimestre": st.column_config.DateColumn(format="[T]Q YYYY"),
    "Any": st.column_config.DateColumn(format="YYYY"),
}
RATE_COLUMNS = {
    "review_count": "Ressenyes",
    "satisfaction": "Satisfacció",
    "positive_share": "% positives",
    "negative_share": "% negatives",
}


def chart(figure) -> None:
    st.altair_chart(figure, width="stretch")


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
    chart(charts.sentiment_split(data.sentiment_shares(data.summarize(run.counts), [])))


def evolution_view(run: data.RunData) -> None:
    period = st.radio(
        "Agrupa per",
        list(data.PERIODS),
        format_func=data.PERIODS.get,
        horizontal=True,
        key="evolution_period",
    )
    name = data.PERIODS[period]
    periods = data.by_period(run.counts, period)
    st.subheader("Evolució de la satisfacció")
    hidden = int(periods["satisfaction"].isna().sum())
    if hidden:
        st.caption(
            f"No es mostren {hidden} períodes amb menys de {data.MIN_REVIEWS} "
            "ressenyes. Agrupar per trimestre o any en recupera."
        )
    chart(charts.satisfaction_line(periods, period))
    st.subheader(f"Ressenyes per {name.lower()} i sentiment")
    shares = data.sentiment_shares(periods, ["period_start"])
    chart(charts.period_volume(shares, period))
    with st.expander("Dades per període"):
        table(display(periods, {"period_start": name, **RATE_COLUMNS}))


def topic_chart(run: data.RunData, sentiment: str, title: str, empty: str) -> None:
    st.subheader(title)
    ranking = data.topic_ranking(run.counts, run.topics, sentiment)
    if ranking.empty:
        st.info(empty)
        return
    chart(charts.topic_ranking(ranking, sentiment))


def topics_view(run: data.RunData) -> None:
    left, right = st.columns(2)
    with left:
        topic_chart(
            run,
            "negative",
            "Motius de queixa",
            "No hi ha cap tema amb prou ressenyes negatives.",
        )
    with right:
        topic_chart(
            run,
            "positive",
            "Aspectes valorats",
            "No hi ha cap tema amb prou ressenyes positives.",
        )
    topics = data.topic_summary(run.counts, run.topics)
    st.subheader("Sentiment per tema")
    shares = data.sentiment_shares(topics, ["label"])
    if shares.empty:
        st.info("No hi ha cap tema amb prou ressenyes.")
    else:
        chart(charts.sentiment_by_group(shares, "label", "Tema"))
    st.subheader("Detall per tema")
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
    shares = data.sentiment_shares(groups, [column])
    if not shares.empty:
        chart(charts.sentiment_by_group(shares, column, label))
    table(display(groups, {column: label, **RATE_COLUMNS}))


def zones_view(run: data.RunData) -> None:
    group_view(run, "district", "Sentiment per districte", "Districte")
    left, right = st.columns(2)
    with left:
        group_view(run, "establishment_type", "Per tipus d'establiment", "Tipus")
    with right:
        group_view(run, "establishment_subtype", "Per subtipus", "Subtipus")


FILTER_PREFIX = "filter_"


def clear_filters() -> None:
    for key in [k for k in st.session_state if str(k).startswith(FILTER_PREFIX)]:
        del st.session_state[key]


def choose(column: str, label: str, run: data.RunData, names: dict) -> list:
    options = sorted(
        run.counts[column].dropna().unique(), key=lambda v: str(names.get(v, v))
    )
    return st.multiselect(
        label,
        options,
        format_func=lambda value: names.get(value, value),
        placeholder="Tots",
        # La clau inclou l'execució: una càrrega nova comença sense filtres.
        key=f"{FILTER_PREFIX}{column}_{run.run['run_id']}",
    )


def filters(run: data.RunData) -> data.RunData:
    """Mostra els filtres i retorna l'execució amb els recomptes filtrats."""
    months = data.months_between(run.counts)
    start, end = months[0], months[-1]
    period, reset = st.columns([5, 1], vertical_alignment="bottom")
    if len(months) > 1:
        start, end = period.select_slider(
            "Període",
            options=months,
            value=(start, end),
            format_func=lambda month: f"{month:%m/%Y}",
            key=f"{FILTER_PREFIX}period_{run.run['run_id']}",
        )
    reset.button("Esborra els filtres", on_click=clear_filters, width="stretch")

    topics = dict(zip(run.topics["topic_id"], run.topics["label"], strict=True))
    choices = {
        "district": ("Districte", {"unknown": data.DISTRICT_UNKNOWN_LABEL}),
        "establishment_type": ("Tipus d'establiment", data.ESTABLISHMENT_LABELS),
        "establishment_subtype": ("Subtipus", data.SUBTYPE_LABELS),
        "topic_id": ("Tema", topics),
    }
    if run.counts["language"].nunique() > 1:
        choices["language"] = ("Idioma", data.LANGUAGE_LABELS)
    selections = {}
    for column, place in zip(choices, st.columns(len(choices)), strict=True):
        label, names = choices[column]
        with place:
            selections[column] = choose(column, label, run, names)

    counts = data.filter_counts(run.counts, start=start, end=end, selections=selections)
    total = int(run.counts["review_count"].sum())
    shown = int(counts["review_count"].sum())
    if shown != total:
        st.caption(
            f"Amb els filtres actuals es mostren {shown:,} de {total:,} "
            "ressenyes.".replace(",", ".")
        )
    return dataclasses.replace(run, counts=counts)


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

filtered = filters(run)
if filtered.counts.empty:
    st.info("Cap ressenya compleix els filtres triats.")
else:
    summary, evolution, topics, zones = st.tabs(
        ["Resum", "Evolució", "Temes", "Zones i establiments"]
    )
    with summary:
        summary_view(filtered)
    with evolution:
        evolution_view(filtered)
    with topics:
        topics_view(filtered)
    with zones:
        zones_view(filtered)

st.divider()
st.caption(
    "Els sentiments i els temes els assigna un model d'intel·ligència artificial i "
    "poden contenir errors. Només es mostren dades agregades; els valors calculats "
    f"sobre menys de {data.MIN_REVIEWS} ressenyes no es mostren."
)
