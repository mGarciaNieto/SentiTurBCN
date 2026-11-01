from datetime import date

import pyarrow as pa
import pytest

from sentiturbcn.preparation import BASE_SCHEMA
from sentiturbcn.sampling import (
    SAMPLING_ALGORITHM,
    select_review_ids,
    select_reviews,
)
from sentiturbcn.storage import synthetic_sample


@pytest.fixture
def candidates():
    schema = pa.schema([*BASE_SCHEMA, pa.field("language", pa.string())])
    return pa.Table.from_pylist(
        [
            {
                "review_id": f"synthetic-{index:04d}",
                "listing_id": f"synthetic-listing-{index % 12:02d}",
                "review_date": date(2020, 1, 1),
                "text": f"  Synthetic review {index}: quiet room! 😊\n",
                "district": "Synthetic district" if index % 2 else None,
                "neighbourhood": None,
                "room_type": "Private room",
                "language": "en",
            }
            for index in range(1200)
        ],
        schema=schema,
    )


def test_default_sample_has_1000_unique_rows_and_repeats_exactly(candidates):
    first = select_reviews(candidates)
    second = select_reviews(candidates)
    assert first.num_rows == 1000
    assert len(set(first["review_id"].to_pylist())) == 1000
    assert first.equals(second)
    assert first["review_id"].to_pylist() == sorted(first["review_id"].to_pylist())


def test_reordering_input_does_not_change_the_result(candidates):
    reversed_input = candidates.take(list(reversed(range(candidates.num_rows))))
    rotated_input = candidates.take(list(range(300, 1200)) + list(range(300)))
    expected = select_reviews(candidates)
    assert select_reviews(reversed_input).equals(expected)
    assert select_reviews(rotated_input).equals(expected)


def test_changed_seed_changes_selection_for_the_reference_pool(candidates):
    assert (
        select_reviews(candidates, seed=42)["review_id"].to_pylist()
        != select_reviews(candidates, seed=43)["review_id"].to_pylist()
    )


def test_selected_rows_preserve_every_field_and_the_input_is_unchanged(candidates):
    before = candidates.to_pylist()
    selected = select_reviews(candidates)
    original = {row["review_id"]: row for row in before}
    assert selected.schema == candidates.schema
    assert all(row == original[row["review_id"]] for row in selected.to_pylist())
    assert candidates.to_pylist() == before


def test_reference_selection_is_pinned_to_algorithm_version():
    identifiers = [f"synthetic-{index:03d}" for index in range(1, 21)]
    assert SAMPLING_ALGORITHM == "sha256-v1"
    assert select_review_ids(identifiers, sample_size=5, seed=42) == [
        "synthetic-002",
        "synthetic-004",
        "synthetic-013",
        "synthetic-014",
        "synthetic-019",
    ]


def test_insufficient_candidates_are_rejected(candidates):
    with pytest.raises(ValueError, match="prou ressenyes"):
        select_reviews(candidates.slice(0, 999))


@pytest.mark.parametrize("sample_size", [0, -1, 1.5])
def test_invalid_sample_sizes_are_rejected(sample_size):
    with pytest.raises(ValueError, match="enter positiu"):
        select_review_ids(["1", "2"], sample_size=sample_size)


@pytest.mark.parametrize("language", ["es", None, ""])
def test_undetected_or_non_english_rows_are_rejected(language):
    table = pa.table({"review_id": ["1", "2"], "language": ["en", language]})
    with pytest.raises(ValueError, match="anglès|nuls"):
        select_reviews(table, sample_size=1)


def test_missing_language_labels_are_rejected(candidates):
    with pytest.raises(ValueError, match="Falten els camps"):
        select_reviews(candidates.drop(["language"]))


def test_duplicate_ids_are_not_silently_removed():
    with pytest.raises(ValueError, match="no són únics"):
        select_review_ids(["1", "1", "2"], sample_size=2)


def test_large_ids_remain_distinct_strings():
    identifiers = ["9007199254740992", "9007199254740993"]
    assert select_review_ids(identifiers, sample_size=2) == identifiers
    with pytest.raises(ValueError, match="cadenes de text"):
        select_review_ids([9007199254740992, 9007199254740993], sample_size=2)


def test_already_prepared_silver_rows_can_also_be_selected():
    sample = synthetic_sample()
    selected = select_reviews(sample, sample_size=2)
    assert selected.num_rows == 2
    assert selected.schema == sample.schema
    original = {row["review_id"]: row for row in sample.to_pylist()}
    assert all(row == original[row["review_id"]] for row in selected.to_pylist())
