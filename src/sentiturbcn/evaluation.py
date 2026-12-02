"""Evaluate sentiment predictions against independently annotated reviews."""

import argparse
import csv
import io
import json
import tempfile
from importlib.metadata import version
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from deltalake import DeltaTable
from deltalake.exceptions import DeltaError
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    precision_recall_fscore_support,
)

from sentiturbcn.sampling import select_review_ids
from sentiturbcn.sentiment import LABELS, MODEL_NAME

ANNOTATION_COLUMNS = ["review_id", "language", "text_clean", "manual_sentiment"]


def _validate_columns(table: pa.Table, names: list[str]) -> None:
    for name in names:
        if table.column_names.count(name) != 1:
            raise ValueError(f"The {name} column is required exactly once.")
        column = table[name]
        if not (
            pa.types.is_string(column.type) or pa.types.is_large_string(column.type)
        ):
            raise ValueError(f"The {name} column must contain strings.")
        if any(value is None or not value.strip() for value in column.to_pylist()):
            raise ValueError(f"The {name} column contains missing values.")
    identifiers = table["review_id"].to_pylist()
    if any(value != value.strip() for value in identifiers):
        raise ValueError("Review identifiers must be trimmed.")
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("Review identifiers are not unique.")


def annotation_sample(
    table: pa.Table, *, sample_size: int = 200, seed: int = 42
) -> pa.Table:
    """Select a reproducible uniform sample without exposing model predictions."""
    _validate_columns(table, ["review_id", "language", "text_clean"])
    identifiers = select_review_ids(
        table["review_id"].to_pylist(), sample_size=sample_size, seed=seed
    )
    selected = table.filter(
        pc.is_in(table["review_id"], value_set=pa.array(identifiers))
    )
    selected = selected.select(["review_id", "language", "text_clean"]).sort_by(
        "review_id"
    )
    return selected.append_column(
        "manual_sentiment", pa.array([""] * selected.num_rows)
    )


def _metrics(expected: list[str], predicted: list[str]) -> dict:
    precision, recall, f1, support = precision_recall_fscore_support(
        expected, predicted, labels=list(LABELS), zero_division=0
    )
    return {
        "rows": len(expected),
        "accuracy": float(accuracy_score(expected, predicted)),
        "macro_f1": float(f1.mean()),
        "negative_recall": float(recall[0]),
        "classes": {
            label: {
                "precision": float(precision[index]),
                "recall": float(recall[index]),
                "f1": float(f1[index]),
                "support": int(support[index]),
            }
            for index, label in enumerate(LABELS)
        },
        "confusion_matrix": confusion_matrix(
            expected, predicted, labels=list(LABELS)
        ).tolist(),
        "all_classes_represented": bool((support > 0).all()),
    }


def evaluate_labels(annotations: pa.Table, predictions: pa.Table) -> dict:
    """Join by review_id, evaluating every manually labelled row exactly once."""
    _validate_columns(annotations, ["review_id", "language", "manual_sentiment"])
    _validate_columns(predictions, ["review_id", "sentiment"])
    if not annotations.num_rows:
        raise ValueError("The annotated sample is empty.")
    for table, column in (
        (annotations, "manual_sentiment"),
        (predictions, "sentiment"),
    ):
        if not set(table[column].to_pylist()).issubset(LABELS):
            raise ValueError("Labels must be negative, neutral or positive.")
    by_id = dict(
        zip(
            predictions["review_id"].to_pylist(),
            predictions["sentiment"].to_pylist(),
            strict=True,
        )
    )
    identifiers = annotations["review_id"].to_pylist()
    if not set(identifiers).issubset(by_id):
        raise ValueError("Some annotated reviews have no prediction.")
    expected = annotations["manual_sentiment"].to_pylist()
    predicted = [by_id[identifier] for identifier in identifiers]
    languages = annotations["language"].to_pylist()
    overall = _metrics(expected, predicted)
    per_language = {}
    for language in sorted(set(languages)):
        positions = [
            index for index, value in enumerate(languages) if value == language
        ]
        metrics = _metrics(
            [expected[i] for i in positions], [predicted[i] for i in positions]
        )
        metrics["macro_f1_gap"] = abs(metrics["macro_f1"] - overall["macro_f1"])
        per_language[language] = metrics
    coverage = overall["all_classes_represented"]
    multilingual = len(per_language) > 1 and all(
        item["all_classes_represented"] for item in per_language.values()
    )
    return {
        "label_order": list(LABELS),
        "confusion_matrix_axes": {"rows": "manual", "columns": "predicted"},
        "overall": overall,
        "by_language": per_language,
        "prediction_rows_not_evaluated": predictions.num_rows - annotations.num_rows,
        "criteria": {
            "macro_f1_at_least_0_65": overall["macro_f1"] >= 0.65 if coverage else None,
            "negative_recall_at_least_0_60": overall["negative_recall"] >= 0.60
            if overall["classes"]["negative"]["support"]
            else None,
            "language_f1_gap_at_most_0_10": all(
                item["macro_f1_gap"] <= 0.10 for item in per_language.values()
            )
            if multilingual
            else None,
        },
        "class_coverage_status": "complete" if coverage else "missing_manual_classes",
        "language_comparison_status": "assessed"
        if multilingual
        else "insufficient_language_coverage",
    }


def _publish_text(output: Path, content: str) -> None:
    if output.exists():
        raise FileExistsError("The output already exists; choose another path.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=output.parent, suffix=".part", delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
    try:
        temporary_path.write_text(content, encoding="utf-8")
        output.hardlink_to(temporary_path)
    finally:
        temporary_path.unlink(missing_ok=True)


def _read_annotations(source: Path) -> pa.Table:
    with source.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ANNOTATION_COLUMNS:
            raise ValueError("Unexpected annotation CSV columns or order.")
        rows = list(reader)
    if any(set(row) != set(ANNOTATION_COLUMNS) or None in row.values() for row in rows):
        raise ValueError("Malformed annotation CSV.")
    return pa.Table.from_pylist(
        rows,
        schema=pa.schema([pa.field(name, pa.string()) for name in ANNOTATION_COLUMNS]),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare")
    prepare.add_argument("--input", type=Path, required=True)
    prepare.add_argument("--output", type=Path, required=True)
    prepare.add_argument("--sample-size", type=int, default=200)
    prepare.add_argument("--seed", type=int, default=42)
    evaluate = commands.add_parser("evaluate")
    evaluate.add_argument("--labels", type=Path, required=True)
    evaluate.add_argument("--predictions", type=Path, required=True)
    evaluate.add_argument("--output", type=Path, required=True)
    evaluate.add_argument("--model-revision", required=True)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            sample = annotation_sample(
                pq.read_table(args.input), sample_size=args.sample_size, seed=args.seed
            )
            stream = io.StringIO(newline="")
            writer = csv.DictWriter(stream, fieldnames=ANNOTATION_COLUMNS)
            writer.writeheader()
            writer.writerows(sample.to_pylist())
            _publish_text(args.output, stream.getvalue())
            report = {
                "rows": sample.num_rows,
                "seed": args.seed,
                "manual_labels": "pending",
            }
        else:
            if not args.model_revision.strip():
                raise ValueError("A model revision is required.")
            if (args.predictions / "_delta_log").is_dir():
                predictions = (
                    DeltaTable(str(args.predictions))
                    .to_pyarrow_dataset()
                    .to_table(columns=["review_id", "sentiment"])
                )
            else:
                predictions = pq.read_table(
                    args.predictions, columns=["review_id", "sentiment"]
                )
            report = evaluate_labels(_read_annotations(args.labels), predictions)
            report.update(
                {
                    "model": MODEL_NAME,
                    "model_revision": args.model_revision,
                    "scikit_learn_version": version("scikit-learn"),
                }
            )
            _publish_text(args.output, json.dumps(report, ensure_ascii=False, indent=2))
    except (OSError, ValueError, pa.ArrowException, DeltaError):
        parser.exit(
            1,
            "Error: check input contracts, completed manual labels and output path.\n",
        )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
