"""Local, reproducible language detection without changing review text."""

import argparse
import json
import tempfile
from collections import Counter
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from langdetect import DetectorFactory, LangDetectException
from langdetect.detector_factory import PROFILES_DIRECTORY

DEFAULT_SEED = 42
UNDETECTED = "und"


@lru_cache(maxsize=8)
def _factory(seed: int) -> DetectorFactory:
    factory = DetectorFactory()
    factory.load_profile(PROFILES_DIRECTORY)
    factory.seed = seed
    return factory


def detect_language(text: str | None, *, seed: int = DEFAULT_SEED) -> str:
    """Return a language code, or und when no language can be detected."""
    if type(seed) is not int:
        raise ValueError("The seed must be an integer.")
    if text is not None and not isinstance(text, str):
        raise ValueError("Review text must be a string or None.")
    if text is None or not any(character.isalpha() for character in text):
        return UNDETECTED
    detector = _factory(seed).create()
    detector.append(text)
    try:
        return detector.detect()
    except LangDetectException:
        return UNDETECTED


def _validate_schema(schema: pa.Schema) -> None:
    if len(schema.names) != len(set(schema.names)):
        raise ValueError("Duplicate column names are not supported.")
    if not {"review_id", "text"}.issubset(schema.names):
        raise ValueError("The review_id and text columns are required.")
    if "language" in schema.names:
        raise ValueError("The language column already exists.")
    for name in ("review_id", "text"):
        if not (
            pa.types.is_string(schema.field(name).type)
            or pa.types.is_large_string(schema.field(name).type)
        ):
            raise ValueError(f"The {name} column must contain strings.")


def label_reviews(table: pa.Table, *, seed: int = DEFAULT_SEED) -> pa.Table:
    """Append language labels, preserving all input columns and row order."""
    _validate_schema(table.schema)
    labels = [detect_language(text, seed=seed) for text in table["text"].to_pylist()]
    return table.append_column("language", pa.array(labels, type=pa.string()))


def label_parquet(
    source: Path,
    output: Path,
    *,
    seed: int = DEFAULT_SEED,
    batch_size: int = 1000,
) -> dict:
    """Label a local Parquet in batches and publish only a complete output."""
    if type(seed) is not int or type(batch_size) is not int or batch_size < 1:
        raise ValueError("Seed must be an integer and batch size a positive integer.")
    if output.exists():
        raise FileExistsError("The output already exists; choose another path.")
    counts = Counter()
    with pq.ParquetFile(source) as reader:
        _validate_schema(reader.schema_arrow)
        schema = reader.schema_arrow.append(pa.field("language", pa.string()))
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=output.parent, suffix=".part", delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
        try:
            with pq.ParquetWriter(temporary_path, schema, compression="zstd") as writer:
                for batch in reader.iter_batches(batch_size=batch_size):
                    labelled = label_reviews(pa.Table.from_batches([batch]), seed=seed)
                    counts.update(labelled["language"].to_pylist())
                    writer.write_table(labelled)
            output.hardlink_to(temporary_path)
        finally:
            temporary_path.unlink(missing_ok=True)
    return {
        "rows": sum(counts.values()),
        "counts_by_language": dict(sorted(counts.items())),
        "undetected_rows": counts[UNDETECTED],
        "seed": seed,
        "langdetect_version": version("langdetect"),
        "anonymized": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--batch-size", type=int, default=1000)
    args = parser.parse_args()
    try:
        report = label_parquet(
            args.input, args.output, seed=args.seed, batch_size=args.batch_size
        )
    except (OSError, ValueError, pa.ArrowException):
        parser.exit(1, "Error: check input schema, paths and output permissions.\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
