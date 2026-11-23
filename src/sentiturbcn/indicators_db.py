"""Càrrega dels indicadors agregats a PostgreSQL en una sola transacció."""

import os
from collections import Counter
from collections.abc import Mapping
from datetime import date

import pyarrow as pa

from sentiturbcn.indicators import OUTLIER_TOPIC, REVIEW_COUNTS_SCHEMA

TOPIC_COLUMNS = ("topic_id", "label", "keywords")
ENV_KEYS = {
    "host": "POSTGRES_HOST",
    "port": "POSTGRES_PORT",
    "dbname": "POSTGRES_DB",
    "user": "POSTGRES_USER",
    "password": "POSTGRES_PASSWORD",
    "sslmode": "POSTGRES_SSLMODE",
}


def connection_settings(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """Llegeix la connexió de les variables POSTGRES_* (fitxer .env via Docker)."""
    environ = os.environ if environ is None else environ
    missing = [name for name in ENV_KEYS.values() if not environ.get(name)]
    if missing:
        raise ValueError(f"Falten variables d'entorn: {', '.join(missing)}.")
    return {key: environ[name] for key, name in ENV_KEYS.items()}


def connect(environ: Mapping[str, str] | None = None):
    """Obre una connexió psycopg amb la configuració de l'entorn."""
    import psycopg

    return psycopg.connect(**connection_settings(environ))


def _topic_rows(topics: pa.Table) -> list[tuple[int, str, list[str], bool]]:
    missing = [name for name in TOPIC_COLUMNS if name not in topics.column_names]
    if missing:
        raise ValueError(f"Falten columnes als temes: {', '.join(missing)}.")
    rows = []
    for row in topics.select(TOPIC_COLUMNS).to_pylist():
        if type(row["topic_id"]) is not int or row["topic_id"] < OUTLIER_TOPIC:
            raise ValueError("Hi ha temes absents o no vàlids.")
        if not (row["label"] or "").strip():
            raise ValueError(f"El tema {row['topic_id']} no té etiqueta.")
        keywords = list(row["keywords"] or [])
        rows.append(
            (row["topic_id"], row["label"], keywords, row["topic_id"] == OUTLIER_TOPIC)
        )
    if len({row[0] for row in rows}) != len(rows):
        raise ValueError("Els identificadors dels temes no són únics.")
    return rows


def prepare_run(
    review_counts: pa.Table,
    topics: pa.Table,
    *,
    capture_dates: Mapping[str, date | None] | None = None,
) -> dict:
    """Valida les entrades i retorna les files a inserir, sense run_id."""
    if review_counts.schema != REVIEW_COUNTS_SCHEMA:
        raise ValueError("Els recomptes no segueixen REVIEW_COUNTS_SCHEMA.")
    if review_counts.num_rows == 0:
        raise ValueError("No hi ha recomptes per carregar.")
    topic_rows = _topic_rows(topics)
    counts = review_counts.to_pylist()
    unknown_topics = {row["topic_id"] for row in counts} - {
        row[0] for row in topic_rows
    }
    if unknown_topics:
        raise ValueError(f"Falten temes a la taula de temes: {sorted(unknown_topics)}.")

    per_source = Counter()
    for row in counts:
        per_source[row["data_source"]] += row["review_count"]
    capture_dates = capture_dates or {}
    unknown_sources = capture_dates.keys() - per_source.keys()
    if unknown_sources:
        raise ValueError(f"Fonts sense recomptes: {sorted(unknown_sources)}.")

    return {
        "review_count": sum(per_source.values()),
        "sources": [
            (source, capture_dates.get(source), total)
            for source, total in sorted(per_source.items())
        ],
        "topics": topic_rows,
        "review_counts": [tuple(row.values()) for row in counts],
    }


def load_run(
    connection,
    review_counts: pa.Table,
    topics: pa.Table,
    *,
    sentiment_model: str,
    embedding_model: str,
    capture_dates: Mapping[str, date | None] | None = None,
) -> int:
    """Afegeix una execució completa i retorna el seu run_id.

    Tot es fa en una transacció: si una fila falla, no es desa res.
    """
    run = prepare_run(review_counts, topics, capture_dates=capture_dates)
    columns = ", ".join(REVIEW_COUNTS_SCHEMA.names)
    placeholders = ", ".join(["%s"] * len(REVIEW_COUNTS_SCHEMA.names))
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO indicators.pipeline_run"
            " (review_count, sentiment_model, embedding_model)"
            " VALUES (%s, %s, %s) RETURNING run_id",
            (run["review_count"], sentiment_model, embedding_model),
        )
        run_id = cursor.fetchone()[0]
        cursor.executemany(
            "INSERT INTO indicators.run_source"
            " (run_id, data_source, source_capture_date, review_count)"
            " VALUES (%s, %s, %s, %s)",
            [(run_id, *row) for row in run["sources"]],
        )
        cursor.executemany(
            "INSERT INTO indicators.topic (run_id, topic_id, label, keywords,"
            " is_outlier) VALUES (%s, %s, %s, %s, %s)",
            [(run_id, *row) for row in run["topics"]],
        )
        cursor.executemany(
            f"INSERT INTO indicators.review_counts (run_id, {columns})"
            f" VALUES (%s, {placeholders})",
            [(run_id, *row) for row in run["review_counts"]],
        )
    return run_id
