import json
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from sentiturbcn.storage import SILVER_SCHEMA, read_sample, synthetic_sample


@pytest.fixture
def anonymize_sample():
    pytest.importorskip("phonenumbers")
    from sentiturbcn.anonymization import anonymize_sample

    return anonymize_sample


class ExampleNames:
    def pipe(self, texts):
        name = "Alice Example"
        for text in texts:
            start = text.find(name)
            entities = []
            if start >= 0:
                entities.append(
                    SimpleNamespace(
                        start_char=start, end_char=start + len(name), label_="PERSON"
                    )
                )
            yield SimpleNamespace(ents=entities)


def labelled_reviews():
    records = synthetic_sample().to_pylist()
    texts = [
        "<p>Not quiet! 😠 Alice Example gave me alice&amp;#64;example.org "
        "and +34 612 345 678.</p>",
        "Better than I expected.",
        "El piso era tranquilo.",
    ]
    for record, text in zip(records, texts, strict=True):
        del record["text_clean"]
        record["text"] = text
        record["reviewer_name"] = "Private Column"
    records[-1]["language"] = "es"
    return pa.Table.from_pylist(records)


def test_masks_contacts_and_names_in_english_silver_only(tmp_path, anonymize_sample):
    source, output = tmp_path / "languages.parquet", tmp_path / "silver.parquet"
    reviews = labelled_reviews()
    pq.write_table(reviews, source)

    report = anonymize_sample(source, output, nlp=ExampleNames(), sample_size=2)

    silver = read_sample(output, expected_rows=2)
    assert silver.schema == SILVER_SCHEMA
    metadata = [name for name in SILVER_SCHEMA.names if name != "text_clean"]
    assert (
        silver.select(metadata).to_pylist()
        == reviews.slice(0, 2).select(metadata).to_pylist()
    )
    assert silver["text_clean"].to_pylist() == [
        "Not quiet! 😠 [PERSON] gave me [EMAIL] and [PHONE].",
        "Better than I expected.",
    ]
    assert pq.read_table(source).equals(reviews)
    for private_value in (
        "Alice Example",
        "alice@example.org",
        "+34 612 345 678",
        "Private Column",
        "synthetic-001",
        "El piso era tranquilo.",
    ):
        assert private_value not in json.dumps(report)


def test_sample_is_reproducible_after_reordering(tmp_path, anonymize_sample):
    reviews = labelled_reviews()
    generated = []
    for index, ordered in enumerate((reviews, reviews.take([2, 1, 0]))):
        source = tmp_path / f"input-{index}.parquet"
        output = tmp_path / f"output-{index}.parquet"
        pq.write_table(ordered, source)
        anonymize_sample(source, output, nlp=ExampleNames(), sample_size=1, seed=42)
        generated.append(read_sample(output, expected_rows=1))

    assert generated[0].equals(generated[1])


def test_failure_does_not_publish_or_replace_silver(tmp_path, anonymize_sample):
    source, output = tmp_path / "languages.parquet", tmp_path / "silver.parquet"
    pq.write_table(labelled_reviews(), source)

    with pytest.raises(ValueError):
        anonymize_sample(source, output, nlp=ExampleNames(), sample_size=3)
    assert not output.exists()

    anonymize_sample(source, output, nlp=ExampleNames(), sample_size=2)
    existing = output.read_bytes()
    with pytest.raises(FileExistsError):
        anonymize_sample(source, output, nlp=ExampleNames(), sample_size=1)
    assert output.read_bytes() == existing
