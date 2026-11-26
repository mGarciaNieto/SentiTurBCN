"""Indicadors sintètics per desenvolupar i provar el quadre de comandament.

Genera ressenyes artificials (sense text), les agrega amb
``aggregate_review_counts`` i, amb ``--load``, les carrega a PostgreSQL com una
execució més. L'execució queda marcada amb el model ``synthetic``.
"""

import argparse
import json
import random
from datetime import date

import pyarrow as pa

from sentiturbcn.indicators import (
    OUTLIER_TOPIC,
    SENTIMENTS,
    aggregate_review_counts,
)

SYNTHETIC_MODEL = "synthetic"
DATA_SOURCE = "inside_airbnb_bcn"

# Districte i desplaçament del pes negatiu (valors inventats).
DISTRICTS = {
    "Ciutat Vella": 0.10,
    "Eixample": 0.0,
    "Sants-Montjuïc": 0.03,
    "Les Corts": -0.03,
    "Sarrià-Sant Gervasi": -0.05,
    "Gràcia": -0.02,
    "Horta-Guinardó": 0.0,
    "Nou Barris": 0.04,
    "Sant Andreu": 0.0,
    "Sant Martí": 0.02,
}
ROOM_TYPES = {
    "Entire home/apt": 0.62,
    "Private room": 0.33,
    "Hotel room": 0.03,
    "Shared room": 0.02,
}
# Tema: (etiqueta, paraules clau, pes, desplaçament del pes negatiu).
TOPICS = {
    OUTLIER_TOPIC: ("Sense tema", [], 0.18, 0.0),
    0: ("Ubicació", ["location", "metro", "beach", "walk"], 0.20, -0.08),
    1: ("Amfitrió i comunicació", ["host", "helpful", "responsive"], 0.16, -0.05),
    2: ("Neteja", ["clean", "dirty", "towels", "bathroom"], 0.12, 0.08),
    3: ("Soroll", ["noise", "street", "loud", "night"], 0.08, 0.25),
    4: ("Relació qualitat-preu", ["price", "value", "worth"], 0.09, 0.05),
    5: ("Entrada i sortida", ["checkin", "keys", "late", "luggage"], 0.07, 0.10),
    6: ("Equipament", ["kitchen", "wifi", "air", "bed"], 0.10, 0.06),
}
FIRST_MONTH = date(2023, 1, 1)
MONTHS = 44


def _month(index: int) -> date:
    year, month = divmod(FIRST_MONTH.month - 1 + index, 12)
    return date(FIRST_MONTH.year + year, month + 1, 1)


def _pick(rng: random.Random, weights: dict) -> object:
    return rng.choices(list(weights), weights=list(weights.values()))[0]


def synthetic_reviews(
    reviews: int = 5000, *, seed: int = 42, languages: tuple[str, ...] = ("en",)
) -> tuple[pa.Table, pa.Table]:
    """Retorna silver i resultats artificials que es relacionen per review_id."""
    if reviews < 1:
        raise ValueError("Cal com a mínim una ressenya.")
    rng = random.Random(seed)
    topic_weights = {topic: values[2] for topic, values in TOPICS.items()}
    month_weights = {
        index: 1.6 if _month(index).month in (6, 7, 8) else 1.0
        for index in range(MONTHS)
    }
    silver, results = [], []
    for number in range(reviews):
        # Més ressenyes a l'estiu i un lleuger empitjorament amb el temps.
        index = _pick(rng, month_weights)
        month = _month(index)
        district = _pick(rng, {name: 1.0 for name in DISTRICTS})
        topic = _pick(rng, topic_weights)
        negative = max(
            0.02, 0.14 + DISTRICTS[district] + TOPICS[topic][3] + index * 0.001
        )
        sentiment = rng.choices(
            SENTIMENTS, weights=[1 - negative - 0.1, 0.1, negative]
        )[0]
        review_id = f"synthetic-{number:06d}"
        silver.append(
            {
                "review_id": review_id,
                "review_date": month.replace(day=rng.randint(1, 28)),
                "language": rng.choice(languages),
                "district": district if rng.random() > 0.01 else None,
                "room_type": _pick(rng, ROOM_TYPES),
            }
        )
        results.append(
            {"review_id": review_id, "sentiment": sentiment, "topic_id": topic}
        )
    silver_table = pa.Table.from_pylist(
        silver,
        schema=pa.schema(
            [
                ("review_id", pa.string()),
                ("review_date", pa.date32()),
                ("language", pa.string()),
                ("district", pa.string()),
                ("room_type", pa.string()),
            ]
        ),
    )
    results_table = pa.Table.from_pylist(
        results,
        schema=pa.schema(
            [
                ("review_id", pa.string()),
                ("sentiment", pa.string()),
                ("topic_id", pa.int32()),
            ]
        ),
    )
    return silver_table, results_table


def synthetic_topics() -> pa.Table:
    """Taula de temes amb etiquetes, com la que produirà T14."""
    return pa.Table.from_pylist(
        [
            {"topic_id": topic, "label": values[0], "keywords": values[1]}
            for topic, values in TOPICS.items()
        ],
        schema=pa.schema(
            [
                ("topic_id", pa.int32()),
                ("label", pa.string()),
                ("keywords", pa.list_(pa.string())),
            ]
        ),
    )


def synthetic_review_counts(
    reviews: int = 5000, *, seed: int = 42, languages: tuple[str, ...] = ("en",)
) -> pa.Table:
    silver, results = synthetic_reviews(reviews, seed=seed, languages=languages)
    return aggregate_review_counts(silver, results, data_source=DATA_SOURCE)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviews", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--languages", default="en", help="Per exemple en,es,ca.")
    parser.add_argument(
        "--load", action="store_true", help="Carrega a PostgreSQL (POSTGRES_*)."
    )
    args = parser.parse_args()
    languages = tuple(filter(None, map(str.strip, args.languages.split(","))))
    counts = synthetic_review_counts(args.reviews, seed=args.seed, languages=languages)
    report = {"reviews": args.reviews, "review_count_rows": counts.num_rows}
    if args.load:
        from sentiturbcn.indicators_db import connect, load_run

        with connect() as connection:
            report["run_id"] = load_run(
                connection,
                counts,
                synthetic_topics(),
                sentiment_model=SYNTHETIC_MODEL,
                embedding_model=SYNTHETIC_MODEL,
            )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
