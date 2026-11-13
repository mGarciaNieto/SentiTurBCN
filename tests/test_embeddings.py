import hashlib

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from deltalake import DeltaTable, write_deltalake

from sentiturbcn.embeddings import (
    EMBEDDING_DIMENSION,
    EMBEDDINGS_SCHEMA,
    embed_delta,
    embed_parquet,
    embed_reviews,
    embed_texts,
)
from sentiturbcn.storage import synthetic_sample


class FakeModel:
    """Deterministic stand-in: no download, one unit vector per distinct text."""

    def __init__(self, dimension=EMBEDDING_DIMENSION):
        self.dimension = dimension
        self.calls = []

    def encode(self, sentences, **kwargs):
        self.calls.append((list(sentences), kwargs))
        vectors = []
        for sentence in sentences:
            seed = int.from_bytes(hashlib.sha256(sentence.encode()).digest()[:8])
            vector = np.random.default_rng(seed).normal(size=self.dimension)
            vectors.append(vector / np.linalg.norm(vector))
        return np.array(vectors, dtype=np.float64)


def reviews(count):
    return pa.table(
        {
            "review_id": [f"synthetic-{index:04d}" for index in range(count)],
            "text_clean": [
                f"Synthetic review number {index}." for index in range(count)
            ],
            "language": ["en"] * count,
        }
    )


def test_embed_texts_returns_normalized_float32_vectors_in_order():
    model = FakeModel()
    vectors = embed_texts(["first text", "second text", "first text"], model=model)
    assert vectors.shape == (3, EMBEDDING_DIMENSION)
    assert vectors.dtype == np.float32
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-5)
    assert np.array_equal(vectors[0], vectors[2])
    assert not np.array_equal(vectors[0], vectors[1])


def test_model_is_asked_for_normalized_numpy_embeddings():
    model = FakeModel()
    embed_texts(["a text"], model=model, batch_size=8)
    sentences, options = model.calls[0]
    assert sentences == ["a text"]
    assert options["batch_size"] == 8
    assert options["normalize_embeddings"] is True
    assert options["convert_to_numpy"] is True


def test_empty_input_does_not_call_the_model():
    model = FakeModel()
    assert embed_texts([], model=model).shape == (0, EMBEDDING_DIMENSION)
    assert model.calls == []


@pytest.mark.parametrize("texts", [[None], [""], ["  \n"], [3], ["ok", None]])
def test_empty_or_non_string_texts_are_rejected(texts):
    with pytest.raises(ValueError, match="non-empty strings"):
        embed_texts(texts, model=FakeModel())


@pytest.mark.parametrize("batch_size", [0, -1, 2.5, None])
def test_invalid_batch_size_is_rejected(batch_size):
    with pytest.raises(ValueError, match="Batch size"):
        embed_texts(["a text"], model=FakeModel(), batch_size=batch_size)


def test_unexpected_dimension_is_rejected():
    with pytest.raises(ValueError, match="unexpected shape"):
        embed_texts(["a text"], model=FakeModel(dimension=10))


def test_non_finite_values_are_rejected():
    class BrokenModel(FakeModel):
        def encode(self, sentences, **kwargs):
            vectors = super().encode(sentences, **kwargs)
            vectors[0, 0] = np.nan
            return vectors

    with pytest.raises(ValueError, match="non-finite"):
        embed_texts(["a text"], model=BrokenModel())


def test_embed_reviews_keeps_ids_and_order_and_drops_text():
    table = embed_reviews(reviews(5), model=FakeModel())
    assert table.schema == EMBEDDINGS_SCHEMA
    assert table.column_names == ["review_id", "embedding"]
    assert table["review_id"].to_pylist() == reviews(5)["review_id"].to_pylist()
    expected = embed_texts(reviews(5)["text_clean"].to_pylist(), model=FakeModel())
    assert np.array_equal(
        np.array(table["embedding"].to_pylist(), np.float32), expected
    )


def test_embed_reviews_accepts_the_silver_contract():
    table = embed_reviews(synthetic_sample(), model=FakeModel())
    assert table.num_rows == 3
    assert table["review_id"].to_pylist() == [
        "synthetic-001",
        "synthetic-002",
        "synthetic-003",
    ]


def test_another_text_column_can_be_selected():
    source = reviews(2).rename_columns(["review_id", "text", "language"])
    assert embed_reviews(source, model=FakeModel(), text_column="text").num_rows == 2
    with pytest.raises(ValueError, match="text_clean column is required"):
        embed_reviews(source, model=FakeModel())


def test_non_string_columns_are_rejected():
    source = pa.table({"review_id": [1, 2], "text_clean": ["a", "b"]})
    with pytest.raises(ValueError, match="review_id column must contain strings"):
        embed_reviews(source, model=FakeModel())


def test_empty_review_ids_are_rejected():
    source = pa.table({"review_id": ["1", None], "text_clean": ["a", "b"]})
    with pytest.raises(ValueError, match="identifiers must not be empty"):
        embed_reviews(source, model=FakeModel())


def test_parquet_is_embedded_in_chunks_with_the_same_result(tmp_path):
    source = tmp_path / "silver.parquet"
    pq.write_table(reviews(25), source)
    report = embed_parquet(
        source, tmp_path / "embeddings.parquet", model=FakeModel(), chunk_size=10
    )
    restored = pq.read_table(tmp_path / "embeddings.parquet")
    assert report == {
        "rows": 25,
        "model": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        "dimension": 384,
        "normalized": True,
        "text_column": "text_clean",
        "output_format": "parquet",
    }
    assert restored.schema.equals(EMBEDDINGS_SCHEMA)
    assert restored.equals(embed_reviews(reviews(25), model=FakeModel()))


def test_existing_output_is_preserved(tmp_path):
    source = tmp_path / "silver.parquet"
    pq.write_table(reviews(3), source)
    output = tmp_path / "embeddings.parquet"
    output.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        embed_parquet(source, output, model=FakeModel())
    assert output.read_bytes() == b"existing"


def test_failed_run_leaves_no_output_or_partial_files(tmp_path):
    source = tmp_path / "silver.parquet"
    table = pa.concat_tables([reviews(4), reviews(4)])
    pq.write_table(table, source)
    with pytest.raises(ValueError, match="not unique"):
        embed_parquet(
            source,
            tmp_path / "out" / "embeddings.parquet",
            model=FakeModel(),
            chunk_size=4,
        )
    assert list((tmp_path / "out").iterdir()) == []


def test_module_imports_without_the_nlp_extra():
    import sys

    assert "sentence_transformers" not in sys.modules


def as_vectors(table):
    return np.array(table.sort_by("review_id")["embedding"].to_pylist(), np.float32)


def test_delta_output_matches_the_in_memory_result(tmp_path):
    source = tmp_path / "silver.parquet"
    pq.write_table(reviews(25), source)
    output = tmp_path / "gold" / "embeddings"
    report = embed_delta(source, output, model=FakeModel(), chunk_size=10)
    table = DeltaTable(str(output))
    restored = table.to_pyarrow_table()
    assert report["rows"] == 25
    assert report["output_format"] == "delta"
    assert table.version() == 0
    assert restored.column_names == ["review_id", "embedding"]
    assert sorted(restored["review_id"].to_pylist()) == sorted(
        reviews(25)["review_id"].to_pylist()
    )
    expected = embed_reviews(reviews(25), model=FakeModel())
    assert np.array_equal(as_vectors(restored), as_vectors(expected))


def test_delta_table_is_accepted_as_input(tmp_path):
    source = tmp_path / "silver"
    write_deltalake(str(source), reviews(12))
    embed_delta(source, tmp_path / "embeddings", model=FakeModel(), chunk_size=5)
    restored = DeltaTable(str(tmp_path / "embeddings")).to_pyarrow_table()
    assert restored.num_rows == 12
    assert set(restored["review_id"].to_pylist()) == set(
        reviews(12)["review_id"].to_pylist()
    )


def test_existing_delta_table_is_preserved(tmp_path):
    source = tmp_path / "silver.parquet"
    pq.write_table(reviews(3), source)
    output = tmp_path / "embeddings"
    embed_delta(source, output, model=FakeModel())
    with pytest.raises(FileExistsError):
        embed_delta(source, output, model=FakeModel())
    table = DeltaTable(str(output))
    assert table.version() == 0
    assert table.to_pyarrow_table().num_rows == 3


def test_failed_delta_run_leaves_no_table(tmp_path):
    source = tmp_path / "silver.parquet"
    pq.write_table(pa.concat_tables([reviews(4), reviews(4)]), source)
    output = tmp_path / "embeddings"
    with pytest.raises(ValueError, match="not unique"):
        embed_delta(source, output, model=FakeModel(), chunk_size=4)
    assert not output.exists()
