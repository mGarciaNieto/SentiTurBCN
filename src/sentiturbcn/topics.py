"""Topic clustering of reviews with BERTopic on precomputed embeddings."""

import argparse
import json
from collections import Counter
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path
from typing import Protocol

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from deltalake import write_deltalake
from deltalake.exceptions import DeltaError

from sentiturbcn.delta_io import delta_dataset, is_delta
from sentiturbcn.embeddings import DEFAULT_TEXT_COLUMN, EMBEDDING_DIMENSION

OUTLIER_TOPIC = -1
DEFAULT_SEED = 42
DEFAULT_MIN_TOPIC_SIZE = 10
# Acceptance criteria of the project.
MIN_TOPICS = 6
MAX_OUTLIER_SHARE = 0.30

REVIEW_TOPICS_SCHEMA = pa.schema(
    [
        pa.field("review_id", pa.string(), nullable=False),
        pa.field("topic_id", pa.int32(), nullable=False),
    ]
)
TOPICS_SCHEMA = pa.schema(
    [
        pa.field("topic_id", pa.int32(), nullable=False),
        pa.field("review_count", pa.int64(), nullable=False),
        pa.field("keywords", pa.list_(pa.string()), nullable=False),
    ]
)


class TopicModel(Protocol):
    def fit(self, texts: list[str], embeddings: np.ndarray) -> Sequence[int]:
        """Return one topic id per text; OUTLIER_TOPIC means no topic."""

    def keywords(self) -> dict[int, list[str]]:
        """Return the most representative terms of each fitted topic."""


class BertopicModel:
    """BERTopic (UMAP + HDBSCAN + c-TF-IDF) with a fixed seed."""

    def __init__(
        self,
        *,
        seed: int = DEFAULT_SEED,
        min_topic_size: int = DEFAULT_MIN_TOPIC_SIZE,
        outlier_threshold: float | None = None,
        max_topics: int | None = None,
        stop_words: str | list[str] | None = "english",
    ):
        if type(min_topic_size) is not int or min_topic_size < 2:
            raise ValueError("Minimum topic size must be an integer of at least 2.")
        if max_topics is not None and (type(max_topics) is not int or max_topics < 2):
            raise ValueError("Maximum topics must be an integer of at least 2.")
        self.seed = seed
        self.min_topic_size = min_topic_size
        self.outlier_threshold = outlier_threshold
        self.max_topics = max_topics
        self.stop_words = stop_words
        self._model = None

    def fit(self, texts: list[str], embeddings: np.ndarray) -> list[int]:
        # Imported here so the rest of the package works without the nlp extra.
        from bertopic import BERTopic
        from hdbscan import HDBSCAN
        from sklearn.feature_extraction.text import CountVectorizer
        from umap import UMAP

        vectorizer = CountVectorizer(stop_words=self.stop_words, ngram_range=(1, 2))
        model = BERTopic(
            # The seed makes UMAP, and therefore the topics, reproducible.
            umap_model=UMAP(
                n_neighbors=15,
                n_components=5,
                min_dist=0.0,
                metric="cosine",
                random_state=self.seed,
            ),
            hdbscan_model=HDBSCAN(
                min_cluster_size=self.min_topic_size,
                metric="euclidean",
                cluster_selection_method="eom",
                prediction_data=True,
            ),
            vectorizer_model=vectorizer,
            # Similar topics are merged until at most this many remain.
            nr_topics=self.max_topics,
        )
        topics, _ = model.fit_transform(texts, embeddings)
        has_topics = any(topic != OUTLIER_TOPIC for topic in topics)
        if self.outlier_threshold is not None and has_topics:
            # Outliers join the closest topic if they are similar enough to it.
            topics = model.reduce_outliers(
                texts,
                topics,
                strategy="embeddings",
                embeddings=embeddings,
                threshold=self.outlier_threshold,
            )
            model.update_topics(texts, topics=topics, vectorizer_model=vectorizer)
        self._model = model
        return [int(topic) for topic in topics]

    def keywords(self) -> dict[int, list[str]]:
        if self._model is None:
            raise ValueError("The topic model has not been fitted.")
        return {
            int(topic): [word for word, _ in words if word]
            for topic, words in self._model.get_topics().items()
            if topic != OUTLIER_TOPIC
        }


def _string_column(table: pa.Table, name: str) -> list:
    if table.schema.names.count(name) != 1:
        raise ValueError(f"The {name} column is required exactly once.")
    kind = table.schema.field(name).type
    if not (pa.types.is_string(kind) or pa.types.is_large_string(kind)):
        raise ValueError(f"The {name} column must contain strings.")
    return table[name].to_pylist()


def _review_ids(table: pa.Table) -> list[str]:
    identifiers = _string_column(table, "review_id")
    if any(not identifier for identifier in identifiers):
        raise ValueError("Review identifiers must not be empty.")
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("Review identifiers are not unique.")
    return identifiers


def embedding_matrix(table: pa.Table) -> np.ndarray:
    if table.schema.names.count("embedding") != 1:
        raise ValueError("The embedding column is required exactly once.")
    column = table["embedding"].combine_chunks()
    if not (
        pa.types.is_list(column.type)
        or pa.types.is_large_list(column.type)
        or pa.types.is_fixed_size_list(column.type)
    ):
        raise ValueError("The embedding column must contain lists of numbers.")
    if column.null_count or column.flatten().null_count:
        raise ValueError("Embeddings must not contain nulls.")
    values = column.flatten().to_numpy(zero_copy_only=False).astype(np.float32)
    if values.size != len(column) * EMBEDDING_DIMENSION:
        raise ValueError("Embeddings have an unexpected dimension.")
    if not np.isfinite(values).all():
        raise ValueError("Embeddings contain non-finite values.")
    return values.reshape(len(column), EMBEDDING_DIMENSION)


def assign_topics(
    reviews: pa.Table,
    embeddings: pa.Table,
    *,
    model: TopicModel,
    text_column: str = DEFAULT_TEXT_COLUMN,
) -> tuple[pa.Table, pa.Table]:
    """Return (review_id, topic_id) and the topic summary, sorted by identifier."""
    review_ids = _review_ids(reviews)
    texts = _string_column(reviews, text_column)
    if any(not text or not text.strip() for text in texts):
        raise ValueError("Texts must be non-empty strings.")
    if not review_ids:
        raise ValueError("There are no reviews to cluster.")
    position = {
        identifier: index for index, identifier in enumerate(_review_ids(embeddings))
    }
    if position.keys() != set(review_ids):
        raise ValueError("Reviews and embeddings must have the same review_id values.")
    vectors = embedding_matrix(embeddings)
    # Sorted input: the result does not depend on the order of the tables.
    order = sorted(range(len(review_ids)), key=review_ids.__getitem__)
    review_ids = [review_ids[index] for index in order]
    assigned = model.fit(
        [texts[index] for index in order],
        vectors[[position[identifier] for identifier in review_ids]],
    )
    assigned = list(assigned)
    if len(assigned) != len(review_ids):
        raise ValueError("The model returned an unexpected number of topics.")
    if any(
        not isinstance(topic, (int, np.integer)) or topic < OUTLIER_TOPIC
        for topic in assigned
    ):
        raise ValueError("The model returned invalid topic identifiers.")
    counts = Counter(int(topic) for topic in assigned)
    keywords = model.keywords()
    missing = [
        topic for topic in counts if topic != OUTLIER_TOPIC and not keywords.get(topic)
    ]
    if missing:
        raise ValueError("The model returned topics without keywords.")
    topic_ids = sorted(counts)
    review_topics = pa.Table.from_arrays(
        [pa.array(review_ids, pa.string()), pa.array(assigned, pa.int32())],
        schema=REVIEW_TOPICS_SCHEMA,
    )
    topics = pa.Table.from_arrays(
        [
            pa.array(topic_ids, pa.int32()),
            pa.array([counts[topic] for topic in topic_ids], pa.int64()),
            pa.array(
                [list(keywords.get(topic, [])) for topic in topic_ids],
                pa.list_(pa.string()),
            ),
        ],
        schema=TOPICS_SCHEMA,
    )
    return review_topics, topics


def summarize(topics: pa.Table) -> dict:
    """Compare the topic summary with the acceptance criteria."""
    counts = dict(
        zip(
            topics["topic_id"].to_pylist(),
            topics["review_count"].to_pylist(),
            strict=True,
        )
    )
    reviews = sum(counts.values())
    outliers = counts.get(OUTLIER_TOPIC, 0)
    topic_count = len(counts) - (OUTLIER_TOPIC in counts)
    share = outliers / reviews if reviews else 0.0
    return {
        "reviews": reviews,
        "topics": topic_count,
        "outlier_reviews": outliers,
        "outlier_share": round(share, 4),
        "meets_min_topics": topic_count >= MIN_TOPICS,
        "meets_max_outlier_share": share < MAX_OUTLIER_SHARE,
    }


def read_columns(source: Path, columns: list[str]) -> pa.Table:
    """Read some columns of a Delta table or a Parquet file."""
    if is_delta(source):
        dataset = delta_dataset(source)
        schema = dataset.schema
    else:
        dataset = pq.ParquetDataset(source)
        schema = dataset.schema
    missing = [name for name in columns if name not in schema.names]
    if missing:
        raise ValueError(f"Missing columns in {source}: {', '.join(missing)}.")
    if isinstance(dataset, pq.ParquetDataset):
        return dataset.read(columns=columns)
    return dataset.to_table(columns=columns)


def assign_topics_delta(
    reviews: Path,
    embeddings: Path,
    review_topics_output: Path,
    topics_output: Path,
    *,
    model: TopicModel,
    text_column: str = DEFAULT_TEXT_COLUMN,
) -> dict:
    """Cluster the reviews and write both results as new Delta tables."""
    if review_topics_output.resolve() == topics_output.resolve():
        raise ValueError("The two outputs must be different paths.")
    for output in (review_topics_output, topics_output):
        if output.exists() and (not output.is_dir() or any(output.iterdir())):
            raise FileExistsError(f"The output {output} already exists.")
    review_topics, topics = assign_topics(
        read_columns(reviews, ["review_id", text_column]),
        read_columns(embeddings, ["review_id", "embedding"]),
        model=model,
        text_column=text_column,
    )
    # Nothing is written until the whole result is known.
    write_deltalake(str(review_topics_output), review_topics, mode="error")
    write_deltalake(str(topics_output), topics, mode="error")
    return summarize(topics)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviews", type=Path, required=True)
    parser.add_argument("--embeddings", type=Path, required=True)
    parser.add_argument("--review-topics-output", type=Path, required=True)
    parser.add_argument("--topics-output", type=Path, required=True)
    parser.add_argument("--text-column", default=DEFAULT_TEXT_COLUMN)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--min-topic-size", type=int, default=DEFAULT_MIN_TOPIC_SIZE)
    parser.add_argument(
        "--outlier-threshold",
        type=float,
        default=None,
        help="minimum similarity to move an outlier to its closest topic",
    )
    parser.add_argument(
        "--max-topics",
        type=int,
        default=None,
        help="merge similar topics until at most this many remain",
    )
    args = parser.parse_args()
    try:
        report = assign_topics_delta(
            args.reviews,
            args.embeddings,
            args.review_topics_output,
            args.topics_output,
            model=BertopicModel(
                seed=args.seed,
                min_topic_size=args.min_topic_size,
                outlier_threshold=args.outlier_threshold,
                max_topics=args.max_topics,
            ),
            text_column=args.text_column,
        )
    except (OSError, ValueError, pa.ArrowException, DeltaError) as error:
        parser.exit(1, f"Error: {error}\n")
    report |= {
        "seed": args.seed,
        "min_topic_size": args.min_topic_size,
        "outlier_threshold": args.outlier_threshold,
        "max_topics": args.max_topics,
        "bertopic_version": version("bertopic"),
        "deltalake_version": version("deltalake"),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
