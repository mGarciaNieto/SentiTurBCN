from datetime import date

import pyarrow as pa
import pytest

from sentiturbcn.storage import (
    SILVER_SCHEMA,
    read_sample,
    synthetic_sample,
    validate_silver,
    write_local_sample,
)


def change_column(table, name, values, kind):
    index = table.column_names.index(name)
    return table.set_column(index, name, pa.array(values, type=kind))


def test_parquet_roundtrip_preserves_values_types_and_null_metadata(tmp_path):
    sample = synthetic_sample()
    path = tmp_path / "sample.parquet"
    write_local_sample(sample, path, expected_rows=3)
    restored = read_sample(path, expected_rows=3)
    assert restored.schema == SILVER_SCHEMA
    assert restored.equals(sample)
    assert restored["district"].null_count == 2
    assert restored["review_date"][0].as_py() == date(2020, 1, 1)


def test_raw_base_cannot_be_mistaken_for_silver():
    raw = (
        synthetic_sample()
        .rename_columns(
            [
                "review_id",
                "listing_id",
                "review_date",
                "text",
                "language",
                "district",
                "neighbourhood",
                "room_type",
            ]
        )
        .drop(["language"])
    )
    with pytest.raises(ValueError, match="vuit columnes"):
        validate_silver(raw)


def test_extra_personal_columns_are_rejected():
    sample = synthetic_sample().append_column("reviewer_name", ["A", "B", "C"])
    with pytest.raises(ValueError, match="vuit columnes"):
        validate_silver(sample)


def test_duplicate_review_ids_are_rejected():
    sample = change_column(
        synthetic_sample(), "review_id", ["1", "1", "2"], pa.string()
    )
    with pytest.raises(ValueError, match="no són únics"):
        validate_silver(sample)


@pytest.mark.parametrize(
    "column, values, message",
    [
        ("text_clean", ["", "Text", "Text"], "textos buits"),
        ("listing_id", ["1", None, "3"], "valors nuls"),
        ("review_id", [" 1", "2", "3"], "espais als extrems"),
        ("language", ["en", "es", "en"], "només anglès"),
    ],
)
def test_invalid_required_values_are_rejected(column, values, message):
    sample = change_column(synthetic_sample(), column, values, pa.string())
    with pytest.raises(ValueError, match=message):
        validate_silver(sample)


def test_numeric_ids_are_rejected_instead_of_being_cast_to_text():
    sample = change_column(
        synthetic_sample(),
        "review_id",
        [9007199254740992, 9007199254740993, 3],
        pa.int64(),
    )
    with pytest.raises(ValueError, match="Tipus de dades incorrecte"):
        validate_silver(sample)


def test_empty_and_wrong_sized_samples_are_rejected():
    with pytest.raises(ValueError, match="buida"):
        validate_silver(synthetic_sample().slice(0, 0))
    with pytest.raises(ValueError, match="recompte"):
        validate_silver(synthetic_sample(), expected_rows=1000)


def test_existing_export_is_preserved(tmp_path):
    path = tmp_path / "sample.parquet"
    path.write_bytes(b"existing file")
    with pytest.raises(FileExistsError):
        write_local_sample(synthetic_sample(), path)
    assert path.read_bytes() == b"existing file"


def test_column_order_and_arrow_string_width_are_normalized():
    sample = change_column(
        synthetic_sample(), "text_clean", ["A", "B", "C"], pa.large_string()
    )
    reordered = sample.select(list(reversed(sample.column_names)))
    restored = validate_silver(reordered)
    assert restored.schema == SILVER_SCHEMA
    assert restored["text_clean"].type == pa.string()


def test_invalid_sample_does_not_create_an_export(tmp_path):
    path = tmp_path / "sample.parquet"
    invalid = synthetic_sample().drop(["text_clean"])
    with pytest.raises(ValueError):
        write_local_sample(invalid, path)
    assert not path.exists()
    assert not list(tmp_path.iterdir())
