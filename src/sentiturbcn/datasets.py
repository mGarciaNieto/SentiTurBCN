"""Descàrrega i auditoria local dels originals d'Inside Airbnb Barcelona."""

import argparse
import csv
import gzip
import hashlib
import json
import re
import shutil
import tempfile
import urllib.request
from collections import Counter
from datetime import date
from pathlib import Path

SOURCE_BASE = "https://data.insideairbnb.com/spain/catalonia/barcelona/2026-09-17/data/"
SOURCE_URLS = {
    "reviews": f"{SOURCE_BASE}reviews.csv.gz",
    "listings": f"{SOURCE_BASE}listings.csv.gz",
}
REQUIRED_COLUMNS = {
    "reviews": {"id", "listing_id", "date", "comments"},
    "listings": {"id"},
}
METADATA_COLUMNS = (
    "neighbourhood_group_cleansed",
    "neighbourhood_cleansed",
    "room_type",
)
VALID_ID = re.compile(r"[1-9][0-9]*\Z")


def _verify_gzip(path: Path) -> None:
    with gzip.open(path, "rb") as stream:
        while stream.read(1024 * 1024):
            pass


def download_sources(directory: Path) -> dict:
    """Conserva els originals existents i publica només descàrregues completes."""
    directory.mkdir(parents=True, exist_ok=True)
    downloaded = {}
    for name, url in SOURCE_URLS.items():
        destination = directory / f"{name}.csv.gz"
        if destination.exists():
            _verify_gzip(destination)
            downloaded[name] = {"file": destination.name, "status": "existing"}
            continue

        with tempfile.NamedTemporaryFile(
            dir=directory, prefix=f".{name}.", suffix=".part", delete=False
        ) as partial:
            partial_path = Path(partial.name)
            try:
                with urllib.request.urlopen(url, timeout=60) as response:
                    expected_size = response.headers.get("Content-Length")
                    shutil.copyfileobj(response, partial)
                partial.flush()
                if expected_size and partial_path.stat().st_size != int(expected_size):
                    raise ValueError(f"Descàrrega incompleta: {destination.name}")
                _verify_gzip(partial_path)
                # L'enllaç falla si un altre procés ja ha creat el destí.
                destination.hardlink_to(partial_path)
            finally:
                partial.close()
                partial_path.unlink(missing_ok=True)
        downloaded[name] = {"file": destination.name, "status": "downloaded"}
    return downloaded


def _valid_review_date(value: str) -> bool:
    try:
        return len(value) == 10 and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _audit_file(path: Path, kind: str) -> tuple[dict, Counter, Counter]:
    csv.field_size_limit(16 * 1024 * 1024)
    identifiers = Counter()
    review_listings = Counter()
    first_listing = {}
    conflicting_ids = set()
    signatures = set()
    rows = 0
    invalid_ids = 0
    invalid_listing_ids = 0
    invalid_dates = 0
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        columns = next(reader, [])
        if len(columns) != len(set(columns)):
            raise ValueError(f"Columnes repetides a {path.name}")
        missing_columns = REQUIRED_COLUMNS[kind] - set(columns)
        if missing_columns:
            raise ValueError(
                f"Falten columnes a {path.name}: {', '.join(sorted(missing_columns))}"
            )
        positions = {column: index for index, column in enumerate(columns)}
        missing = Counter(dict.fromkeys(columns, 0))
        metadata_values = {
            column: set()
            for column in METADATA_COLUMNS
            if kind == "listings" and column in positions
        }
        for row in reader:
            rows += 1
            if len(row) != len(columns):
                raise ValueError(
                    f"Nombre de camps incorrecte a {path.name}, fila {rows}"
                )
            for column, value in zip(columns, row, strict=True):
                missing[column] += not value.strip()
            for column, values in metadata_values.items():
                value = row[positions[column]]
                if value.strip():
                    values.add(value)
            # La signatura inclou tots els camps, també els que no es conservaran.
            signature = hashlib.sha256(
                json.dumps(row, ensure_ascii=False).encode("utf-8")
            ).digest()
            signatures.add(signature)
            identifier = row[positions["id"]]
            invalid_ids += VALID_ID.fullmatch(identifier) is None
            if identifier:
                identifiers[identifier] += 1
            if kind == "reviews":
                listing_id = row[positions["listing_id"]]
                review_listings[listing_id] += 1
                invalid_listing_ids += VALID_ID.fullmatch(listing_id) is None
                value = row[positions["date"]]
                invalid_dates += bool(value.strip()) and not _valid_review_date(value)
                if identifier and listing_id:
                    previous = first_listing.setdefault(identifier, listing_id)
                    if previous != listing_id:
                        conflicting_ids.add(identifier)

    with path.open("rb") as stream:
        fingerprint = hashlib.file_digest(stream, "sha256").hexdigest()
    summary = {
        "file": path.name,
        "bytes": path.stat().st_size,
        "sha256": fingerprint,
        "columns": columns,
        "rows": rows,
        "unique_ids": len(identifiers),
        "repeated_ids": sum(count > 1 for count in identifiers.values()),
        "extra_rows_with_repeated_ids": sum(
            count - 1 for count in identifiers.values()
        ),
        "duplicate_row_signatures": rows - len(signatures),
        "invalid_id_rows": invalid_ids,
        "missing_values": dict(missing),
    }
    if kind == "reviews":
        summary.update(
            invalid_listing_id_rows=invalid_listing_ids,
            invalid_review_date_rows=invalid_dates,
            ids_with_multiple_listings=len(conflicting_ids),
            rows_with_conflicting_ids=sum(
                identifiers[identifier] for identifier in conflicting_ids
            ),
        )
    else:
        summary["metadata_unique_values"] = {
            column: len(values) for column, values in metadata_values.items()
        }
    return summary, identifiers, review_listings


def audit_sources(directory: Path) -> dict:
    """Retorna únicament metadades i recomptes; manté intactes els originals."""
    listings, listing_ids, _ = _audit_file(directory / "listings.csv.gz", "listings")
    reviews, _, review_listings = _audit_file(directory / "reviews.csv.gz", "reviews")
    missing_listing_ids = set(review_listings) - set(listing_ids)
    relationship = {
        "reviews_without_listing": sum(
            review_listings[identifier] for identifier in missing_listing_ids
        ),
        "unknown_listing_ids": len(missing_listing_ids - {""}),
        "listings_without_reviews": len(set(listing_ids) - set(review_listings)),
    }
    checks = {
        "files_nonempty": listings["rows"] > 0 and reviews["rows"] > 0,
        "listing_ids_valid": listings["invalid_id_rows"] == 0,
        "listing_ids_unique": listings["repeated_ids"] == 0,
        "review_ids_valid": reviews["invalid_id_rows"] == 0,
        "review_listing_ids_valid": reviews["invalid_listing_id_rows"] == 0,
        "review_dates_complete": reviews["missing_values"]["date"] == 0,
        "review_dates_valid": reviews["invalid_review_date_rows"] == 0,
        "review_texts_nonempty": reviews["missing_values"]["comments"] == 0,
        "review_ids_unique": reviews["repeated_ids"] == 0,
        "all_reviews_have_listing": relationship["reviews_without_listing"] == 0,
    }
    return {
        "sources": SOURCE_URLS,
        "listings": listings,
        "reviews": reviews,
        "relationship": relationship,
        "missing_metadata_columns": [
            column for column in METADATA_COLUMNS if column not in listings["columns"]
        ],
        "checks": checks,
        "status": "validated" if all(checks.values()) else "requires_review",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("download", "audit"))
    parser.add_argument("--directory", type=Path, default=Path("data/raw"))
    args = parser.parse_args()
    try:
        operation = download_sources if args.action == "download" else audit_sources
        result = operation(args.directory)
    except UnicodeError:
        parser.exit(1, "Error: un fitxer no conté text UTF-8 vàlid.\n")
    except csv.Error:
        parser.exit(1, "Error: estructura CSV no vàlida.\n")
    except (OSError, EOFError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
