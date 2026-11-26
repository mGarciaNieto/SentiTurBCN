"""Agregació dels resultats per ressenya en recomptes per a PostgreSQL."""

from collections import Counter
from datetime import date

import pyarrow as pa

LANGUAGES = ("en", "es", "ca")
SENTIMENTS = ("positive", "neutral", "negative")
OUTLIER_TOPIC = -1
UNKNOWN = "unknown"

# Traducció dels camps propis de cada font al vocabulari comú del contracte.
ESTABLISHMENT_MAPPING = {
    "inside_airbnb_bcn": {
        "Entire home/apt": ("tourist_apartment", "entire_home"),
        "Private room": ("tourist_apartment", "private_room"),
        "Shared room": ("tourist_apartment", "shared_room"),
        "Hotel room": ("hotel", "hotel_room"),
    },
}

SILVER_COLUMNS = ("review_id", "review_date", "language", "district", "room_type")
RESULT_COLUMNS = ("review_id", "sentiment", "topic_id")

REVIEW_COUNTS_SCHEMA = pa.schema(
    [
        pa.field("period_month", pa.date32(), nullable=False),
        pa.field("data_source", pa.string(), nullable=False),
        pa.field("district", pa.string(), nullable=False),
        pa.field("establishment_type", pa.string(), nullable=False),
        pa.field("establishment_subtype", pa.string(), nullable=False),
        pa.field("language", pa.string(), nullable=False),
        pa.field("topic_id", pa.int32(), nullable=False),
        pa.field("review_count", pa.int32(), nullable=False),
        pa.field("positive_count", pa.int32(), nullable=False),
        pa.field("neutral_count", pa.int32(), nullable=False),
        pa.field("negative_count", pa.int32(), nullable=False),
    ]
)


def classify_establishment(data_source: str, room_type: str | None) -> tuple[str, str]:
    """Retorna el tipus i el subtipus d'establiment d'un valor d'origen."""
    if data_source not in ESTABLISHMENT_MAPPING:
        raise ValueError(f"La font {data_source} no té taula de traducció.")
    return ESTABLISHMENT_MAPPING[data_source].get(room_type, (UNKNOWN, UNKNOWN))


def _require_columns(table: pa.Table, columns: tuple[str, ...], name: str) -> None:
    missing = [column for column in columns if column not in table.column_names]
    if missing:
        raise ValueError(f"Falten columnes {name}: {', '.join(missing)}.")


def _results_by_review(results: pa.Table) -> dict[str, tuple[str, int]]:
    _require_columns(results, RESULT_COLUMNS, "als resultats")
    rows = results.select(RESULT_COLUMNS).to_pylist()
    by_review = {}
    for row in rows:
        if row["sentiment"] not in SENTIMENTS:
            raise ValueError("Hi ha sentiments absents o no reconeguts.")
        if type(row["topic_id"]) is not int or row["topic_id"] < OUTLIER_TOPIC:
            raise ValueError("Hi ha temes absents o no vàlids.")
        by_review[row["review_id"]] = (row["sentiment"], row["topic_id"])
    if None in by_review or len(by_review) != len(rows):
        raise ValueError("Els identificadors dels resultats no són únics.")
    return by_review


def aggregate_review_counts(
    silver: pa.Table, results: pa.Table, *, data_source: str
) -> pa.Table:
    """Compta les ressenyes per grup i sentiment, sense textos ni identificadors.

    Les ressenyes d'idiomes no tractats es descarten. Totes les altres han de
    tenir un resultat de sentiment i tema.
    """
    _require_columns(silver, SILVER_COLUMNS, "a silver")
    by_review = _results_by_review(results)
    reviews = silver.select(SILVER_COLUMNS).to_pylist()
    if len({row["review_id"] for row in reviews}) != len(reviews):
        raise ValueError("Els identificadors de ressenya no són únics.")
    if by_review.keys() - {row["review_id"] for row in reviews}:
        raise ValueError("Hi ha resultats de ressenyes que no són a silver.")

    counts: dict[tuple, Counter] = {}
    for row in reviews:
        if row["language"] not in LANGUAGES:
            continue
        if row["review_id"] not in by_review:
            raise ValueError("Hi ha ressenyes sense resultat de sentiment i tema.")
        if not isinstance(row["review_date"], date):
            raise ValueError("Hi ha ressenyes sense data.")
        sentiment, topic_id = by_review[row["review_id"]]
        district = (row["district"] or "").strip() or UNKNOWN
        key = (
            row["review_date"].replace(day=1),
            data_source,
            district,
            *classify_establishment(data_source, row["room_type"]),
            row["language"],
            topic_id,
        )
        counts.setdefault(key, Counter())[sentiment] += 1

    names = REVIEW_COUNTS_SCHEMA.names
    rows = [
        dict(zip(names[:7], key, strict=True))
        | {"review_count": sum(group.values())}
        | {f"{sentiment}_count": group[sentiment] for sentiment in SENTIMENTS}
        for key, group in sorted(counts.items())
    ]
    return pa.Table.from_pylist(rows, schema=REVIEW_COUNTS_SCHEMA)
