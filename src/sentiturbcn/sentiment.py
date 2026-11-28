"""Review sentiment with the pretrained Cardiff multilingual model."""

import argparse
import json
import math
import tempfile
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from typing import Protocol

import pyarrow as pa
import pyarrow.parquet as pq
from deltalake import DeltaTable, write_deltalake
from deltalake.exceptions import DeltaError

MODEL_NAME = "cardiffnlp/twitter-xlm-roberta-base-sentiment"
LABELS = ("negative", "neutral", "positive")
DEFAULT_BATCH_SIZE = 8
MAX_LENGTH = 512
SENTIMENT_SCHEMA = pa.schema(
    [
        pa.field("review_id", pa.string(), nullable=False),
        pa.field("sentiment", pa.string(), nullable=False),
        pa.field("sentiment_score", pa.float32(), nullable=False),
        *[
            pa.field(f"probability_{label}", pa.float32(), nullable=False)
            for label in LABELS
        ],
        pa.field("sentiment_model", pa.string(), nullable=False),
    ]
)


class Predictor(Protocol):
    def __call__(self, texts: list[str], **kwargs) -> list[list[dict]]: ...


def load_model(*, device: str = "cpu", revision: str = "main") -> Predictor:
    """Load weights locally, downloading them on first use."""
    from transformers import pipeline

    return pipeline(
        "text-classification",
        model=MODEL_NAME,
        tokenizer=MODEL_NAME,
        device=device,
        framework="pt",
        revision=revision,
    )


def _validate_schema(schema: pa.Schema) -> None:
    for name in ("review_id", "text_clean"):
        if schema.names.count(name) != 1:
            raise ValueError(f"The {name} column is required exactly once.")
        kind = schema.field(name).type
        if not (pa.types.is_string(kind) or pa.types.is_large_string(kind)):
            raise ValueError(f"The {name} column must contain strings.")


def _prepare_model_text(text: str) -> str:
    tokens = []
    for token in text.split(" "):
        if token.startswith("@") and len(token) > 1:
            token = "@user"
        elif token.startswith("http"):
            token = "http"
        tokens.append(token)
    return " ".join(tokens)


def predict_reviews(
    table: pa.Table, *, model: Predictor, batch_size: int = DEFAULT_BATCH_SIZE
) -> pa.Table:
    """Return predictions in input order, without copying review texts."""
    if type(batch_size) is not int or batch_size < 1:
        raise ValueError("Batch size must be a positive integer.")
    _validate_schema(table.schema)
    identifiers = table["review_id"].to_pylist()
    texts = table["text_clean"].to_pylist()
    if any(
        not identifier or identifier != identifier.strip() for identifier in identifiers
    ):
        raise ValueError("Review identifiers must be non-empty and trimmed.")
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("Review identifiers are not unique.")
    if any(not text or not text.strip() for text in texts):
        raise ValueError("Review texts must be non-empty.")
    if not texts:
        return pa.Table.from_pylist([], schema=SENTIMENT_SCHEMA)
    # Preprocessing follows the model card's username and URL placeholders.
    texts = [_prepare_model_text(text) for text in texts]
    predictions = model(
        texts,
        batch_size=batch_size,
        top_k=None,
        truncation=True,
        max_length=MAX_LENGTH,
        padding=True,
    )
    if len(predictions) != len(identifiers):
        raise ValueError("The model returned an unexpected number of predictions.")
    rows = []
    for identifier, prediction in zip(identifiers, predictions, strict=True):
        scores = {item["label"].lower(): float(item["score"]) for item in prediction}
        if len(prediction) != 3 or set(scores) != set(LABELS):
            raise ValueError("The model must return negative, neutral and positive.")
        if any(
            not math.isfinite(score) or not 0 <= score <= 1 for score in scores.values()
        ):
            raise ValueError("The model returned invalid probabilities.")
        if not math.isclose(sum(scores.values()), 1, abs_tol=1e-5):
            raise ValueError("Model probabilities must sum to one.")
        label = max(LABELS, key=scores.__getitem__)
        rows.append(
            {
                "review_id": identifier,
                "sentiment": label,
                "sentiment_score": scores[label],
                **{f"probability_{name}": scores[name] for name in LABELS},
                "sentiment_model": MODEL_NAME,
            }
        )
    return pa.Table.from_pylist(rows, schema=SENTIMENT_SCHEMA)


def _source_batches(source: Path, chunk_size: int):
    columns = ["review_id", "text_clean"]
    if (source / "_delta_log").is_dir():
        dataset = DeltaTable(str(source)).to_pyarrow_dataset()
        _validate_schema(dataset.schema)
        yield from dataset.to_batches(columns=columns, batch_size=chunk_size)
        return
    with pq.ParquetFile(source) as reader:
        _validate_schema(reader.schema_arrow)
        yield from reader.iter_batches(columns=columns, batch_size=chunk_size)


def predict_parquet(
    source: Path,
    output: Path,
    *,
    model: Predictor,
    batch_size: int = DEFAULT_BATCH_SIZE,
    chunk_size: int = 1000,
) -> dict:
    """Stage predictions and publish a complete Parquet without overwriting."""
    if type(chunk_size) is not int or chunk_size < 1:
        raise ValueError("Chunk size must be a positive integer.")
    if type(batch_size) is not int or batch_size < 1:
        raise ValueError("Batch size must be a positive integer.")
    if output.exists():
        raise FileExistsError("The output already exists; choose another path.")
    seen: set[str] = set()
    counts = Counter()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=output.parent, suffix=".part", delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
    try:
        with pq.ParquetWriter(
            temporary_path, SENTIMENT_SCHEMA, compression="zstd"
        ) as writer:
            for batch in _source_batches(source, chunk_size):
                table = pa.Table.from_batches([batch])
                identifiers = table["review_id"].to_pylist()
                if seen.intersection(identifiers):
                    raise ValueError("Review identifiers are not unique.")
                predicted = predict_reviews(table, model=model, batch_size=batch_size)
                seen.update(identifiers)
                counts.update(predicted["sentiment"].to_pylist())
                writer.write_table(predicted)
        output.hardlink_to(temporary_path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return {
        "rows": len(seen),
        "counts_by_sentiment": dict(sorted(counts.items())),
        "model": MODEL_NAME,
        "max_length": MAX_LENGTH,
        "output_format": "parquet",
    }


def predict_delta(
    source: Path,
    output: Path,
    *,
    model: Predictor,
    batch_size: int = DEFAULT_BATCH_SIZE,
    chunk_size: int = 1000,
) -> dict:
    """Write all predictions in a single Delta commit after inference succeeds."""
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise FileExistsError("The output already exists; choose another path.")
    with tempfile.TemporaryDirectory() as directory:
        staged = Path(directory) / "sentiment.parquet"
        report = predict_parquet(
            source, staged, model=model, batch_size=batch_size, chunk_size=chunk_size
        )
        with pq.ParquetFile(staged) as reader:
            write_deltalake(
                str(output),
                pa.RecordBatchReader.from_batches(
                    SENTIMENT_SCHEMA, reader.iter_batches(batch_size=chunk_size)
                ),
                mode="error",
            )
    return report | {"output_format": "delta"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--output-format", choices=("delta", "parquet"), default="delta"
    )
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument("--device", default="cpu")
    parser.add_argument(
        "--revision", default="main", help="Model revision or commit hash"
    )
    args = parser.parse_args()
    predict = predict_delta if args.output_format == "delta" else predict_parquet
    try:
        model = load_model(device=args.device, revision=args.revision)
        report = predict(
            args.input,
            args.output,
            model=model,
            batch_size=args.batch_size,
        )
    except (OSError, ValueError, pa.ArrowException, DeltaError):
        parser.exit(
            1, "Error: check model availability, input contract and output path.\n"
        )
    report["transformers_version"] = version("transformers")
    report["torch_version"] = version("torch")
    report["deltalake_version"] = version("deltalake")
    config = getattr(getattr(model, "model", None), "config", None)
    report["model_revision"] = getattr(config, "_commit_hash", args.revision)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
