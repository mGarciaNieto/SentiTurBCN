import csv
import gzip
import json
from datetime import date

import pandas as pd
import pyarrow.parquet as pq
import pytest

from sentiturbcn.preparation import BASE_SCHEMA, prepare_base


def write_csv(path, columns, rows):
    with gzip.open(path, "wt", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        writer.writerows(rows)


@pytest.fixture
def originals(tmp_path):
    write_csv(
        tmp_path / "listings.csv.gz",
        [
            "id",
            "neighbourhood_group_cleansed",
            "neighbourhood_cleansed",
            "room_type",
            "host_name",
        ],
        [
            ["10", "Districte A", "Barri A", "Private room", "Nom fictici"],
            ["20", "Districte B", "Barri B", "Entire home/apt", "Nom fictici"],
        ],
    )
    write_csv(
        tmp_path / "reviews.csv.gz",
        ["listing_id", "id", "date", "reviewer_id", "reviewer_name", "comments"],
        [
            [
                "10",
                "9007199254740992",
                "2020-01-01",
                "70",
                "Nom fictici",
                "  Good! 😊\n",
            ],
            [
                "20",
                "9007199254740993",
                "2020-01-02",
                "80",
                "Nom fictici",
                "Quiet room.",
            ],
        ],
    )
    return tmp_path


def test_base_joins_metadata_preserves_text_and_drops_personal_columns(originals):
    before = {path.name: path.read_bytes() for path in originals.iterdir()}
    output = originals / "base.parquet"
    report = prepare_base(originals, output, chunk_size=1)
    table = pq.read_table(output)
    records = table.to_pylist()
    assert table.schema.remove_metadata() == BASE_SCHEMA
    assert records[0] == {
        "review_id": "9007199254740992",
        "listing_id": "10",
        "review_date": date(2020, 1, 1),
        "text": "  Good! 😊\n",
        "district": "Districte A",
        "neighbourhood": "Barri A",
        "room_type": "Private room",
    }
    assert records[1]["review_id"] == "9007199254740993"
    assert records[1]["district"] == "Districte B"
    assert report["input_rows"] == report["output_rows"] == 2
    assert report["anonymized"] is False
    assert report["language_detection"] == "pending"
    assert "Good!" not in json.dumps(report)
    assert all(
        (originals / name).read_bytes() == value for name, value in before.items()
    )


def test_conflicting_ids_are_removed_from_every_chunk(originals):
    write_csv(
        originals / "reviews.csv.gz",
        ["listing_id", "id", "date", "comments"],
        [
            ["10", "1", "2020-01-01", "First."],
            ["10", "2", "2020-01-02", "Keep this."],
            ["20", "1", "2020-01-01", "First."],
        ],
    )
    output = originals / "base.parquet"
    report = prepare_base(originals, output, chunk_size=1)
    assert report["conflicting_review_ids"] == 1
    assert report["excluded_by_reason"]["conflicting_review_id"] == 2
    assert report["output_rows"] == 1
    assert pd.read_parquet(output)["review_id"].tolist() == ["2"]


def test_identical_retained_fields_are_deduplicated_across_chunks(originals):
    row = ["10", "1", "2020-01-01", "Same text."]
    write_csv(
        originals / "reviews.csv.gz",
        ["listing_id", "id", "date", "comments"],
        [row, row],
    )
    report = prepare_base(originals, originals / "base.parquet", chunk_size=1)
    assert report["excluded_by_reason"]["duplicate_review"] == 1
    assert report["output_rows"] == 1


def test_same_id_with_different_text_aborts_without_partial_output(originals):
    write_csv(
        originals / "reviews.csv.gz",
        ["listing_id", "id", "date", "comments"],
        [["10", "1", "2020-01-01", "First."], ["10", "1", "2020-01-01", "Different."]],
    )
    output = originals / "base.parquet"
    with pytest.raises(ValueError, match="continguts diferents"):
        prepare_base(originals, output, chunk_size=1)
    assert not output.exists()
    assert not list(originals.glob("*.part"))


def test_invalid_rows_have_disjoint_exclusion_counts(originals):
    write_csv(
        originals / "reviews.csv.gz",
        ["listing_id", "id", "date", "comments"],
        [
            ["10", "", "invalid", ""],
            ["", "2", "2020-01-01", "Text."],
            ["30", "3", "2020-01-01", "Text."],
            ["10", "4", "2020-02-30", "Text."],
            ["10", "5", "2020-01-01", " \n"],
            ["10", "6", "2020-01-01", "Keep this."],
        ],
    )
    report = prepare_base(originals, originals / "base.parquet", chunk_size=2)
    assert report["input_rows"] == 6
    assert report["output_rows"] == 1
    assert report["excluded_rows"] == 5
    assert report["input_rows"] == report["output_rows"] + sum(
        report["excluded_by_reason"].values()
    )
    assert report["excluded_by_reason"] == {
        "invalid_review_id": 1,
        "invalid_listing_id": 1,
        "conflicting_review_id": 0,
        "unknown_listing": 1,
        "invalid_review_date": 1,
        "empty_text": 1,
        "duplicate_review": 0,
    }


def test_missing_metadata_remains_null(originals):
    write_csv(originals / "listings.csv.gz", ["id"], [["10"], ["20"]])
    output = originals / "base.parquet"
    report = prepare_base(originals, output)
    assert report["missing_metadata"] == {
        "district": 2,
        "neighbourhood": 2,
        "room_type": 2,
    }
    frame = pd.read_parquet(output)
    assert frame[["district", "neighbourhood", "room_type"]].isna().all().all()


def test_duplicate_listing_keys_cannot_multiply_reviews(originals):
    write_csv(originals / "listings.csv.gz", ["id"], [["10"], ["10"]])
    output = originals / "base.parquet"
    with pytest.raises(ValueError, match="no són únics"):
        prepare_base(originals, output)
    assert not output.exists()


def test_existing_output_is_not_overwritten(originals):
    output = originals / "base.parquet"
    output.write_bytes(b"existing output")
    with pytest.raises(FileExistsError):
        prepare_base(originals, output)
    assert output.read_bytes() == b"existing output"


def test_result_does_not_depend_on_chunk_size(originals):
    first = originals / "first.parquet"
    second = originals / "second.parquet"
    report_a = prepare_base(originals, first, chunk_size=1)
    report_b = prepare_base(originals, second, chunk_size=100)
    assert pq.read_table(first).equals(pq.read_table(second))
    assert report_a["excluded_by_reason"] == report_b["excluded_by_reason"]
