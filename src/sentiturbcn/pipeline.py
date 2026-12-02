"""Integra els resultats per ressenya, calcula els indicadors i permet carregar-los."""

import argparse
import json
from datetime import date
from pathlib import Path

import pyarrow as pa
from deltalake.exceptions import DeltaError

from sentiturbcn import indicators_db
from sentiturbcn.indicators import aggregate_review_counts
from sentiturbcn.integration import build_gold, read_local_table
from sentiturbcn.storage import write_local_parquet


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--silver", type=Path, required=True)
    parser.add_argument("--sentiments", type=Path, required=True)
    parser.add_argument("--review-topics", type=Path, required=True)
    parser.add_argument("--data-source", default="inside_airbnb_bcn")
    parser.add_argument(
        "--topic-catalog", type=Path, help="Catàleg de temes etiquetats (T14)."
    )
    parser.add_argument("--gold-output", type=Path, help="Desa Gold en un Parquet nou.")

    postgres = parser.add_argument_group("Càrrega a PostgreSQL")
    postgres.add_argument("--load", action="store_true")
    postgres.add_argument(
        "--capture-date",
        type=date.fromisoformat,
        help="Data de la captura (AAAA-MM-DD).",
    )
    postgres.add_argument("--sentiment-model")
    postgres.add_argument("--embedding-model")
    args = parser.parse_args()

    if args.load and not (
        args.topic_catalog
        and (args.sentiment_model or "").strip()
        and (args.embedding_model or "").strip()
    ):
        parser.error(
            "--load requereix --topic-catalog, --sentiment-model i --embedding-model."
        )

    capture_dates = (
        {args.data_source: args.capture_date} if args.capture_date is not None else None
    )
    try:
        silver = read_local_table(args.silver)
        sentiments = read_local_table(args.sentiments)
        review_topics = read_local_table(args.review_topics)
        gold = build_gold(silver, sentiments, review_topics)
        counts = aggregate_review_counts(silver, gold, data_source=args.data_source)
        topics = (
            read_local_table(args.topic_catalog)
            if args.topic_catalog is not None
            else None
        )
        if topics is not None:
            indicators_db.prepare_run(counts, topics, capture_dates=capture_dates)
        if args.gold_output is not None:
            write_local_parquet(gold, args.gold_output)
    except FileExistsError:
        parser.exit(1, "Error: tria un fitxer Gold que encara no existeixi.\n")
    except (DeltaError, OSError, pa.ArrowException):
        parser.exit(1, "Error: comprova les entrades i el destí del fitxer Gold.\n")
    except ValueError as exc:
        parser.exit(1, f"Error: {exc}\n")

    report = {
        "silver_rows": silver.num_rows,
        "gold_rows": gold.num_rows,
        "indicator_rows": counts.num_rows,
        "reviews_counted": sum(counts["review_count"].to_pylist()),
    }
    if topics is not None:
        report["topics"] = topics.num_rows
    if args.load:
        try:
            from psycopg import Error as PostgresError
        except ImportError:
            parser.exit(1, "Error: instal·la l'extra '.[postgres]' per carregar.\n")

        try:
            with indicators_db.connect() as connection:
                report["run_id"] = indicators_db.load_run(
                    connection,
                    counts,
                    topics,
                    sentiment_model=args.sentiment_model,
                    embedding_model=args.embedding_model,
                    capture_dates=capture_dates,
                )
        except ValueError as exc:
            parser.exit(1, f"Error: {exc}\n")
        except PostgresError:
            parser.exit(1, "Error: ha fallat la càrrega d'indicadors a PostgreSQL.\n")

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
