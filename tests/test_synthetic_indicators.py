import pyarrow.compute as pc

from sentiturbcn.indicators import OUTLIER_TOPIC, REVIEW_COUNTS_SCHEMA
from sentiturbcn.indicators_db import prepare_run
from sentiturbcn.synthetic_indicators import (
    synthetic_review_counts,
    synthetic_reviews,
    synthetic_topics,
)


def test_same_seed_gives_the_same_counts():
    assert synthetic_review_counts(500, seed=1).equals(
        synthetic_review_counts(500, seed=1)
    )
    assert not synthetic_review_counts(500, seed=1).equals(
        synthetic_review_counts(500, seed=2)
    )


def test_counts_cover_every_review_and_follow_the_schema():
    counts = synthetic_review_counts(800)
    assert counts.schema == REVIEW_COUNTS_SCHEMA
    assert pc.sum(counts["review_count"]).as_py() == 800


def test_requested_languages_are_used():
    silver, _ = synthetic_reviews(300, languages=("en", "es"))
    assert set(silver["language"].to_pylist()) == {"en", "es"}


def test_topics_are_labelled_and_include_the_outlier_group():
    topics = synthetic_topics()
    assert OUTLIER_TOPIC in topics["topic_id"].to_pylist()
    assert len(topics) - 1 >= 6
    assert all(label.strip() for label in topics["label"].to_pylist())


def test_synthetic_run_is_valid_for_loading():
    run = prepare_run(synthetic_review_counts(1000), synthetic_topics())
    assert run["review_count"] == 1000
