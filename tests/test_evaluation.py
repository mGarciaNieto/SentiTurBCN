import csv
import json
import sys

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from deltalake import write_deltalake

from sentiturbcn import evaluation


def annotations():
    return pa.table(
        {
            "review_id": [str(index) for index in range(6)],
            "language": ["en"] * 6,
            "text_clean": [f"Synthetic review {index}" for index in range(6)],
            "manual_sentiment": [
                "negative",
                "negative",
                "neutral",
                "neutral",
                "positive",
                "positive",
            ],
        }
    )


def predictions():
    return pa.table(
        {
            "review_id": [str(index) for index in range(6)],
            "sentiment": [
                "negative",
                "positive",
                "neutral",
                "positive",
                "positive",
                "negative",
            ],
        }
    )


def test_metrics_against_hand_calculated_values_and_order_independent_join():
    result = evaluation.evaluate_labels(
        annotations(), predictions().take([5, 4, 3, 2, 1, 0])
    )
    overall = result["overall"]
    assert overall["accuracy"] == 0.5
    assert overall["negative_recall"] == 0.5
    assert overall["macro_f1"] == pytest.approx((0.5 + 2 / 3 + 0.4) / 3)
    assert overall["confusion_matrix"] == [[1, 0, 1], [0, 1, 1], [1, 0, 1]]
    assert result["criteria"] == {
        "macro_f1_at_least_0_65": False,
        "negative_recall_at_least_0_60": False,
        "language_f1_gap_at_most_0_10": None,
    }


def test_perfect_predictions_pass_global_criteria():
    predicted = (
        annotations()
        .select(["review_id", "manual_sentiment"])
        .rename_columns(["review_id", "sentiment"])
    )
    result = evaluation.evaluate_labels(annotations(), predicted)
    assert result["overall"]["macro_f1"] == 1
    assert result["criteria"]["macro_f1_at_least_0_65"] is True
    assert result["criteria"]["negative_recall_at_least_0_60"] is True
    assert result["language_comparison_status"] == "insufficient_language_coverage"


def test_language_f1_gap_is_checked_when_both_languages_cover_all_classes():
    first = annotations()
    second = first.set_column(0, "review_id", pa.array([f"es-{i}" for i in range(6)]))
    second = second.set_column(1, "language", pa.array(["es"] * 6))
    labels = pa.concat_tables([first, second])
    expected = first["manual_sentiment"].to_pylist()
    predicted = pa.table(
        {"review_id": labels["review_id"], "sentiment": expected + ["positive"] * 6}
    )
    result = evaluation.evaluate_labels(labels, predicted)
    assert result["overall"]["macro_f1"] == pytest.approx(2 / 3)
    assert result["by_language"]["en"]["macro_f1"] == 1
    assert result["by_language"]["es"]["macro_f1"] == pytest.approx(1 / 6)
    assert result["criteria"]["language_f1_gap_at_most_0_10"] is False


def test_missing_classes_are_explicit_and_do_not_pass_unassessable_criteria():
    labels = annotations().slice(4, 2)
    predicted = pa.table({"review_id": ["4", "5"], "sentiment": ["positive"] * 2})
    result = evaluation.evaluate_labels(labels, predicted)
    assert result["overall"]["macro_f1"] == pytest.approx(1 / 3)
    assert result["class_coverage_status"] == "missing_manual_classes"
    assert result["criteria"]["macro_f1_at_least_0_65"] is None
    assert result["criteria"]["negative_recall_at_least_0_60"] is None


def test_prediction_extras_are_counted_but_missing_matches_are_rejected():
    result = evaluation.evaluate_labels(annotations().slice(0, 3), predictions())
    assert result["prediction_rows_not_evaluated"] == 3
    with pytest.raises(ValueError, match="no prediction"):
        evaluation.evaluate_labels(annotations(), predictions().slice(0, 5))


@pytest.mark.parametrize(
    "field,value",
    [
        ("manual_sentiment", ""),
        ("manual_sentiment", "unknown"),
        ("manual_sentiment", None),
        ("language", ""),
        ("review_id", " "),
    ],
)
def test_incomplete_or_invalid_annotations_are_rejected(field, value):
    labels = annotations()
    values = labels[field].to_pylist()
    values[0] = value
    labels = labels.set_column(
        labels.column_names.index(field), field, pa.array(values, type=pa.string())
    )
    with pytest.raises(ValueError):
        evaluation.evaluate_labels(labels, predictions())


def test_duplicate_ids_on_either_side_are_rejected():
    with pytest.raises(ValueError, match="not unique"):
        evaluation.evaluate_labels(
            pa.concat_tables([annotations(), annotations()]), predictions()
        )
    with pytest.raises(ValueError, match="not unique"):
        evaluation.evaluate_labels(
            annotations(), pa.concat_tables([predictions(), predictions()])
        )


def test_empty_annotations_are_rejected():
    with pytest.raises(ValueError, match="empty"):
        evaluation.evaluate_labels(annotations().slice(0, 0), predictions())


def test_annotation_sampling_is_blind_reproducible_and_preserves_text_and_large_ids():
    table = annotations().set_column(
        0, "review_id", pa.array([str(9007199254740992 + i) for i in range(6)])
    )
    sample = evaluation.annotation_sample(table, sample_size=3)
    reversed_input = table.take([5, 4, 3, 2, 1, 0])
    assert sample.equals(evaluation.annotation_sample(reversed_input, sample_size=3))
    assert sample.column_names == evaluation.ANNOTATION_COLUMNS
    assert sample["manual_sentiment"].to_pylist() == [""] * 3
    original = {row["review_id"]: row for row in table.to_pylist()}
    assert all(
        row["text_clean"] == original[row["review_id"]]["text_clean"]
        for row in sample.to_pylist()
    )


def test_prepare_cli_then_manual_labels_and_delta_evaluation(
    tmp_path, monkeypatch, capsys
):
    source, labels, predicted, report = (
        tmp_path / "silver.parquet",
        tmp_path / "labels.csv",
        tmp_path / "predictions",
        tmp_path / "report.json",
    )
    pq.write_table(annotations(), source)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "evaluation",
            "prepare",
            "--input",
            str(source),
            "--output",
            str(labels),
            "--sample-size",
            "6",
        ],
    )
    evaluation.main()
    assert json.loads(capsys.readouterr().out)["manual_labels"] == "pending"
    with labels.open(newline="", encoding="utf-8") as stream:
        records = list(csv.DictReader(stream))
    assert all(row["manual_sentiment"] == "" for row in records)
    reference = {
        row["review_id"]: row["manual_sentiment"] for row in annotations().to_pylist()
    }
    for row in records:
        row["manual_sentiment"] = reference[row["review_id"]]
    with labels.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=evaluation.ANNOTATION_COLUMNS)
        writer.writeheader()
        writer.writerows(records)
    write_deltalake(str(predicted), predictions())
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "evaluation",
            "evaluate",
            "--labels",
            str(labels),
            "--predictions",
            str(predicted),
            "--output",
            str(report),
            "--model-revision",
            "test-hash",
        ],
    )
    evaluation.main()
    stored = json.loads(report.read_text(encoding="utf-8"))
    assert stored["overall"]["rows"] == 6
    assert stored["model_revision"] == "test-hash"
    assert "Synthetic review" not in report.read_text(encoding="utf-8")
    before = report.read_bytes()
    with pytest.raises(SystemExit):
        evaluation.main()
    assert report.read_bytes() == before


def test_pending_labels_fail_without_publishing_a_report(tmp_path, monkeypatch):
    labels, predictions_path, report = (
        tmp_path / "labels.csv",
        tmp_path / "predictions.parquet",
        tmp_path / "report.json",
    )
    pending = evaluation.annotation_sample(annotations(), sample_size=3)
    with labels.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=evaluation.ANNOTATION_COLUMNS)
        writer.writeheader()
        writer.writerows(pending.to_pylist())
    pq.write_table(predictions(), predictions_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "evaluation",
            "evaluate",
            "--labels",
            str(labels),
            "--predictions",
            str(predictions_path),
            "--output",
            str(report),
            "--model-revision",
            "test-hash",
        ],
    )
    with pytest.raises(SystemExit):
        evaluation.main()
    assert not report.exists()
