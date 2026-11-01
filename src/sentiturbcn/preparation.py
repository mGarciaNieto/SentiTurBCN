"""Preparació de la base local de ressenyes, encara sense anonimitzar."""

import argparse
import hashlib
import json
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

REVIEW_COLUMNS = ["id", "listing_id", "date", "comments"]
METADATA_MAPPING = {
    "neighbourhood_group_cleansed": "district",
    "neighbourhood_cleansed": "neighbourhood",
    "room_type": "room_type",
}
BASE_SCHEMA = pa.schema(
    [
        pa.field("review_id", pa.string(), nullable=False),
        pa.field("listing_id", pa.string(), nullable=False),
        pa.field("review_date", pa.date32(), nullable=False),
        pa.field("text", pa.large_string(), nullable=False),
        pa.field("district", pa.string()),
        pa.field("neighbourhood", pa.string()),
        pa.field("room_type", pa.string()),
    ]
)
EXCLUSION_REASONS = (
    "invalid_review_id",
    "invalid_listing_id",
    "conflicting_review_id",
    "unknown_listing",
    "invalid_review_date",
    "empty_text",
    "duplicate_review",
)


def _load_listings(path: Path) -> pd.DataFrame:
    listings = pd.read_csv(
        path,
        usecols=lambda column: column == "id" or column in METADATA_MAPPING,
        dtype="string",
        keep_default_na=False,
    )
    if "id" not in listings:
        raise ValueError("Falta la columna id dels allotjaments.")
    if not listings["id"].str.fullmatch(r"[1-9][0-9]*", na=False).all():
        raise ValueError("Hi ha identificadors d'allotjament buits o invàlids.")
    if listings["id"].duplicated().any():
        raise ValueError("Els identificadors dels allotjaments no són únics.")
    for column in METADATA_MAPPING:
        if column not in listings:
            listings[column] = pd.NA
        else:
            listings[column] = listings[column].mask(
                listings[column].str.strip().eq("")
            )
    return listings.rename(columns={"id": "listing_id", **METADATA_MAPPING})


def _conflicting_ids(path: Path, chunk_size: int) -> set[str]:
    with pd.read_csv(
        path,
        usecols=["id", "listing_id"],
        dtype="string",
        keep_default_na=False,
        chunksize=chunk_size,
    ) as chunks:
        keys = pd.concat(chunks, ignore_index=True)
    associations = keys.groupby("id")["listing_id"].nunique()
    return set(associations[associations.gt(1)].index)


def _exclude(
    frame: pd.DataFrame, mask: pd.Series, reason: str, counts: Counter
) -> pd.DataFrame:
    counts[reason] += int(mask.sum())
    return frame.loc[~mask].copy()


def _parse_review_date(value: str) -> date | None:
    try:
        parsed = date.fromisoformat(value)
        return parsed if parsed.isoformat() == value else None
    except ValueError:
        return None


def _remove_duplicates(frame: pd.DataFrame, seen: dict[str, bytes]) -> pd.DataFrame:
    keep = []
    for row in frame[["review_id", "listing_id", "review_date", "text"]].itertuples(
        index=False, name=None
    ):
        identifier, listing_id, review_date, text = row
        signature = hashlib.sha256(
            json.dumps(
                [listing_id, review_date.isoformat(), text], ensure_ascii=False
            ).encode("utf-8")
        ).digest()
        previous = seen.get(identifier)
        if previous is not None and previous != signature:
            raise ValueError(
                "Un identificador de ressenya té continguts diferents en el mateix "
                "allotjament; cal revisar-lo abans de publicar la base."
            )
        keep.append(previous is None)
        seen[identifier] = signature
    return frame.loc[keep].copy()


def prepare_base(
    source_directory: Path,
    output: Path,
    *,
    chunk_size: int = 100_000,
) -> dict:
    """Exclou conflictes i relaciona les ressenyes amb els seus allotjaments."""
    if chunk_size < 1:
        raise ValueError("La mida dels blocs ha de ser positiva.")
    if output.exists():
        raise FileExistsError("El fitxer de destí ja existeix; cal triar un altre nom.")
    listings = _load_listings(source_directory / "listings.csv.gz")
    reviews_path = source_directory / "reviews.csv.gz"
    conflicts = _conflicting_ids(reviews_path, chunk_size)
    excluded = Counter(dict.fromkeys(EXCLUSION_REASONS, 0))
    missing_metadata = Counter(dict.fromkeys(METADATA_MAPPING.values(), 0))
    seen = {}
    input_rows = 0
    output_rows = 0
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=output.parent, prefix=f".{output.stem}.", suffix=".part", delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
    try:
        with (
            pq.ParquetWriter(temporary_path, BASE_SCHEMA, compression="zstd") as writer,
            pd.read_csv(
                reviews_path,
                usecols=REVIEW_COLUMNS,
                dtype="string",
                keep_default_na=False,
                chunksize=chunk_size,
            ) as chunks,
        ):
            for frame in chunks:
                input_rows += len(frame)
                frame = _exclude(
                    frame,
                    ~frame["id"].str.fullmatch(r"[1-9][0-9]*", na=False),
                    "invalid_review_id",
                    excluded,
                )
                frame = _exclude(
                    frame,
                    ~frame["listing_id"].str.fullmatch(r"[1-9][0-9]*", na=False),
                    "invalid_listing_id",
                    excluded,
                )
                frame = _exclude(
                    frame,
                    frame["id"].isin(conflicts),
                    "conflicting_review_id",
                    excluded,
                )
                frame = frame.merge(
                    listings,
                    on="listing_id",
                    how="left",
                    validate="many_to_one",
                    indicator=True,
                    sort=False,
                )
                frame = _exclude(
                    frame, frame["_merge"].eq("left_only"), "unknown_listing", excluded
                )
                frame = frame.rename(
                    columns={
                        "id": "review_id",
                        "date": "review_date",
                        "comments": "text",
                    }
                )
                frame["review_date"] = frame["review_date"].map(_parse_review_date)
                frame = _exclude(
                    frame, frame["review_date"].isna(), "invalid_review_date", excluded
                )
                frame = _exclude(
                    frame, frame["text"].str.strip().eq(""), "empty_text", excluded
                )
                rows_before_duplicates = len(frame)
                frame = _remove_duplicates(frame, seen)
                excluded["duplicate_review"] += rows_before_duplicates - len(frame)
                frame = frame.loc[:, BASE_SCHEMA.names]
                missing_metadata.update(
                    frame[list(METADATA_MAPPING.values())].isna().sum().to_dict()
                )
                writer.write_table(
                    pa.Table.from_pandas(
                        frame, schema=BASE_SCHEMA, preserve_index=False
                    )
                )
                output_rows += len(frame)
        if (
            input_rows != output_rows + sum(excluded.values())
            or len(seen) != output_rows
        ):
            raise ValueError("Els recomptes de la preparació no quadren.")
        output.hardlink_to(temporary_path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return {
        "file": output.name,
        "input_rows": input_rows,
        "conflicting_review_ids": len(conflicts),
        "excluded_rows": sum(excluded.values()),
        "excluded_by_reason": dict(excluded),
        "output_rows": output_rows,
        "columns": BASE_SCHEMA.names,
        "missing_metadata": dict(missing_metadata),
        "checks": {"counts_reconcile": True, "review_ids_unique": True},
        "anonymized": False,
        "language_detection": "pending",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path("data/raw"))
    parser.add_argument(
        "--output", type=Path, default=Path("data/interim/reviews_base.parquet")
    )
    parser.add_argument("--chunk-size", type=int, default=100_000)
    args = parser.parse_args()
    try:
        report = prepare_base(args.directory, args.output, chunk_size=args.chunk_size)
    except UnicodeError:
        parser.exit(1, "Error: un fitxer no conté text UTF-8 vàlid.\n")
    except (OSError, EOFError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
