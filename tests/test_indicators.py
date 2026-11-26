from datetime import date

import pyarrow as pa
import pytest

from sentiturbcn.indicators import (
    REVIEW_COUNTS_SCHEMA,
    aggregate_review_counts,
    classify_establishment,
)

SOURCE = "inside_airbnb_bcn"


def silver(*rows):
    """Files artificials: (review_id, data, idioma, districte, room_type)."""
    names = ["review_id", "review_date", "language", "district", "room_type"]
    return pa.Table.from_pylist(
        [dict(zip(names, row, strict=True)) for row in rows],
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


def results(*rows):
    """Files artificials: (review_id, sentiment, topic_id)."""
    names = ["review_id", "sentiment", "topic_id"]
    return pa.Table.from_pylist(
        [dict(zip(names, row, strict=True)) for row in rows],
        schema=pa.schema(
            [
                ("review_id", pa.string()),
                ("sentiment", pa.string()),
                ("topic_id", pa.int64()),
            ]
        ),
    )


def test_counts_are_grouped_by_month_and_split_by_sentiment():
    table = aggregate_review_counts(
        silver(
            ("1", date(2024, 5, 3), "en", "Eixample", "Entire home/apt"),
            ("2", date(2024, 5, 28), "en", "Eixample", "Entire home/apt"),
            ("3", date(2024, 5, 9), "en", "Eixample", "Entire home/apt"),
            ("4", date(2024, 6, 1), "en", "Eixample", "Entire home/apt"),
        ),
        results(
            ("1", "positive", 0),
            ("2", "negative", 0),
            ("3", "positive", 0),
            ("4", "neutral", 0),
        ),
        data_source=SOURCE,
    )
    assert table.schema == REVIEW_COUNTS_SCHEMA
    assert table.to_pylist() == [
        {
            "period_month": date(2024, 5, 1),
            "data_source": SOURCE,
            "district": "Eixample",
            "establishment_type": "tourist_apartment",
            "establishment_subtype": "entire_home",
            "language": "en",
            "topic_id": 0,
            "review_count": 3,
            "positive_count": 2,
            "neutral_count": 0,
            "negative_count": 1,
        },
        {
            "period_month": date(2024, 6, 1),
            "data_source": SOURCE,
            "district": "Eixample",
            "establishment_type": "tourist_apartment",
            "establishment_subtype": "entire_home",
            "language": "en",
            "topic_id": 0,
            "review_count": 1,
            "positive_count": 0,
            "neutral_count": 1,
            "negative_count": 0,
        },
    ]


def test_each_dimension_creates_its_own_group():
    table = aggregate_review_counts(
        silver(
            ("1", date(2024, 5, 1), "en", "Eixample", "Private room"),
            ("2", date(2024, 5, 1), "es", "Eixample", "Private room"),
            ("3", date(2024, 5, 1), "en", "Gràcia", "Private room"),
            ("4", date(2024, 5, 1), "en", "Eixample", "Hotel room"),
            ("5", date(2024, 5, 1), "en", "Eixample", "Private room"),
        ),
        results(
            ("1", "positive", 0),
            ("2", "positive", 0),
            ("3", "positive", 0),
            ("4", "positive", 0),
            ("5", "positive", -1),
        ),
        data_source=SOURCE,
    )
    assert table.num_rows == 5
    assert table["review_count"].to_pylist() == [1] * 5
    assert sorted(table["topic_id"].to_pylist()) == [-1, 0, 0, 0, 0]


@pytest.mark.parametrize(
    ("room_type", "expected"),
    [
        ("Entire home/apt", ("tourist_apartment", "entire_home")),
        ("Private room", ("tourist_apartment", "private_room")),
        ("Shared room", ("tourist_apartment", "shared_room")),
        ("Hotel room", ("hotel", "hotel_room")),
        ("Castle", ("unknown", "unknown")),
        (None, ("unknown", "unknown")),
    ],
)
def test_room_type_is_mapped_to_the_common_vocabulary(room_type, expected):
    assert classify_establishment(SOURCE, room_type) == expected


def test_source_without_mapping_is_rejected():
    with pytest.raises(ValueError, match="taula de traducció"):
        classify_establishment("other_source", "Private room")


def test_missing_district_and_room_type_become_unknown():
    table = aggregate_review_counts(
        silver(
            ("1", date(2024, 5, 1), "en", None, None),
            ("2", date(2024, 5, 1), "en", "  ", None),
        ),
        results(("1", "positive", 0), ("2", "negative", 0)),
        data_source=SOURCE,
    )
    assert table.num_rows == 1
    row = table.to_pylist()[0]
    assert row["district"] == "unknown"
    assert row["establishment_type"] == "unknown"
    assert row["establishment_subtype"] == "unknown"
    assert row["review_count"] == 2


def test_other_languages_are_discarded_even_without_results():
    table = aggregate_review_counts(
        silver(
            ("1", date(2024, 5, 1), "en", "Eixample", "Private room"),
            ("2", date(2024, 5, 1), "fr", "Eixample", "Private room"),
            ("3", date(2024, 5, 1), "und", "Eixample", "Private room"),
            ("4", date(2024, 5, 1), "ca", "Eixample", "Private room"),
        ),
        results(("1", "positive", 0), ("2", "positive", 0), ("4", "neutral", 0)),
        data_source=SOURCE,
    )
    assert sorted(table["language"].to_pylist()) == ["ca", "en"]
    assert sum(table["review_count"].to_pylist()) == 2


def test_sentiment_counts_always_add_up_to_review_count():
    sentiments = ["positive", "neutral", "negative"]
    table = aggregate_review_counts(
        silver(
            *(
                (str(i), date(2024, 1 + i % 3, 1 + i), "en", "Eixample", None)
                for i in range(20)
            )
        ),
        results(*((str(i), sentiments[i % 3], i % 2) for i in range(20))),
        data_source=SOURCE,
    )
    assert sum(table["review_count"].to_pylist()) == 20
    for row in table.to_pylist():
        assert row["review_count"] == (
            row["positive_count"] + row["neutral_count"] + row["negative_count"]
        )
        assert row["review_count"] > 0
        assert row["period_month"].day == 1


def test_result_does_not_depend_on_input_order():
    rows = [
        (str(i), date(2024, 1 + i % 4, 5), "en", f"D{i % 3}", "Private room")
        for i in range(12)
    ]
    labels = [(str(i), "positive", i % 2) for i in range(12)]
    direct = aggregate_review_counts(
        silver(*rows), results(*labels), data_source=SOURCE
    )
    reverse = aggregate_review_counts(
        silver(*reversed(rows)), results(*reversed(labels)), data_source=SOURCE
    )
    assert direct.equals(reverse)


def test_output_has_no_text_or_identifiers():
    source = silver(("1", date(2024, 5, 1), "en", "Eixample", "Private room"))
    source = source.append_column("text_clean", pa.array(["Synthetic text."]))
    source = source.append_column("listing_id", pa.array(["listing-1"]))
    table = aggregate_review_counts(
        source, results(("1", "positive", 0)), data_source=SOURCE
    )
    assert table.column_names == REVIEW_COUNTS_SCHEMA.names
    assert not {"review_id", "listing_id", "text_clean"} & set(table.column_names)


def test_empty_input_returns_an_empty_table_with_the_schema():
    table = aggregate_review_counts(silver(), results(), data_source=SOURCE)
    assert table.num_rows == 0
    assert table.schema == REVIEW_COUNTS_SCHEMA


def test_review_without_result_is_rejected():
    with pytest.raises(ValueError, match="sense resultat"):
        aggregate_review_counts(
            silver(
                ("1", date(2024, 5, 1), "en", "Eixample", None),
                ("2", date(2024, 5, 1), "en", "Eixample", None),
            ),
            results(("1", "positive", 0)),
            data_source=SOURCE,
        )


def test_result_for_unknown_review_is_rejected():
    with pytest.raises(ValueError, match="no són a silver"):
        aggregate_review_counts(
            silver(("1", date(2024, 5, 1), "en", "Eixample", None)),
            results(("1", "positive", 0), ("9", "positive", 0)),
            data_source=SOURCE,
        )


@pytest.mark.parametrize(
    ("labels", "message"),
    [
        ([("1", "happy", 0)], "sentiments"),
        ([("1", None, 0)], "sentiments"),
        ([("1", "positive", None)], "temes"),
        ([("1", "positive", -2)], "temes"),
        ([("1", "positive", 0), ("1", "negative", 0)], "no són únics"),
    ],
)
def test_invalid_results_are_rejected(labels, message):
    with pytest.raises(ValueError, match=message):
        aggregate_review_counts(
            silver(("1", date(2024, 5, 1), "en", "Eixample", None)),
            results(*labels),
            data_source=SOURCE,
        )


def test_duplicate_silver_ids_are_rejected():
    with pytest.raises(ValueError, match="no són únics"):
        aggregate_review_counts(
            silver(
                ("1", date(2024, 5, 1), "en", "Eixample", None),
                ("1", date(2024, 6, 1), "en", "Eixample", None),
            ),
            results(("1", "positive", 0)),
            data_source=SOURCE,
        )


def test_missing_columns_are_rejected():
    source = silver(("1", date(2024, 5, 1), "en", "Eixample", None))
    with pytest.raises(ValueError, match="Falten columnes a silver: district"):
        aggregate_review_counts(
            source.drop(["district"]),
            results(("1", "positive", 0)),
            data_source=SOURCE,
        )
    with pytest.raises(ValueError, match="Falten columnes als resultats"):
        aggregate_review_counts(
            source,
            results(("1", "positive", 0)).drop(["topic_id"]),
            data_source=SOURCE,
        )


def test_missing_review_date_is_rejected():
    with pytest.raises(ValueError, match="sense data"):
        aggregate_review_counts(
            silver(("1", None, "en", "Eixample", None)),
            results(("1", "positive", 0)),
            data_source=SOURCE,
        )
