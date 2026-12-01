from datetime import date, datetime

import pandas as pd
import pytest

from sentiturbcn import dashboard_data as data
from sentiturbcn.indicators import REVIEW_COUNTS_SCHEMA


def counts(*rows):
    """Files artificials: (mes, districte, tema, positives, neutres, negatives)."""
    return pd.DataFrame(
        [
            {
                "period_month": pd.Timestamp(year, month, 1),
                "data_source": "inside_airbnb_bcn",
                "district": district,
                "establishment_type": "tourist_apartment",
                "establishment_subtype": "entire_home",
                "language": "en",
                "topic_id": topic,
                "review_count": positive + neutral + negative,
                "positive_count": positive,
                "neutral_count": neutral,
                "negative_count": negative,
            }
            for (year, month), district, topic, positive, neutral, negative in rows
        ]
    )


TOPICS = pd.DataFrame(
    [
        {"topic_id": -1, "label": "Sense tema", "keywords": [], "is_outlier": True},
        {"topic_id": 0, "label": "Neteja", "keywords": ["clean"], "is_outlier": False},
        {"topic_id": 1, "label": "Soroll", "keywords": ["noise"], "is_outlier": False},
        {"topic_id": 2, "label": "Preu", "keywords": ["price"], "is_outlier": False},
    ]
)


def test_total_satisfaction_and_shares():
    total = data.summarize(
        counts(((2025, 7), "Gràcia", 0, 6, 2, 2), ((2025, 8), "Gràcia", 1, 4, 0, 6))
    ).iloc[0]
    assert total["review_count"] == 20
    assert total["satisfaction"] == pytest.approx((10 - 8) / 20)
    assert total["positive_share"] == pytest.approx(0.5)
    assert total["neutral_share"] == pytest.approx(0.1)
    assert total["negative_share"] == pytest.approx(0.4)


def test_groups_below_the_minimum_have_no_rates():
    table = data.summarize(
        counts(((2025, 7), "Gràcia", 0, 3, 0, 1), ((2025, 7), "Eixample", 0, 5, 0, 0)),
        ["district"],
    ).set_index("district")
    assert table.loc["Gràcia", "review_count"] == 4
    assert table.loc["Gràcia", ["satisfaction", "negative_share"]].isna().all()
    assert table.loc["Eixample", "satisfaction"] == pytest.approx(1.0)


def test_groups_sum_rows_from_other_dimensions():
    table = data.summarize(
        counts(
            ((2025, 7), "Gràcia", 0, 3, 0, 0),
            ((2025, 7), "Gràcia", 1, 0, 0, 3),
            ((2025, 8), "Gràcia", 0, 5, 0, 0),
        ),
        ["period_month"],
    )
    assert table["review_count"].tolist() == [6, 5]
    assert table["satisfaction"].tolist() == pytest.approx([0.0, 1.0])


def test_by_month_is_sorted_by_month():
    table = data.by_period(
        counts(((2025, 9), "Gràcia", 0, 5, 0, 0), ((2025, 1), "Gràcia", 0, 5, 0, 0))
    )
    assert table["period_start"].tolist() == [
        pd.Timestamp(2025, 1, 1),
        pd.Timestamp(2025, 9, 1),
    ]


@pytest.mark.parametrize(
    ("period", "starts", "totals"),
    [
        ("quarter", [(2024, 10), (2025, 1), (2025, 4)], [2, 6, 3]),
        ("year", [(2024, 1), (2025, 1)], [2, 9]),
    ],
)
def test_by_period_groups_months(period, starts, totals):
    rows = counts(
        ((2024, 12), "Gràcia", 0, 2, 0, 0),
        ((2025, 1), "Gràcia", 0, 1, 0, 2),
        ((2025, 3), "Sants", 1, 3, 0, 0),
        ((2025, 4), "Gràcia", 0, 3, 0, 0),
    )
    table = data.by_period(rows, period)
    assert table["period_start"].tolist() == [pd.Timestamp(*s, 1) for s in starts]
    assert table["review_count"].tolist() == totals


def test_by_period_rejects_unknown_period():
    with pytest.raises(ValueError):
        data.by_period(counts(((2025, 1), "Gràcia", 0, 5, 0, 0)), "week")


def test_months_between_fills_gaps():
    rows = counts(((2025, 11), "Gràcia", 0, 1, 0, 0), ((2026, 2), "Sants", 0, 1, 0, 0))
    assert data.months_between(rows) == [
        pd.Timestamp(2025, 11, 1),
        pd.Timestamp(2025, 12, 1),
        pd.Timestamp(2026, 1, 1),
        pd.Timestamp(2026, 2, 1),
    ]
    assert data.months_between(rows.iloc[:0]) == []


FILTER_ROWS = counts(
    ((2025, 1), "Gràcia", 0, 1, 0, 0),
    ((2025, 2), "Sants", 1, 2, 0, 0),
    ((2025, 3), "Gràcia", 1, 3, 0, 0),
    ((2025, 4), "Eixample", 2, 4, 0, 0),
)


def test_filter_counts_by_months_inclusive():
    rows = data.filter_counts(
        FILTER_ROWS, start=pd.Timestamp(2025, 2, 1), end=pd.Timestamp(2025, 3, 1)
    )
    assert rows["review_count"].tolist() == [2, 3]


def test_filter_counts_combines_selections_and_ignores_empty_ones():
    rows = data.filter_counts(
        FILTER_ROWS,
        selections={"district": ["Gràcia", "Sants"], "topic_id": [1], "language": []},
    )
    assert rows["review_count"].tolist() == [2, 3]


def test_filter_counts_without_filters_keeps_everything():
    assert data.filter_counts(FILTER_ROWS).equals(FILTER_ROWS)


def test_filter_counts_rejects_unknown_column():
    with pytest.raises(ValueError):
        data.filter_counts(FILTER_ROWS, selections={"review_id": ["x"]})


def test_complaint_ranking_excludes_outliers_and_small_topics():
    rows = counts(
        ((2025, 7), "Gràcia", -1, 0, 0, 50),
        ((2025, 7), "Gràcia", 0, 10, 0, 6),
        ((2025, 7), "Eixample", 1, 1, 0, 7),
        ((2025, 7), "Gràcia", 1, 0, 0, 2),
        ((2025, 7), "Gràcia", 2, 20, 0, 4),
    )
    ranking = data.topic_ranking(rows, TOPICS, "negative")
    assert ranking["label"].tolist() == ["Soroll", "Neteja"]
    assert ranking["negative_count"].tolist() == [9, 6]


def test_valued_aspects_ranking_and_limit():
    rows = counts(
        ((2025, 7), "Gràcia", 0, 10, 0, 0),
        ((2025, 7), "Gràcia", 1, 5, 0, 0),
        ((2025, 7), "Gràcia", 2, 20, 0, 0),
    )
    ranking = data.topic_ranking(rows, TOPICS, "positive", limit=2)
    assert ranking["label"].tolist() == ["Preu", "Neteja"]


def test_ranking_rejects_unknown_sentiment():
    with pytest.raises(ValueError, match="Sentiment"):
        data.topic_ranking(counts(((2025, 7), "Gràcia", 0, 5, 0, 0)), TOPICS, "angry")


def test_outlier_share():
    rows = counts(((2025, 7), "Gràcia", -1, 2, 0, 1), ((2025, 7), "Gràcia", 0, 7, 0, 0))
    assert data.outlier_share(rows) == pytest.approx(0.3)
    assert data.outlier_share(rows.iloc[:1]) is None


def test_labels_translate_codes_and_keep_unknown_values():
    table = data.with_labels(
        pd.DataFrame(
            {
                "district": ["unknown", "Gràcia"],
                "establishment_type": ["hotel", "restaurant"],
                "language": ["ca", "en"],
            }
        )
    )
    assert table["district"].tolist() == ["Desconegut", "Gràcia"]
    assert table["establishment_type"].tolist() == ["Hotel", "restaurant"]
    assert table["language"].tolist() == ["Català", "Anglès"]


class FakeCursor:
    def __init__(self, results):
        self.results = results
        self.queries = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.queries.append((sql, params))

    def fetchone(self):
        return self.results["run"]

    def fetchall(self):
        sql = self.queries[-1][0]
        table = sql.split("FROM indicators.")[1].split()[0]
        return self.results[table]


class FakeConnection:
    def __init__(self, results):
        self.cursor_ = FakeCursor(results)

    def cursor(self):
        return self.cursor_


def test_latest_run_id_uses_the_view():
    connection = FakeConnection({"run": (7,)})
    assert data.latest_run_id(connection) == 7
    assert "indicators.latest_run" in connection.cursor_.queries[0][0]
    assert data.latest_run_id(FakeConnection({"run": None})) is None


def test_load_run_reads_only_that_run():
    count_row = (date(2025, 7, 1), "inside_airbnb_bcn", "Gràcia", "hotel")
    count_row += ("hotel_room", "en", 0, 5, 3, 1, 1)
    connection = FakeConnection(
        {
            "run": (7, datetime(2026, 11, 26, 10), 5, "synthetic", "synthetic"),
            "run_source": [("inside_airbnb_bcn", None, 5)],
            "topic": [(0, "Neteja", ["clean"], False)],
            "review_counts": [count_row],
        }
    )
    run = data.load_run(connection, 7)
    assert run.run["run_id"] == 7
    assert run.is_synthetic
    assert run.counts.columns.tolist() == REVIEW_COUNTS_SCHEMA.names
    assert run.counts["period_month"].iloc[0] == pd.Timestamp(2025, 7, 1)
    assert run.topics["label"].tolist() == ["Neteja"]
    queries = connection.cursor_.queries
    assert "indicators.pipeline_run" in queries[0][0]
    assert all(params == (7,) for _, params in queries)


def test_load_run_that_does_not_exist():
    assert data.load_run(FakeConnection({"run": None}), 99) is None


def test_sentiment_shares_one_row_per_group_and_sentiment():
    groups = data.summarize(
        counts(((2025, 7), "Gràcia", 0, 6, 2, 2), ((2025, 7), "Sants", 0, 1, 0, 1)),
        ["district"],
    )
    shares = data.sentiment_shares(groups, ["district"])
    # Sants té menys de MIN_REVIEWS ressenyes i no apareix.
    assert set(shares["district"]) == {"Gràcia"}
    assert shares["sentiment"].tolist() == ["negative", "neutral", "positive"]
    assert shares["sentiment_label"].tolist() == ["Negatiu", "Neutre", "Positiu"]
    assert shares["sentiment_count"].tolist() == [2, 2, 6]
    assert shares["share"].tolist() == pytest.approx([0.2, 0.2, 0.6])
    assert (shares["review_count"] == 10).all()
    assert shares["satisfaction"].tolist() == pytest.approx([0.4] * 3)


def test_sentiment_shares_of_the_total():
    shares = data.sentiment_shares(
        data.summarize(counts(((2025, 7), "Gràcia", 0, 6, 2, 2))), []
    )
    assert shares["share"].sum() == pytest.approx(1.0)
    assert shares["sentiment_order"].tolist() == [0, 1, 2]


def test_sentiment_shares_empty_when_no_group_has_enough_reviews():
    groups = data.summarize(counts(((2025, 7), "Gràcia", 0, 1, 0, 1)), ["district"])
    assert data.sentiment_shares(groups, ["district"]).empty
