"""Manual labelling of the BERTopic topics (T14).

Two steps, both local:

1. ``sheet`` writes a CSV with, for each topic, its size, its keywords and the
   anonymized reviews closest to its centre, plus an empty ``label`` column.
2. ``apply`` reads the filled sheet and writes the topic table with labels,
   which is what the indicators loader expects.
"""

import argparse
import csv
import json
from collections.abc import Mapping
from pathlib import Path

import numpy as np
import pyarrow as pa
from deltalake import write_deltalake
from deltalake.exceptions import DeltaError

from sentiturbcn.embeddings import DEFAULT_TEXT_COLUMN
from sentiturbcn.topics import (
    OUTLIER_TOPIC,
    embedding_matrix,
    read_columns,
    summarize,
)

OUTLIER_LABEL = "Sense tema"
MAX_LABEL_LENGTH = 40
DEFAULT_EXAMPLES = 3
EXAMPLE_LENGTH = 300

LABELLED_TOPICS_SCHEMA = pa.schema(
    [
        pa.field("topic_id", pa.int32(), nullable=False),
        pa.field("label", pa.string(), nullable=False),
        pa.field("keywords", pa.list_(pa.string()), nullable=False),
        pa.field("review_count", pa.int64(), nullable=False),
    ]
)


def _shorten(text: str, limit: int = EXAMPLE_LENGTH) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def representative_reviews(
    review_topics: pa.Table,
    reviews: pa.Table,
    embeddings: pa.Table,
    *,
    examples: int = DEFAULT_EXAMPLES,
    text_column: str = DEFAULT_TEXT_COLUMN,
) -> dict[int, list[str]]:
    """Return, for each topic, the texts closest to the mean of its vectors.

    Ties are broken by review_id, so the result does not depend on row order.
    """
    if examples < 0:
        raise ValueError("The number of examples must not be negative.")
    texts = dict(
        zip(
            reviews["review_id"].to_pylist(),
            reviews[text_column].to_pylist(),
            strict=True,
        )
    )
    vectors = embedding_matrix(embeddings)
    position = {
        identifier: index
        for index, identifier in enumerate(embeddings["review_id"].to_pylist())
    }
    members: dict[int, list[str]] = {}
    for identifier, topic in zip(
        review_topics["review_id"].to_pylist(),
        review_topics["topic_id"].to_pylist(),
        strict=True,
    ):
        if identifier not in texts or identifier not in position:
            raise ValueError("Every assigned review needs a text and an embedding.")
        if topic != OUTLIER_TOPIC:
            members.setdefault(topic, []).append(identifier)

    result = {}
    for topic, identifiers in sorted(members.items()):
        identifiers.sort()
        matrix = vectors[[position[identifier] for identifier in identifiers]]
        centre = matrix.mean(axis=0)
        norm = np.linalg.norm(centre)
        scores = matrix @ (centre / norm) if norm else np.zeros(len(identifiers))
        # Stable sort keeps review_id order among equal scores.
        chosen: list[str] = []
        for index in np.argsort(-scores, kind="stable"):
            if len(chosen) == examples:
                break
            text = _shorten(texts[identifiers[index]])
            if text not in chosen:
                chosen.append(text)
        result[topic] = chosen
    return result


def write_sheet(
    path: Path, topics: pa.Table, examples: Mapping[int, list[str]]
) -> None:
    """Write the labelling sheet; it contains review texts, so keep it local."""
    if path.exists():
        raise FileExistsError(f"The output {path} already exists.")
    labels = {OUTLIER_TOPIC: OUTLIER_LABEL}
    width = max((len(texts) for texts in examples.values()), default=0)
    header = ["topic_id", "review_count", "keywords", "label"] + [
        f"example_{number}" for number in range(1, width + 1)
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    # BOM so that Excel opens the accents correctly.
    with path.open("x", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        for row in topics.select(["topic_id", "review_count", "keywords"]).to_pylist():
            texts = list(examples.get(row["topic_id"], []))
            writer.writerow(
                [
                    row["topic_id"],
                    row["review_count"],
                    ", ".join(row["keywords"]),
                    labels.get(row["topic_id"], ""),
                ]
                + texts
                + [""] * (width - len(texts))
            )


def read_labels(path: Path) -> dict[int, str]:
    """Read topic_id and label from a filled sheet (comma or semicolon CSV)."""
    with path.open(encoding="utf-8-sig", newline="") as file:
        sample = file.read(4096)
        file.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        reader = csv.DictReader(file, dialect=dialect)
        if not {"topic_id", "label"} <= set(reader.fieldnames or []):
            raise ValueError("The sheet needs the columns topic_id and label.")
        labels = {}
        for row in reader:
            try:
                topic = int((row["topic_id"] or "").strip())
            except ValueError:
                raise ValueError(f"Invalid topic_id: {row['topic_id']!r}.") from None
            if topic in labels:
                raise ValueError(f"The topic {topic} appears more than once.")
            labels[topic] = " ".join((row["label"] or "").split())
    return labels


def apply_labels(topics: pa.Table, labels: Mapping[int, str]) -> pa.Table:
    """Return the topic table with one non-empty, unique label per topic."""
    rows = topics.select(["topic_id", "keywords", "review_count"]).to_pylist()
    known = {row["topic_id"] for row in rows}
    unknown = sorted(set(labels) - known)
    if unknown:
        raise ValueError(f"Labels for topics that do not exist: {unknown}.")
    result = []
    for row in rows:
        label = labels.get(row["topic_id"], "").strip()
        if not label and row["topic_id"] == OUTLIER_TOPIC:
            label = OUTLIER_LABEL
        result.append(row | {"label": label})
    missing = [row["topic_id"] for row in result if not row["label"]]
    if missing:
        raise ValueError(f"Topics without a label: {missing}.")
    too_long = [
        row["topic_id"] for row in result if len(row["label"]) > MAX_LABEL_LENGTH
    ]
    if too_long:
        raise ValueError(
            f"Labels longer than {MAX_LABEL_LENGTH} characters: topics {too_long}."
        )
    seen: dict[str, int] = {}
    for row in result:
        key = row["label"].casefold()
        if key in seen:
            raise ValueError(
                f"Topics {seen[key]} and {row['topic_id']} share the label"
                f" {row['label']!r}; merge them with --max-topics or rename one."
            )
        seen[key] = row["topic_id"]
    return pa.Table.from_pylist(
        sorted(result, key=lambda row: row["topic_id"]), schema=LABELLED_TOPICS_SCHEMA
    )


def summarize_labels(labelled: pa.Table) -> dict:
    """Topic summary against the acceptance criteria, with the labels."""
    report = summarize(labelled)
    report["labels"] = {
        str(topic): label
        for topic, label in zip(
            labelled["topic_id"].to_pylist(),
            labelled["label"].to_pylist(),
            strict=True,
        )
    }
    return report


def _sheet(args: argparse.Namespace) -> dict:
    topics = read_columns(args.topics, ["topic_id", "review_count", "keywords"])
    examples = representative_reviews(
        read_columns(args.review_topics, ["review_id", "topic_id"]),
        read_columns(args.reviews, ["review_id", args.text_column]),
        read_columns(args.embeddings, ["review_id", "embedding"]),
        examples=args.examples,
        text_column=args.text_column,
    )
    write_sheet(args.output, topics, examples)
    return summarize(topics) | {"sheet": str(args.output)}


def _apply(args: argparse.Namespace) -> dict:
    if args.output.exists() and (
        not args.output.is_dir() or any(args.output.iterdir())
    ):
        raise FileExistsError(f"The output {args.output} already exists.")
    topics = read_columns(args.topics, ["topic_id", "review_count", "keywords"])
    labelled = apply_labels(topics, read_labels(args.labels))
    write_deltalake(str(args.output), labelled, mode="error")
    return summarize_labels(labelled)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    sheet = commands.add_parser("sheet", help="write the labelling sheet")
    sheet.add_argument("--topics", type=Path, required=True)
    sheet.add_argument("--review-topics", type=Path, required=True)
    sheet.add_argument("--reviews", type=Path, required=True)
    sheet.add_argument("--embeddings", type=Path, required=True)
    sheet.add_argument("--output", type=Path, required=True)
    sheet.add_argument("--examples", type=int, default=DEFAULT_EXAMPLES)
    sheet.add_argument("--text-column", default=DEFAULT_TEXT_COLUMN)
    sheet.set_defaults(handler=_sheet)

    apply = commands.add_parser("apply", help="write the topic table with labels")
    apply.add_argument("--topics", type=Path, required=True)
    apply.add_argument("--labels", type=Path, required=True)
    apply.add_argument("--output", type=Path, required=True)
    apply.set_defaults(handler=_apply)

    args = parser.parse_args()
    try:
        report = args.handler(args)
    except (OSError, ValueError, pa.ArrowException, DeltaError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
