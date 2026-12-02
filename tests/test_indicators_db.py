import json
import sys
import types
from contextlib import contextmanager
from datetime import date

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest

from sentiturbcn import indicators_db
from sentiturbcn.embeddings import MODEL_NAME as EMBEDDING_MODEL
from sentiturbcn.indicators import REVIEW_COUNTS_SCHEMA
from sentiturbcn.indicators_db import (
    aggregate_files,
    connection_settings,
    load_run,
    prepare_run,
)

SOURCE = "inside_airbnb_bcn"
ENV = {
    "POSTGRES_HOST": "postgres",
    "POSTGRES_PORT": "5432",
    "POSTGRES_DB": "sentiturbcn",
    "POSTGRES_USER": "user",
    "POSTGRES_PASSWORD": "secret",
    "POSTGRES_SSLMODE": "disable",
}


def counts(*rows):
    """Files artificials: (font, tema, positives, neutres, negatives)."""
    return pa.Table.from_pylist(
        [
            {
                "period_month": date(2025, 7, 1),
                "data_source": source,
                "district": "Gràcia",
                "establishment_type": "tourist_apartment",
                "establishment_subtype": "entire_home",
                "language": "en",
                "topic_id": topic,
                "review_count": positive + neutral + negative,
                "positive_count": positive,
                "neutral_count": neutral,
                "negative_count": negative,
            }
            for source, topic, positive, neutral, negative in rows
        ],
        schema=REVIEW_COUNTS_SCHEMA,
    )


def topics(*rows):
    """Files artificials: (topic_id, etiqueta, paraules clau)."""
    return pa.Table.from_pylist(
        [
            {"topic_id": topic, "label": label, "keywords": keywords}
            for topic, label, keywords in rows
        ],
        schema=pa.schema(
            [
                ("topic_id", pa.int32()),
                ("label", pa.string()),
                ("keywords", pa.list_(pa.string())),
            ]
        ),
    )


TOPICS = topics((-1, "Sense tema", None), (0, "Neteja", ["clean", "towels"]))


class FakeCursor:
    def __init__(self, calls):
        self.calls = calls

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params):
        self.calls.append(("execute", sql, params))

    def executemany(self, sql, rows):
        self.calls.append(("executemany", sql, list(rows)))

    def fetchone(self):
        return (7,)


class FakeConnection:
    def __init__(self):
        self.calls = []
        self.transactions = 0

    @contextmanager
    def transaction(self):
        self.transactions += 1
        yield

    def cursor(self):
        return FakeCursor(self.calls)


def test_settings_come_from_the_environment():
    assert connection_settings(ENV) == {
        "host": "postgres",
        "port": "5432",
        "dbname": "sentiturbcn",
        "user": "user",
        "password": "secret",
        "sslmode": "disable",
    }


def test_missing_settings_are_reported_without_values():
    environ = ENV | {"POSTGRES_PASSWORD": ""}
    with pytest.raises(ValueError, match="POSTGRES_PASSWORD") as error:
        connection_settings(environ)
    assert "secret" not in str(error.value)


def test_run_totals_are_summed_per_source():
    run = prepare_run(
        counts((SOURCE, 0, 3, 1, 1), (SOURCE, -1, 2, 0, 0), ("other", 0, 1, 0, 0)),
        TOPICS,
        capture_dates={SOURCE: date(2026, 9, 17)},
    )
    assert run["review_count"] == 8
    assert run["sources"] == [
        (SOURCE, date(2026, 9, 17), 7),
        ("other", None, 1),
    ]


def test_outlier_topic_is_flagged_and_keywords_default_to_empty():
    run = prepare_run(counts((SOURCE, 0, 1, 0, 0)), TOPICS)
    assert run["topics"] == [
        (-1, "Sense tema", [], True),
        (0, "Neteja", ["clean", "towels"], False),
    ]


def test_counts_referring_to_missing_topics_are_rejected():
    with pytest.raises(ValueError, match=r"\[3\]"):
        prepare_run(counts((SOURCE, 3, 1, 0, 0)), TOPICS)


@pytest.mark.parametrize(
    "bad_topics",
    [
        topics((0, "", ["clean"])),
        topics((0, "Neteja", None), (0, "Neteja", None)),
        topics((-2, "Erroni", None)),
    ],
)
def test_invalid_topics_are_rejected(bad_topics):
    with pytest.raises(ValueError):
        prepare_run(counts((SOURCE, 0, 1, 0, 0)), bad_topics)


def test_empty_or_wrong_schema_counts_are_rejected():
    with pytest.raises(ValueError, match="No hi ha"):
        prepare_run(counts(), TOPICS)
    wrong = counts((SOURCE, 0, 1, 0, 0)).drop_columns(["district"])
    with pytest.raises(ValueError, match="REVIEW_COUNTS_SCHEMA"):
        prepare_run(wrong, TOPICS)


def test_capture_date_for_a_source_without_counts_is_rejected():
    with pytest.raises(ValueError, match="other"):
        prepare_run(counts((SOURCE, 0, 1, 0, 0)), TOPICS, capture_dates={"other": None})


def test_load_inserts_every_table_in_one_transaction_with_the_new_run_id():
    connection = FakeConnection()
    run_id = load_run(
        connection,
        counts((SOURCE, 0, 3, 1, 1)),
        TOPICS,
        sentiment_model="sentiment",
        embedding_model="embedding",
    )
    assert run_id == 7
    assert connection.transactions == 1
    tables = [call[1].split()[2] for call in connection.calls]
    assert tables == [
        "indicators.pipeline_run",
        "indicators.run_source",
        "indicators.topic",
        "indicators.review_counts",
    ]
    assert connection.calls[0][2] == (5, "sentiment", "embedding")
    for _, _, rows in connection.calls[1:]:
        assert all(row[0] == 7 for row in rows)
    review_counts_call = connection.calls[3]
    assert review_counts_call[1].count("%s") == len(review_counts_call[2][0])


def write_inputs(tmp_path, *, drop_label=False):
    """Silver, gold i temes artificials en Parquet i Delta, com al pipeline."""
    from deltalake import write_deltalake

    from sentiturbcn.synthetic_indicators import synthetic_reviews, synthetic_topics

    silver, gold = synthetic_reviews(200)
    labelled = synthetic_topics()
    if drop_label:
        labelled = labelled.filter(pc.not_equal(labelled["topic_id"], 3))
    pq.write_table(silver, tmp_path / "silver.parquet")
    pq.write_table(gold, tmp_path / "gold.parquet")
    write_deltalake(str(tmp_path / "topic_labels"), labelled)
    return [
        "--silver",
        tmp_path / "silver.parquet",
        "--gold",
        tmp_path / "gold.parquet",
        "--topics",
        tmp_path / "topic_labels",
        "--data-source",
        SOURCE,
        "--capture-date",
        "2026-09-17",
    ]


def run_cli(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["indicators_db", *map(str, args)])
    indicators_db.main()


def test_files_are_aggregated_from_parquet_and_delta(tmp_path):
    write_inputs(tmp_path)
    review_counts, labelled = aggregate_files(
        tmp_path / "silver.parquet",
        tmp_path / "gold.parquet",
        tmp_path / "topic_labels",
        data_source=SOURCE,
    )
    assert review_counts.schema == REVIEW_COUNTS_SCHEMA
    assert sum(review_counts["review_count"].to_pylist()) == 200
    assert labelled.column_names == ["topic_id", "label", "keywords"]


def test_dry_run_reports_without_connecting(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(indicators_db, "connect", pytest.fail)
    run_cli(monkeypatch, *write_inputs(tmp_path), "--dry-run")
    report = json.loads(capsys.readouterr().out)
    assert report["reviews"] == 200
    assert report["topics"] == 8
    assert "run_id" not in report


def test_cli_loads_one_run_with_capture_date_and_models(tmp_path, monkeypatch, capsys):
    connection = FakeConnection()

    @contextmanager
    def fake_connect():
        yield connection

    monkeypatch.setitem(sys.modules, "psycopg", types.SimpleNamespace(Error=OSError))
    monkeypatch.setattr(indicators_db, "connect", fake_connect)
    run_cli(monkeypatch, *write_inputs(tmp_path), "--sentiment-model", "model-s")
    assert json.loads(capsys.readouterr().out)["run_id"] == 7
    pipeline_run, run_source = connection.calls[:2]
    assert pipeline_run[2][1:] == ("model-s", EMBEDDING_MODEL)
    assert run_source[2] == [(7, SOURCE, date(2026, 9, 17), 200)]


def test_cli_stops_before_connecting_if_a_topic_has_no_label(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setattr(indicators_db, "connect", pytest.fail)
    with pytest.raises(SystemExit) as exit_info:
        run_cli(monkeypatch, *write_inputs(tmp_path, drop_label=True), "--dry-run")
    assert exit_info.value.code == 1
    assert "[3]" in capsys.readouterr().err
