"""Integra els resultats de sentiment i tema per ressenya al contracte Gold."""

import argparse
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from deltalake.exceptions import DeltaError

from sentiturbcn.delta_io import delta_dataset, is_delta
from sentiturbcn.indicators import OUTLIER_TOPIC, SENTIMENTS
from sentiturbcn.storage import validate_silver, write_local_parquet

GOLD_SCHEMA = pa.schema(
    [
        pa.field("review_id", pa.string(), nullable=False),
        pa.field("sentiment", pa.string(), nullable=False),
        pa.field("topic_id", pa.int32(), nullable=False),
    ]
)


def _aligned_result(
    table: pa.Table, column: str, silver_ids: list[str]
) -> pa.ChunkedArray:
    for field in ("review_id", column):
        if table.column_names.count(field) != 1:
            raise ValueError(f"El resultat de {column} ha de tenir un camp {field}.")
    identifiers = table["review_id"]
    if (
        not (
            pa.types.is_string(identifiers.type)
            or pa.types.is_large_string(identifiers.type)
        )
        or identifiers.null_count
    ):
        raise ValueError(f"Els identificadors de {column} han de ser textos no nuls.")
    positions = {identifier: i for i, identifier in enumerate(identifiers.to_pylist())}
    if len(positions) != len(identifiers):
        raise ValueError(f"El resultat de {column} conté identificadors repetits.")
    expected = set(silver_ids)
    if positions.keys() != expected:
        missing = len(expected - positions.keys())
        extra = len(positions.keys() - expected)
        raise ValueError(
            f"El resultat de {column} té {missing} absències i {extra} sobrants."
        )
    return table[column].take(pa.array([positions[key] for key in silver_ids]))


def build_gold(
    silver: pa.Table, sentiments: pa.Table, review_topics: pa.Table
) -> pa.Table:
    """Uneix una predicció i una assignació de tema per cada fila de Silver."""
    silver = validate_silver(silver)
    silver_ids = silver["review_id"].to_pylist()

    sentiment = _aligned_result(sentiments, "sentiment", silver_ids)
    if not (
        pa.types.is_string(sentiment.type) or pa.types.is_large_string(sentiment.type)
    ) or any(value not in SENTIMENTS for value in sentiment.to_pylist()):
        raise ValueError("Hi ha sentiments absents o fora del contracte.")

    topics = _aligned_result(review_topics, "topic_id", silver_ids)
    if not pa.types.is_integer(topics.type) or any(
        value is None or not OUTLIER_TOPIC <= value <= 2**31 - 1
        for value in topics.to_pylist()
    ):
        raise ValueError("Hi ha identificadors de tema absents o fora del contracte.")

    return pa.Table.from_arrays(
        [silver["review_id"], sentiment.cast(pa.string()), topics.cast(pa.int32())],
        schema=GOLD_SCHEMA,
    )


def read_local_table(source: Path) -> pa.Table:
    """Llegeix un fitxer Parquet o una taula Delta local."""
    if is_delta(source):
        return delta_dataset(source, allow_partitioned=True).to_table()
    return pq.read_table(source)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--silver", type=Path, required=True)
    parser.add_argument("--sentiments", type=Path, required=True)
    parser.add_argument("--review-topics", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    try:
        if args.output.exists():
            raise FileExistsError
        gold = build_gold(
            read_local_table(args.silver),
            read_local_table(args.sentiments),
            read_local_table(args.review_topics),
        )
        write_local_parquet(gold, args.output)
    except FileExistsError:
        parser.exit(1, "Error: tria un fitxer de destí que encara no existeixi.\n")
    except (DeltaError, OSError, pa.ArrowException):
        parser.exit(1, "Error: comprova els fitxers Parquet o les taules Delta.\n")
    except ValueError as exc:
        parser.exit(1, f"Error: {exc}\n")
    print(json.dumps({"rows": gold.num_rows}, indent=2))


if __name__ == "__main__":
    main()
