import json
import subprocess
import sys

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from deltalake import write_deltalake

from sentiturbcn.indicators import aggregate_review_counts
from sentiturbcn.integration import GOLD_SCHEMA, build_gold
from sentiturbcn.storage import synthetic_sample


@pytest.fixture
def inputs():
    silver = synthetic_sample().take([2, 0, 1])
    first, second, third = silver["review_id"].to_pylist()
    sentiments = pa.table(
        {
            "review_id": [third, first, second],
            "sentiment": ["neutral", "negative", "positive"],
            "score": [0.85, 0.96, 0.91],
        }
    )
    review_topics = pa.table(
        {
            "review_id": [second, third, first],
            "topic_id": [0, 7, -1],
            "topic_name": ["location", "check-in", "outlier"],
        }
    )
    return silver, sentiments, review_topics


def test_gold_joins_by_id_in_silver_order_and_feeds_indicators(inputs):
    silver, sentiments, review_topics = inputs

    gold = build_gold(silver, sentiments, review_topics)

    assert gold.schema == GOLD_SCHEMA
    assert gold["review_id"].equals(silver["review_id"])
    assert gold["sentiment"].to_pylist() == ["negative", "positive", "neutral"]
    assert gold["topic_id"].to_pylist() == [-1, 0, 7]
    assert {"text", "text_clean", "score", "topic_name"}.isdisjoint(gold.column_names)

    counts = aggregate_review_counts(silver, gold, data_source="inside_airbnb_bcn")
    assert sum(counts["review_count"].to_pylist()) == silver.num_rows
    assert sum(counts["positive_count"].to_pylist()) == 1
    assert sum(counts["neutral_count"].to_pylist()) == 1
    assert sum(counts["negative_count"].to_pylist()) == 1


@pytest.mark.parametrize(
    ("input_index", "change"),
    [(1, "duplicate"), (1, "missing"), (2, "missing"), (2, "foreign")],
)
def test_gold_requires_exact_review_ids(inputs, input_index, change):
    tables = list(inputs)
    table = tables[input_index]
    ids = table["review_id"].to_pylist()
    if change == "missing":
        tables[input_index] = table.slice(1)
    else:
        ids[0] = ids[-1] if change == "duplicate" else "synthetic-foreign"
        tables[input_index] = table.set_column(0, "review_id", pa.array(ids))

    with pytest.raises(ValueError):
        build_gold(*tables)


@pytest.mark.parametrize(
    ("input_index", "column", "values"),
    [
        (1, "sentiment", ["neutral", None, "positive"]),
        (1, "sentiment", ["neutral", "NEGATIVE", "positive"]),
        (2, "topic_id", [0, 7, -2]),
        (2, "topic_id", [0, 7, 2**31]),
        (2, "topic_id", [0.0, 7.0, -1.0]),
    ],
)
def test_gold_rejects_invalid_predictions(inputs, input_index, column, values):
    tables = list(inputs)
    table = tables[input_index]
    tables[input_index] = table.set_column(
        table.schema.get_field_index(column), column, pa.array(values)
    )

    with pytest.raises(ValueError):
        build_gold(*tables)


def test_cli_combines_parquet_with_delta_and_refuses_overwrite(tmp_path, inputs):
    silver, sentiments, review_topics = inputs
    silver_path = tmp_path / "silver.parquet"
    sentiments_path = tmp_path / "sentiments.parquet"
    topics_path = tmp_path / "review_topics"
    output = tmp_path / "gold.parquet"
    pq.write_table(silver, silver_path)
    pq.write_table(sentiments, sentiments_path)
    write_deltalake(str(topics_path), review_topics)
    command = [
        sys.executable,
        "-m",
        "sentiturbcn.integration",
        "--silver",
        str(silver_path),
        "--sentiments",
        str(sentiments_path),
        "--review-topics",
        str(topics_path),
        "--output",
        str(output),
    ]

    result = subprocess.run(command, capture_output=True, text=True, check=True)

    assert json.loads(result.stdout)["rows"] == silver.num_rows
    expected = build_gold(*inputs)
    assert pq.read_table(output).equals(expected)
    assert subprocess.run(command, capture_output=True).returncode != 0
    assert pq.read_table(output).equals(expected)
