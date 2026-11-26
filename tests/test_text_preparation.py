import json
import subprocess
import sys

import pyarrow as pa
import pytest

from sentiturbcn.storage import read_sample, synthetic_sample, write_local_sample
from sentiturbcn.text_preparation import prepare_reviews, prepare_text


@pytest.mark.parametrize(
    "text,expected",
    [
        ("  Great\n\troom!  ", "Great room!"),
        ("<p>NOT clean!</p><br />Very noisy 😞", "NOT clean! Very noisy 😞"),
        ("Quiet&nbsp;room &amp; terrace", "Quiet room & terrace"),
        ("Cafe\u0301 \u200broom\ufeff", "Café room"),
        ("[PERSON] and <PERSON> loved it!", "[PERSON] and <PERSON> loved it!"),
        ("Not good, wouldn't return... 😡", "Not good, wouldn't return... 😡"),
        ('<a href="https://example.org">Lovely place</a>', "Lovely place"),
    ],
)
def test_text_preparation(text, expected):
    assert prepare_text(text) == expected


@pytest.mark.parametrize("text", [None, 123, "", " \n", "<p>&nbsp;</p>", "\u200b"])
def test_invalid_or_empty_text_is_rejected(text):
    with pytest.raises(ValueError):
        prepare_text(text)


def formatted_sample():
    sample = synthetic_sample()
    return sample.set_column(
        sample.column_names.index("text_clean"),
        sample.schema.field("text_clean"),
        pa.array([" <p>Not quiet!</p> ", "[PERSON] liked it 😊", "Cafe\u0301"]),
    )


def test_sample_preserves_contract_metadata_order_and_input():
    sample = formatted_sample()
    before = sample.to_pylist()
    prepared = prepare_reviews(sample)
    assert prepared.schema == sample.schema
    assert prepared.drop(["text_clean"]).equals(sample.drop(["text_clean"]))
    assert prepared["text_clean"].to_pylist() == [
        "Not quiet!",
        "[PERSON] liked it 😊",
        "Café",
    ]
    assert sample.to_pylist() == before
    assert prepare_reviews(sample).equals(prepared)


def test_raw_text_and_non_english_inputs_are_rejected():
    with pytest.raises(ValueError):
        prepare_reviews(
            synthetic_sample().rename_columns(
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
        )
    sample = synthetic_sample()
    with pytest.raises(ValueError):
        prepare_reviews(sample.set_column(4, "language", pa.array(["es"] * 3)))


def test_cli_roundtrip_and_existing_output(tmp_path):
    source, output = tmp_path / "silver.parquet", tmp_path / "prepared.parquet"
    sample = formatted_sample()
    write_local_sample(sample, source)
    command = [
        sys.executable,
        "-m",
        "sentiturbcn.text_preparation",
        "--input",
        str(source),
        "--output",
        str(output),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    assert json.loads(result.stdout) == {"rows": 3, "changed_texts": 2}
    assert read_sample(output).equals(prepare_reviews(sample))
    assert read_sample(source).equals(sample)
    repeated = subprocess.run(command, capture_output=True, text=True)
    assert repeated.returncode == 1
    assert read_sample(output).equals(prepare_reviews(sample))
