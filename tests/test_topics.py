import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from deltalake import DeltaTable, write_deltalake

from sentiturbcn.embeddings import EMBEDDING_DIMENSION, EMBEDDINGS_SCHEMA
from sentiturbcn.topics import (
    REVIEW_TOPICS_SCHEMA,
    TOPICS_SCHEMA,
    BertopicModel,
    assign_topics,
    assign_topics_delta,
    summarize,
)

THEMES = ["clean", "location", "host"]


class FakeTopicModel:
    """Deterministic stand-in: the topic is the theme named in the text."""

    def __init__(self):
        self.calls = []

    def fit(self, texts, embeddings):
        self.calls.append((list(texts), np.array(embeddings)))
        return [
            next((THEMES.index(theme) for theme in THEMES if theme in text), -1)
            for text in texts
        ]

    def keywords(self):
        return {index: [theme, "stay"] for index, theme in enumerate(THEMES)}


def text_of(index):
    theme = (THEMES + ["other"])[index % 4]
    return f"Synthetic review {index} about {theme}."


def reviews(count):
    return pa.table(
        {
            "review_id": [f"synthetic-{index:04d}" for index in range(count)],
            "text_clean": [text_of(index) for index in range(count)],
            "language": ["en"] * count,
        }
    )


def embeddings(count):
    vectors = np.zeros((count, EMBEDDING_DIMENSION), dtype=np.float32)
    vectors[:, 0] = np.arange(count)
    return pa.Table.from_arrays(
        [
            pa.array([f"synthetic-{index:04d}" for index in range(count)]),
            pa.FixedSizeListArray.from_arrays(
                pa.array(vectors.ravel(), pa.float32()), EMBEDDING_DIMENSION
            ),
        ],
        schema=EMBEDDINGS_SCHEMA,
    )


def test_each_review_gets_one_topic_and_topics_are_summarized():
    review_topics, topics = assign_topics(
        reviews(8), embeddings(8), model=FakeTopicModel()
    )
    assert review_topics.schema == REVIEW_TOPICS_SCHEMA
    assert topics.schema == TOPICS_SCHEMA
    assert review_topics["review_id"].to_pylist() == reviews(8)["review_id"].to_pylist()
    assert review_topics["topic_id"].to_pylist() == [0, 1, 2, -1, 0, 1, 2, -1]
    assert topics.to_pylist() == [
        {"topic_id": -1, "review_count": 2, "keywords": []},
        {"topic_id": 0, "review_count": 2, "keywords": ["clean", "stay"]},
        {"topic_id": 1, "review_count": 2, "keywords": ["location", "stay"]},
        {"topic_id": 2, "review_count": 2, "keywords": ["host", "stay"]},
    ]


def test_embeddings_are_matched_by_review_id_not_by_position():
    model = FakeTopicModel()
    shuffled = embeddings(8).take([5, 2, 7, 0, 3, 6, 1, 4])
    assign_topics(reviews(8), shuffled, model=model)
    texts, vectors = model.calls[0]
    assert texts == [text_of(index) for index in range(8)]
    assert vectors[:, 0].tolist() == list(range(8))


def test_result_does_not_depend_on_the_order_of_the_reviews():
    expected = assign_topics(reviews(8), embeddings(8), model=FakeTopicModel())
    shuffled = reviews(8).take([3, 1, 7, 5, 0, 2, 6, 4])
    result = assign_topics(shuffled, embeddings(8), model=FakeTopicModel())
    assert result[0].equals(expected[0])
    assert result[1].equals(expected[1])


def test_embeddings_read_back_from_delta_are_accepted(tmp_path):
    write_deltalake(str(tmp_path / "embeddings"), embeddings(8))
    stored = DeltaTable(str(tmp_path / "embeddings")).to_pyarrow_table()
    review_topics, _ = assign_topics(reviews(8), stored, model=FakeTopicModel())
    assert review_topics.num_rows == 8


@pytest.mark.parametrize("kept", [range(7), range(1, 8)])
def test_reviews_and_embeddings_must_match(kept):
    with pytest.raises(ValueError, match="same review_id values"):
        assign_topics(
            reviews(8), embeddings(8).take(list(kept)), model=FakeTopicModel()
        )
    with pytest.raises(ValueError, match="same review_id values"):
        assign_topics(
            reviews(8).take(list(kept)), embeddings(8), model=FakeTopicModel()
        )


def test_duplicated_review_ids_are_rejected():
    duplicated = pa.concat_tables([reviews(2), reviews(2)])
    with pytest.raises(ValueError, match="not unique"):
        assign_topics(duplicated, embeddings(2), model=FakeTopicModel())


def test_empty_inputs_are_rejected():
    with pytest.raises(ValueError, match="no reviews"):
        assign_topics(
            reviews(2).slice(0, 0), embeddings(2).slice(0, 0), model=FakeTopicModel()
        )


@pytest.mark.parametrize("text", [None, "", "  \n"])
def test_empty_texts_are_rejected(text):
    source = reviews(2).set_column(1, "text_clean", pa.array(["ok", text], pa.string()))
    with pytest.raises(ValueError, match="non-empty strings"):
        assign_topics(source, embeddings(2), model=FakeTopicModel())


def test_missing_columns_are_rejected():
    with pytest.raises(ValueError, match="text_clean column is required"):
        assign_topics(
            reviews(2).drop_columns("text_clean"), embeddings(2), model=FakeTopicModel()
        )
    with pytest.raises(ValueError, match="embedding column is required"):
        assign_topics(
            reviews(2), embeddings(2).drop_columns("embedding"), model=FakeTopicModel()
        )


def test_embeddings_with_another_dimension_are_rejected():
    wrong = pa.table(
        {
            "review_id": ["synthetic-0000", "synthetic-0001"],
            "embedding": pa.array([[0.1, 0.2], [0.3, 0.4]], pa.list_(pa.float32())),
        }
    )
    with pytest.raises(ValueError, match="unexpected dimension"):
        assign_topics(reviews(2), wrong, model=FakeTopicModel())


def test_non_finite_embeddings_are_rejected():
    vectors = np.zeros((2, EMBEDDING_DIMENSION), dtype=np.float32)
    vectors[1, 3] = np.nan
    broken = embeddings(2).set_column(
        1,
        EMBEDDINGS_SCHEMA.field("embedding"),
        pa.FixedSizeListArray.from_arrays(
            pa.array(vectors.ravel(), pa.float32()), EMBEDDING_DIMENSION
        ),
    )
    with pytest.raises(ValueError, match="non-finite"):
        assign_topics(reviews(2), broken, model=FakeTopicModel())


@pytest.mark.parametrize(
    ("assigned", "message"),
    [
        ([0], "unexpected number"),
        ([0, -2], "invalid topic identifiers"),
        ([0, 1.5], "invalid topic identifiers"),
        ([0, 9], "without keywords"),
    ],
)
def test_invalid_model_output_is_rejected(assigned, message):
    class BrokenModel(FakeTopicModel):
        def fit(self, texts, embeddings):
            return assigned

    with pytest.raises(ValueError, match=message):
        assign_topics(reviews(2), embeddings(2), model=BrokenModel())


def topics_table(counts):
    return pa.Table.from_arrays(
        [
            pa.array(list(counts), pa.int32()),
            pa.array(list(counts.values()), pa.int64()),
            pa.array([["term"]] * len(counts), pa.list_(pa.string())),
        ],
        schema=TOPICS_SCHEMA,
    )


def test_summary_checks_the_acceptance_criteria():
    counts = {-1: 20, 0: 30, 1: 10, 2: 10, 3: 10, 4: 10, 5: 10}
    assert summarize(topics_table(counts)) == {
        "reviews": 100,
        "topics": 6,
        "outlier_reviews": 20,
        "outlier_share": 0.2,
        "meets_min_topics": True,
        "meets_max_outlier_share": True,
    }


def test_summary_fails_with_few_topics_or_many_outliers():
    report = summarize(topics_table({-1: 30, 0: 40, 1: 30}))
    assert report["topics"] == 2
    assert report["meets_min_topics"] is False
    assert report["meets_max_outlier_share"] is False
    assert summarize(topics_table({0: 5}))["outlier_share"] == 0


def write_inputs(tmp_path, count=8):
    pq.write_table(reviews(count), tmp_path / "silver.parquet")
    write_deltalake(str(tmp_path / "embeddings"), embeddings(count))
    return tmp_path / "silver.parquet", tmp_path / "embeddings"


def test_results_are_written_as_two_delta_tables(tmp_path):
    silver, vectors = write_inputs(tmp_path)
    report = assign_topics_delta(
        silver,
        vectors,
        tmp_path / "gold" / "review_topics",
        tmp_path / "gold" / "topics",
        model=FakeTopicModel(),
    )
    expected = assign_topics(reviews(8), embeddings(8), model=FakeTopicModel())
    review_topics = DeltaTable(str(tmp_path / "gold" / "review_topics"))
    topics = DeltaTable(str(tmp_path / "gold" / "topics"))
    assert report["reviews"] == 8
    assert report["topics"] == 3
    assert report["outlier_share"] == 0.25
    assert review_topics.version() == 0
    assert review_topics.to_pyarrow_table().sort_by("review_id").equals(expected[0])
    assert topics.to_pyarrow_table().sort_by("topic_id").to_pylist() == (
        expected[1].to_pylist()
    )


def test_delta_reviews_are_accepted_as_input(tmp_path):
    _, vectors = write_inputs(tmp_path)
    write_deltalake(str(tmp_path / "silver"), reviews(8))
    report = assign_topics_delta(
        tmp_path / "silver",
        vectors,
        tmp_path / "review_topics",
        tmp_path / "topics",
        model=FakeTopicModel(),
    )
    assert report["reviews"] == 8


def test_existing_outputs_are_preserved(tmp_path):
    silver, vectors = write_inputs(tmp_path)
    outputs = (tmp_path / "review_topics", tmp_path / "topics")
    assign_topics_delta(silver, vectors, *outputs, model=FakeTopicModel())
    model = FakeTopicModel()
    with pytest.raises(FileExistsError):
        assign_topics_delta(silver, vectors, *outputs, model=model)
    with pytest.raises(FileExistsError):
        assign_topics_delta(
            silver, vectors, tmp_path / "other", outputs[1], model=model
        )
    assert model.calls == []
    assert not (tmp_path / "other").exists()
    assert DeltaTable(str(outputs[0])).version() == 0


def test_outputs_must_be_different(tmp_path):
    silver, vectors = write_inputs(tmp_path)
    with pytest.raises(ValueError, match="different paths"):
        assign_topics_delta(
            silver,
            vectors,
            tmp_path / "topics",
            tmp_path / "topics",
            model=FakeTopicModel(),
        )


def test_failed_run_writes_no_table(tmp_path):
    silver, vectors = write_inputs(tmp_path)
    pq.write_table(reviews(6), silver)
    with pytest.raises(ValueError, match="same review_id values"):
        assign_topics_delta(
            silver,
            vectors,
            tmp_path / "review_topics",
            tmp_path / "topics",
            model=FakeTopicModel(),
        )
    assert not (tmp_path / "review_topics").exists()
    assert not (tmp_path / "topics").exists()


def test_missing_input_columns_are_reported(tmp_path):
    silver, vectors = write_inputs(tmp_path)
    with pytest.raises(ValueError, match="Missing columns.*text"):
        assign_topics_delta(
            silver,
            vectors,
            tmp_path / "review_topics",
            tmp_path / "topics",
            model=FakeTopicModel(),
            text_column="text",
        )


@pytest.mark.parametrize("size", [1, 0, 2.5, None])
def test_invalid_minimum_topic_size_is_rejected(size):
    with pytest.raises(ValueError, match="Minimum topic size"):
        BertopicModel(min_topic_size=size)


@pytest.mark.parametrize("count", [1, 0, 2.5])
def test_invalid_maximum_of_topics_is_rejected(count):
    with pytest.raises(ValueError, match="Maximum topics"):
        BertopicModel(max_topics=count)


def test_unfitted_model_has_no_keywords():
    with pytest.raises(ValueError, match="not been fitted"):
        BertopicModel().keywords()


def test_module_imports_without_the_nlp_extra():
    import sys

    assert "bertopic" not in sys.modules
