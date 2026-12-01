import csv
import sys

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from deltalake import DeltaTable, write_deltalake

from sentiturbcn import topic_labels
from sentiturbcn.embeddings import EMBEDDING_DIMENSION, EMBEDDINGS_SCHEMA
from sentiturbcn.topic_labels import (
    LABELLED_TOPICS_SCHEMA,
    OUTLIER_LABEL,
    apply_labels,
    read_labels,
    representative_reviews,
    summarize_labels,
    write_sheet,
)
from sentiturbcn.topics import TOPICS_SCHEMA


def topics(*rows):
    """Rows: (topic_id, review_count, keywords)."""
    return pa.Table.from_pylist(
        [
            {"topic_id": topic, "review_count": count, "keywords": keywords}
            for topic, count, keywords in rows
        ],
        schema=TOPICS_SCHEMA,
    )


TOPICS = topics((-1, 2, []), (0, 3, ["clean", "towels"]), (1, 2, ["metro", "beach"]))


def vector(*values):
    result = np.zeros(EMBEDDING_DIMENSION, dtype=np.float32)
    result[: len(values)] = values
    return result / np.linalg.norm(result)


# Review id, topic, text, vector. Topic 0 points to the first axis; the two
# reviews of topic 1 are tied, so review_id decides.
REVIEWS = [
    ("r1", 0, "Very clean flat.", vector(1, 0)),
    ("r2", 0, "Clean, but the towels were old.", vector(1, 1)),
    ("r3", 0, "Spotless   and\nclean.", vector(1, 0.1)),
    ("r4", 1, "Close to the metro.", vector(0, 1)),
    ("r5", 1, "Ten minutes to the beach.", vector(0, 1)),
    ("r6", -1, "Nice.", vector(1, 1)),
    ("r7", -1, "Ok.", vector(0, 1)),
]


def inputs(order=None):
    rows = [REVIEWS[index] for index in (order or range(len(REVIEWS)))]
    review_topics = pa.table(
        {"review_id": [r[0] for r in rows], "topic_id": [r[1] for r in rows]}
    )
    reviews = pa.table(
        {"review_id": [r[0] for r in rows], "text_clean": [r[2] for r in rows]}
    )
    embeddings = pa.Table.from_arrays(
        [
            pa.array([r[0] for r in rows]),
            pa.FixedSizeListArray.from_arrays(
                pa.array(np.concatenate([r[3] for r in rows]), pa.float32()),
                EMBEDDING_DIMENSION,
            ),
        ],
        schema=EMBEDDINGS_SCHEMA,
    )
    return review_topics, reviews, embeddings


def test_examples_are_the_reviews_closest_to_the_topic_centre():
    examples = representative_reviews(*inputs(), examples=2)
    assert examples == {
        0: ["Spotless and clean.", "Very clean flat."],
        1: ["Close to the metro.", "Ten minutes to the beach."],
    }


def test_examples_do_not_depend_on_row_order():
    assert representative_reviews(*inputs()) == representative_reviews(
        *inputs([6, 5, 4, 3, 2, 1, 0])
    )


def test_repeated_texts_are_shown_once():
    review_topics, reviews, embeddings = inputs()
    reviews = reviews.set_column(1, "text_clean", pa.array(["Same text."] * 7))
    examples = representative_reviews(review_topics, reviews, embeddings)
    assert examples == {0: ["Same text."], 1: ["Same text."]}


def test_long_examples_are_shortened():
    review_topics, reviews, embeddings = inputs()
    reviews = reviews.set_column(1, "text_clean", pa.array(["word " * 200] * 7))
    examples = representative_reviews(review_topics, reviews, embeddings)
    assert all(len(text) <= 300 and text.endswith("…") for text in examples[0])


def test_reviews_without_text_are_rejected():
    review_topics, reviews, embeddings = inputs()
    with pytest.raises(ValueError, match="text and an embedding"):
        representative_reviews(review_topics, reviews.slice(1), embeddings)


def test_sheet_round_trip_keeps_labels_and_prefills_the_outlier(tmp_path):
    path = tmp_path / "labels.csv"
    write_sheet(path, TOPICS, {0: ["Very clean flat."], 1: ["Close to the metro."]})
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    assert [row["topic_id"] for row in rows] == ["-1", "0", "1"]
    assert rows[0]["label"] == OUTLIER_LABEL
    assert rows[1]["keywords"] == "clean, towels"
    assert rows[1]["example_1"] == "Very clean flat."
    assert read_labels(path) == {-1: OUTLIER_LABEL, 0: "", 1: ""}


def test_sheet_is_never_overwritten(tmp_path):
    path = tmp_path / "labels.csv"
    path.write_text("keep")
    with pytest.raises(FileExistsError):
        write_sheet(path, TOPICS, {})
    assert path.read_text() == "keep"


def test_semicolon_sheets_from_excel_are_read(tmp_path):
    path = tmp_path / "labels.csv"
    path.write_text(
        "topic_id;review_count;label\n-1;2;\n0;3;  Neteja  \n1;2;Ubicació\n",
        encoding="utf-8-sig",
    )
    assert read_labels(path) == {-1: "", 0: "Neteja", 1: "Ubicació"}


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("topic_id,name\n0,Neteja\n", "columns"),
        ("topic_id,label\nzero,Neteja\n", "Invalid topic_id"),
        ("topic_id,label\n0,Neteja\n0,Soroll\n", "more than once"),
    ],
)
def test_malformed_sheets_are_rejected(tmp_path, content, message):
    path = tmp_path / "labels.csv"
    path.write_text(content)
    with pytest.raises(ValueError, match=message):
        read_labels(path)


def test_labels_are_applied_and_the_outlier_gets_a_default():
    labelled = apply_labels(TOPICS, {0: "Neteja", 1: "Ubicació"})
    assert labelled.schema == LABELLED_TOPICS_SCHEMA
    assert labelled.to_pylist() == [
        {"topic_id": -1, "label": OUTLIER_LABEL, "keywords": [], "review_count": 2},
        {
            "topic_id": 0,
            "label": "Neteja",
            "keywords": ["clean", "towels"],
            "review_count": 3,
        },
        {
            "topic_id": 1,
            "label": "Ubicació",
            "keywords": ["metro", "beach"],
            "review_count": 2,
        },
    ]


@pytest.mark.parametrize(
    ("labels", "message"),
    [
        ({0: "Neteja"}, r"without a label: \[1\]"),
        ({0: "Neteja", 1: " "}, r"without a label: \[1\]"),
        ({0: "Neteja", 1: "Ubicació", 7: "Soroll"}, "do not exist"),
        ({0: "Neteja", 1: "neteja"}, "share the label"),
        ({0: "Neteja", 1: "x" * 41}, "longer than"),
    ],
)
def test_incomplete_or_ambiguous_labels_are_rejected(labels, message):
    with pytest.raises(ValueError, match=message):
        apply_labels(TOPICS, labels)


def test_summary_counts_labelled_topics_against_the_criteria():
    report = summarize_labels(apply_labels(TOPICS, {0: "Neteja", 1: "Ubicació"}))
    assert report["topics"] == 2
    assert report["meets_min_topics"] is False
    assert report["outlier_share"] == round(2 / 7, 4)
    assert report["labels"] == {"-1": OUTLIER_LABEL, "0": "Neteja", "1": "Ubicació"}


def run_cli(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["topic_labels", *map(str, args)])
    topic_labels.main()


def test_cli_writes_sheet_and_labelled_delta_table(tmp_path, monkeypatch, capsys):
    review_topics, reviews, embeddings = inputs()
    paths = {name: tmp_path / name for name in ("topics", "review_topics", "emb")}
    write_deltalake(str(paths["topics"]), TOPICS)
    write_deltalake(str(paths["review_topics"]), review_topics)
    write_deltalake(str(paths["emb"]), embeddings)
    pq.write_table(reviews, tmp_path / "silver.parquet")
    sheet = tmp_path / "local" / "labels.csv"

    run_cli(
        monkeypatch,
        "sheet",
        "--topics",
        paths["topics"],
        "--review-topics",
        paths["review_topics"],
        "--reviews",
        tmp_path / "silver.parquet",
        "--embeddings",
        paths["emb"],
        "--output",
        sheet,
    )
    capsys.readouterr()
    text = sheet.read_text(encoding="utf-8-sig")
    sheet.write_text(
        text.replace('"clean, towels",,', '"clean, towels",Neteja,').replace(
            '"metro, beach",,', '"metro, beach",Ubicació,'
        ),
        encoding="utf-8-sig",
    )

    output = tmp_path / "topic_labels"
    run_cli(
        monkeypatch,
        "apply",
        "--topics",
        paths["topics"],
        "--labels",
        sheet,
        "--output",
        output,
    )
    assert '"topics": 2' in capsys.readouterr().out
    stored = DeltaTable(str(output)).to_pyarrow_table()
    assert stored["label"].to_pylist() == [OUTLIER_LABEL, "Neteja", "Ubicació"]

    with pytest.raises(SystemExit) as exit_info:
        run_cli(
            monkeypatch,
            "apply",
            "--topics",
            paths["topics"],
            "--labels",
            sheet,
            "--output",
            output,
        )
    assert exit_info.value.code == 1
    assert "already exists" in capsys.readouterr().err
