"""Sentence embeddings of review texts with a pretrained multilingual model."""

import argparse
import json
import tempfile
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

MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
EMBEDDING_DIMENSION = 384
DEFAULT_TEXT_COLUMN = "text_clean"
DEFAULT_BATCH_SIZE = 64

EMBEDDINGS_SCHEMA = pa.schema(
    [
        pa.field("review_id", pa.string(), nullable=False),
        pa.field(
            "embedding", pa.list_(pa.float32(), EMBEDDING_DIMENSION), nullable=False
        ),
    ]
)


class Encoder(Protocol):
    def encode(self, sentences: list[str], **kwargs) -> np.ndarray: ...


def load_model(name: str = MODEL_NAME, *, device: str | None = None) -> Encoder:
    """Load the pretrained model; it is downloaded on first use."""
    # Imported here so the rest of the package works without the nlp extra.
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(name, device=device)


def embed_texts(
    texts: Sequence[str], *, model: Encoder, batch_size: int = DEFAULT_BATCH_SIZE
) -> np.ndarray:
    """Return one L2-normalized float32 vector per text, in input order."""
    if type(batch_size) is not int or batch_size < 1:
        raise ValueError("Batch size must be a positive integer.")
    texts = list(texts)
    if any(not isinstance(text, str) or not text.strip() for text in texts):
        raise ValueError("Texts must be non-empty strings.")
    if not texts:
        return np.empty((0, EMBEDDING_DIMENSION), dtype=np.float32)
    vectors = np.asarray(
        model.encode(
            texts,
            batch_size=batch_size,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        ),
        dtype=np.float32,
    )
    if vectors.shape != (len(texts), EMBEDDING_DIMENSION):
        raise ValueError("The model returned embeddings with an unexpected shape.")
    if not np.isfinite(vectors).all():
        raise ValueError("The model returned non-finite values.")
    return vectors


def _validate_schema(schema: pa.Schema, text_column: str) -> None:
    for name in ("review_id", text_column):
        if schema.names.count(name) != 1:
            raise ValueError(f"The {name} column is required exactly once.")
        if not (
            pa.types.is_string(schema.field(name).type)
            or pa.types.is_large_string(schema.field(name).type)
        ):
            raise ValueError(f"The {name} column must contain strings.")


def embed_reviews(
    table: pa.Table,
    *,
    model: Encoder,
    text_column: str = DEFAULT_TEXT_COLUMN,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> pa.Table:
    """Return review_id and embedding only, preserving row order."""
    _validate_schema(table.schema, text_column)
    review_ids = table["review_id"].to_pylist()
    if any(not identifier for identifier in review_ids):
        raise ValueError("Review identifiers must not be empty.")
    vectors = embed_texts(
        table[text_column].to_pylist(), model=model, batch_size=batch_size
    )
    embeddings = pa.FixedSizeListArray.from_arrays(
        pa.array(vectors.ravel(), type=pa.float32()), EMBEDDING_DIMENSION
    )
    return pa.Table.from_arrays(
        [pa.array(review_ids, type=pa.string()), embeddings],
        schema=EMBEDDINGS_SCHEMA,
    )


def _source_batches(source: Path, text_column: str, chunk_size: int):
    """Read review_id and text from a Delta table or a Parquet file."""
    columns = ["review_id", text_column]
    if is_delta(source):
        dataset = delta_dataset(source)
        _validate_schema(dataset.schema, text_column)
        yield from dataset.to_batches(columns=columns, batch_size=chunk_size)
        return
    with pq.ParquetFile(source) as reader:
        _validate_schema(reader.schema_arrow, text_column)
        yield from reader.iter_batches(batch_size=chunk_size, columns=columns)


def _embedded_tables(
    source: Path,
    seen: set[str],
    *,
    model: Encoder,
    text_column: str,
    batch_size: int,
    chunk_size: int,
):
    if type(chunk_size) is not int or chunk_size < 1:
        raise ValueError("Chunk size must be a positive integer.")
    for batch in _source_batches(source, text_column, chunk_size):
        embedded = embed_reviews(
            pa.Table.from_batches([batch]),
            model=model,
            text_column=text_column,
            batch_size=batch_size,
        )
        identifiers = embedded["review_id"].to_pylist()
        if len(seen) + len(identifiers) != len(seen.union(identifiers)):
            raise ValueError("Review identifiers are not unique.")
        seen.update(identifiers)
        yield embedded


def _report(rows: int, text_column: str, output_format: str) -> dict:
    return {
        "rows": rows,
        "model": MODEL_NAME,
        "dimension": EMBEDDING_DIMENSION,
        "normalized": True,
        "text_column": text_column,
        "output_format": output_format,
    }


def embed_delta(
    source: Path,
    output: Path,
    *,
    model: Encoder,
    text_column: str = DEFAULT_TEXT_COLUMN,
    batch_size: int = DEFAULT_BATCH_SIZE,
    chunk_size: int = 1000,
) -> dict:
    """Embed a Delta table or Parquet file into a new Delta table, in one commit."""
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise FileExistsError("The output already exists; choose another path.")
    # Embeddings go to a temporary Parquet first, so a failed run writes no table.
    with tempfile.TemporaryDirectory() as directory:
        staged = Path(directory) / "embeddings.parquet"
        report = embed_parquet(
            source,
            staged,
            model=model,
            text_column=text_column,
            batch_size=batch_size,
            chunk_size=chunk_size,
        )
        with pq.ParquetFile(staged) as reader:
            write_deltalake(
                str(output),
                pa.RecordBatchReader.from_batches(
                    EMBEDDINGS_SCHEMA, reader.iter_batches(batch_size=chunk_size)
                ),
                mode="error",
            )
    return report | {"output_format": "delta"}


def embed_parquet(
    source: Path,
    output: Path,
    *,
    model: Encoder,
    text_column: str = DEFAULT_TEXT_COLUMN,
    batch_size: int = DEFAULT_BATCH_SIZE,
    chunk_size: int = 1000,
) -> dict:
    """Embed into a single Parquet file and publish only a complete output."""
    if output.exists():
        raise FileExistsError("The output already exists; choose another path.")
    seen: set[str] = set()
    tables = _embedded_tables(
        source,
        seen,
        model=model,
        text_column=text_column,
        batch_size=batch_size,
        chunk_size=chunk_size,
    )
    first = next(tables, None)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=output.parent, suffix=".part", delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
    try:
        with pq.ParquetWriter(
            temporary_path, EMBEDDINGS_SCHEMA, compression="zstd"
        ) as writer:
            if first is not None:
                writer.write_table(first)
            for table in tables:
                writer.write_table(table)
        output.hardlink_to(temporary_path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return _report(len(seen), text_column, "parquet")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--output-format", choices=("delta", "parquet"), default="delta"
    )
    parser.add_argument("--text-column", default=DEFAULT_TEXT_COLUMN)
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument("--device", default=None, help="cpu, cuda... (default: auto)")
    args = parser.parse_args()
    embed = embed_delta if args.output_format == "delta" else embed_parquet
    try:
        report = embed(
            args.input,
            args.output,
            model=load_model(device=args.device),
            text_column=args.text_column,
            batch_size=args.batch_size,
        )
    except (OSError, ValueError, pa.ArrowException, DeltaError) as error:
        parser.exit(1, f"Error: {error}\n")
    report["sentence_transformers_version"] = version("sentence-transformers")
    report["deltalake_version"] = version("deltalake")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
