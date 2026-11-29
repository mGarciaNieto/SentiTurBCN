"""Lectura i càlcul dels indicadors que mostra el quadre de comandament.

Només llegeix l'esquema ``indicators`` de PostgreSQL. Els càlculs segueixen
docs/contracte_indicadors.md i no depenen de Streamlit, per poder-los provar.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass

import pandas as pd

from sentiturbcn.indicators import OUTLIER_TOPIC, REVIEW_COUNTS_SCHEMA

# El contracte no permet mostrar valors calculats sobre menys ressenyes.
MIN_REVIEWS = 5
COUNT_COLUMNS = ["review_count", "positive_count", "neutral_count", "negative_count"]
SYNTHETIC_MODEL = "synthetic"

ESTABLISHMENT_LABELS = {
    "tourist_apartment": "Apartament turístic",
    "hotel": "Hotel",
    "unknown": "Desconegut",
}
SUBTYPE_LABELS = {
    "entire_home": "Habitatge sencer",
    "private_room": "Habitació privada",
    "shared_room": "Habitació compartida",
    "hotel_room": "Habitació d'hotel",
    "unknown": "Desconegut",
}
LANGUAGE_LABELS = {"en": "Anglès", "es": "Castellà", "ca": "Català"}
# Ordre de lectura als gràfics: d'esquerra (negatiu) a dreta (positiu).
SENTIMENT_ORDER = ("negative", "neutral", "positive")
SENTIMENT_LABELS = {"negative": "Negatiu", "neutral": "Neutre", "positive": "Positiu"}
DISTRICT_UNKNOWN_LABEL = "Desconegut"
# Agregacions temporals: etiqueta i freqüència de pandas.
PERIODS = {"month": "Mes", "quarter": "Trimestre", "year": "Any"}
PERIOD_FREQUENCIES = {"month": "M", "quarter": "Q", "year": "Y"}
FILTER_COLUMNS = (
    "district",
    "establishment_type",
    "establishment_subtype",
    "topic_id",
    "language",
)


@dataclass(frozen=True)
class RunData:
    """Dades d'una execució del pipeline, tal com són a PostgreSQL."""

    run: dict
    sources: pd.DataFrame
    topics: pd.DataFrame
    counts: pd.DataFrame

    @property
    def is_synthetic(self) -> bool:
        return SYNTHETIC_MODEL in (
            self.run["sentiment_model"],
            self.run["embedding_model"],
        )


def _frame(cursor, sql: str, params: tuple, columns: list[str]) -> pd.DataFrame:
    cursor.execute(sql, params)
    return pd.DataFrame(cursor.fetchall(), columns=columns)


RUN_COLUMNS = (
    "run_id",
    "created_at",
    "review_count",
    "sentiment_model",
    "embedding_model",
)


def latest_run_id(connection) -> int | None:
    """Identificador de l'execució més recent (vista ``latest_run``), si n'hi ha.

    És una consulta lleugera: permet llegir les dades només quan canvia l'execució.
    """
    with connection.cursor() as cursor:
        cursor.execute("SELECT run_id FROM indicators.latest_run")
        row = cursor.fetchone()
    return None if row is None else row[0]


def load_run(connection, run_id: int) -> RunData | None:
    """Llegeix una execució completa, o None si no existeix.

    Les execucions no es modifiquen un cop carregades, de manera que el resultat
    es pot desar en memòria cau per ``run_id``.
    """
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT {', '.join(RUN_COLUMNS)} FROM indicators.pipeline_run"
            " WHERE run_id = %s",
            (run_id,),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        run = dict(zip(RUN_COLUMNS, row, strict=True))
        params = (run["run_id"],)
        sources = _frame(
            cursor,
            "SELECT data_source, source_capture_date, review_count"
            " FROM indicators.run_source WHERE run_id = %s ORDER BY data_source",
            params,
            ["data_source", "source_capture_date", "review_count"],
        )
        topics = _frame(
            cursor,
            "SELECT topic_id, label, keywords, is_outlier"
            " FROM indicators.topic WHERE run_id = %s ORDER BY topic_id",
            params,
            ["topic_id", "label", "keywords", "is_outlier"],
        )
        names = REVIEW_COUNTS_SCHEMA.names
        counts = _frame(
            cursor,
            f"SELECT {', '.join(names)} FROM indicators.review_counts"
            " WHERE run_id = %s",
            params,
            names,
        )
    counts["period_month"] = pd.to_datetime(counts["period_month"])
    return RunData(run=run, sources=sources, topics=topics, counts=counts)


def _add_rates(table: pd.DataFrame) -> pd.DataFrame:
    """Afegeix satisfacció i percentatges; buits si hi ha menys de MIN_REVIEWS."""
    table = table.copy()
    total = table["review_count"].astype(float)
    enough = table["review_count"] >= MIN_REVIEWS
    rates = {
        "satisfaction": (table["positive_count"] - table["negative_count"]) / total,
        "positive_share": table["positive_count"] / total,
        "neutral_share": table["neutral_count"] / total,
        "negative_share": table["negative_count"] / total,
    }
    for name, values in rates.items():
        table[name] = values.where(enough)
    return table


def summarize(counts: pd.DataFrame, by: list[str] | None = None) -> pd.DataFrame:
    """Suma els recomptes per les columnes ``by`` i calcula els indicadors.

    Sense ``by`` retorna una sola fila amb el total.
    """
    if by:
        table = counts.groupby(by, as_index=False, dropna=False)[COUNT_COLUMNS].sum()
    else:
        table = counts[COUNT_COLUMNS].sum().to_frame().T
    return _add_rates(table.astype({column: int for column in COUNT_COLUMNS}))


def topic_summary(counts: pd.DataFrame, topics: pd.DataFrame) -> pd.DataFrame:
    """Indicadors per tema, sense el grup de ressenyes sense tema."""
    table = summarize(counts[counts["topic_id"] != OUTLIER_TOPIC], ["topic_id"])
    labels = topics[["topic_id", "label", "keywords"]]
    return table.merge(labels, on="topic_id", how="left")


def topic_ranking(
    counts: pd.DataFrame,
    topics: pd.DataFrame,
    sentiment: str,
    *,
    limit: int = 10,
) -> pd.DataFrame:
    """Temes amb més ressenyes del sentiment donat (motius de queixa o valorats).

    Exclou els temes amb menys de MIN_REVIEWS ressenyes d'aquest sentiment.
    """
    column = f"{sentiment}_count"
    if column not in COUNT_COLUMNS:
        raise ValueError(f"Sentiment no vàlid: {sentiment}.")
    table = topic_summary(counts, topics)
    table = table[table[column] >= MIN_REVIEWS]
    return table.sort_values([column, "topic_id"], ascending=[False, True]).head(limit)


def outlier_share(counts: pd.DataFrame) -> float | None:
    """Percentatge de ressenyes sense tema, o None si n'hi ha massa poques."""
    total = int(counts["review_count"].sum())
    if total < MIN_REVIEWS:
        return None
    outliers = counts.loc[counts["topic_id"] == OUTLIER_TOPIC, "review_count"].sum()
    return float(outliers) / total


def by_period(counts: pd.DataFrame, period: str = "month") -> pd.DataFrame:
    """Indicadors per mes, trimestre o any, ordenats cronològicament.

    ``period_start`` és el primer dia de cada període.
    """
    if period not in PERIODS:
        raise ValueError(f"Període no vàlid: {period}.")
    starts = (
        counts["period_month"].dt.to_period(PERIOD_FREQUENCIES[period]).dt.start_time
    )
    table = summarize(counts.assign(period_start=starts), ["period_start"])
    return table.sort_values("period_start", ignore_index=True)


def months_between(counts: pd.DataFrame) -> list[pd.Timestamp]:
    """Tots els mesos entre el primer i l'últim dels recomptes, inclosos."""
    if counts.empty:
        return []
    months = pd.date_range(
        counts["period_month"].min(), counts["period_month"].max(), freq="MS"
    )
    return list(months)


def filter_counts(
    counts: pd.DataFrame,
    *,
    start: pd.Timestamp | None = None,
    end: pd.Timestamp | None = None,
    selections: Mapping[str, Collection] | None = None,
) -> pd.DataFrame:
    """Recomptes dels mesos ``start`` a ``end`` (inclosos) amb els valors triats.

    Una selecció buida no filtra aquella columna.
    """
    keep = pd.Series(True, index=counts.index)
    if start is not None:
        keep &= counts["period_month"] >= start
    if end is not None:
        keep &= counts["period_month"] <= end
    for column, values in (selections or {}).items():
        if column not in FILTER_COLUMNS:
            raise ValueError(f"Filtre no vàlid: {column}.")
        if values:
            keep &= counts[column].isin(list(values))
    return counts[keep]


def sentiment_shares(table: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """Passa una taula de ``summarize`` a una fila per grup i sentiment.

    Omet els grups amb menys de MIN_REVIEWS ressenyes. Conserva el total i la
    satisfacció del grup per poder-los mostrar al detall de cada barra.
    """
    table = table.dropna(subset=["satisfaction"])
    parts = []
    for order, sentiment in enumerate(SENTIMENT_ORDER):
        part = table[[*by, "review_count", "satisfaction"]].copy()
        part["sentiment"] = sentiment
        part["sentiment_label"] = SENTIMENT_LABELS[sentiment]
        part["sentiment_order"] = order
        part["sentiment_count"] = table[f"{sentiment}_count"]
        part["share"] = table[f"{sentiment}_share"]
        parts.append(part)
    return pd.concat(parts, ignore_index=True)


def with_labels(table: pd.DataFrame) -> pd.DataFrame:
    """Tradueix els codis del contracte a etiquetes per mostrar."""
    table = table.copy()
    replacements = {
        "establishment_type": ESTABLISHMENT_LABELS,
        "establishment_subtype": SUBTYPE_LABELS,
        "language": LANGUAGE_LABELS,
        "district": {"unknown": DISTRICT_UNKNOWN_LABEL},
    }
    for column, labels in replacements.items():
        if column in table.columns:
            table[column] = table[column].map(
                lambda value, m=labels: m.get(value, value)
            )
    return table
