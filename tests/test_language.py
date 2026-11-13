import json
import subprocess
import sys

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from sentiturbcn.language import detect_language, label_parquet, label_reviews
from sentiturbcn.sampling import select_reviews

TEXTS = {
    "en": (
        "The apartment was very clean and comfortable. "
        "We enjoyed our stay and the quiet neighbourhood."
    ),
    "es": (
        "El apartamento estaba muy limpio y era muy cómodo. "
        "Disfrutamos de la estancia y del barrio tranquilo."
    ),
    "ca": (
        "L'apartament era molt net i còmode. Hem gaudit de l'estada "
        "i del barri tranquil, a prop de la platja."
    ),
    "fr": (
        "Nous avons passé un excellent séjour dans cet appartement "
        "très propre et confortable."
    ),
}


@pytest.mark.parametrize("language,text", TEXTS.items())
def test_detects_reference_languages(language, text):
    assert detect_language(text) == language


@pytest.mark.parametrize("text", [None, "", " \n\t", "12345", "😊!? --"])
def test_undetectable_text(text):
    assert detect_language(text) == "und"


def test_labels_preserve_rows_and_repeat_after_reordering():
    table = pa.table(
        {"review_id": ["1", "2", "3"], "text": [TEXTS["en"], "short", None]}
    )
    result = label_reviews(table)
    assert result.drop(["language"]).equals(table)
    assert result.equals(label_reviews(table))
    reverse = table.take([2, 1, 0])
    assert label_reviews(reverse).equals(result.take([2, 1, 0]))
    english = result.filter(pa.compute.equal(result["language"], "en"))
    assert select_reviews(english, sample_size=1).num_rows == 1


@pytest.mark.parametrize(
    "table",
    [
        pa.table({"review_id": ["1"]}),
        pa.table({"review_id": ["1"], "text": [1]}),
        pa.table({"review_id": ["1"], "text": ["hello"], "language": ["en"]}),
    ],
)
def test_invalid_schema_is_rejected(table):
    with pytest.raises(ValueError):
        label_reviews(table)


def test_parquet_batches_report_and_no_overwrite(tmp_path):
    table = pa.table(
        {"review_id": ["1", "2", "3"], "text": [TEXTS["en"], TEXTS["es"], None]}
    )
    source, output = tmp_path / "base.parquet", tmp_path / "labelled.parquet"
    pq.write_table(table, source)
    report = label_parquet(source, output, batch_size=1)
    assert report["counts_by_language"] == {"en": 1, "es": 1, "und": 1}
    assert report["rows"] == 3
    assert report["anonymized"] is False
    assert pq.read_table(output).equals(label_reviews(table))
    with pytest.raises(FileExistsError):
        label_parquet(source, output)
    assert pq.read_table(source).equals(table)


def test_empty_parquet_and_cli(tmp_path):
    source, output = tmp_path / "base.parquet", tmp_path / "labelled.parquet"
    table = pa.table(
        {
            "review_id": pa.array([], type=pa.string()),
            "text": pa.array([], type=pa.string()),
        }
    )
    pq.write_table(table, source)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "sentiturbcn.language",
            "--input",
            str(source),
            "--output",
            str(output),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(result.stdout)["rows"] == 0
    assert pq.read_table(output).column_names == ["review_id", "text", "language"]


def test_failed_detection_publishes_no_partial_output(tmp_path, monkeypatch):
    source, output = tmp_path / "base.parquet", tmp_path / "labelled.parquet"
    pq.write_table(pa.table({"review_id": ["1"], "text": [TEXTS["en"]]}), source)

    def fail(*args, **kwargs):
        raise RuntimeError("Synthetic failure")

    monkeypatch.setattr("sentiturbcn.language.label_reviews", fail)
    with pytest.raises(RuntimeError, match="Synthetic failure"):
        label_parquet(source, output)
    assert not output.exists()
    assert list(tmp_path.iterdir()) == [source]
