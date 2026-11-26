from contextlib import contextmanager
from datetime import date

import pyarrow as pa
import pytest

from sentiturbcn.indicators import REVIEW_COUNTS_SCHEMA
from sentiturbcn.indicators_db import connection_settings, load_run, prepare_run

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
