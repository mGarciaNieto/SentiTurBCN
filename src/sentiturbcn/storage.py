"""Contracte de la mostra silver i lectura i escriptura Parquet."""

import tempfile
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

SILVER_SCHEMA = pa.schema(
    [
        pa.field("review_id", pa.string(), nullable=False),
        pa.field("listing_id", pa.string(), nullable=False),
        pa.field("review_date", pa.date32(), nullable=False),
        pa.field("text_clean", pa.string(), nullable=False),
        pa.field("language", pa.string(), nullable=False),
        pa.field("district", pa.string()),
        pa.field("neighbourhood", pa.string()),
        pa.field("room_type", pa.string()),
    ]
)


def synthetic_sample() -> pa.Table:
    """Tres registres artificials amb el contracte de la primera mostra."""
    return pa.Table.from_pylist(
        [
            {
                "review_id": "synthetic-001",
                "listing_id": "synthetic-listing-001",
                "review_date": date(2020, 1, 1),
                "text_clean": "Synthetic review: the room was comfortable.",
                "language": "en",
                "district": None,
                "neighbourhood": None,
                "room_type": "Private room",
            },
            {
                "review_id": "synthetic-002",
                "listing_id": "synthetic-listing-002",
                "review_date": date(2020, 1, 2),
                "text_clean": "Synthetic review: the apartment was quiet.",
                "language": "en",
                "district": "Synthetic district",
                "neighbourhood": "Synthetic neighbourhood",
                "room_type": "Entire home/apt",
            },
            {
                "review_id": "synthetic-003",
                "listing_id": "synthetic-listing-003",
                "review_date": date(2020, 1, 3),
                "text_clean": "Synthetic review: the shared room was noisy.",
                "language": "en",
                "district": None,
                "neighbourhood": None,
                "room_type": "Shared room",
            },
        ],
        schema=SILVER_SCHEMA,
    )


def validate_silver(table: pa.Table, *, expected_rows: int | None = None) -> pa.Table:
    """Valida l'estructura i els valors; no certifica l'anonimització dels textos."""
    if len(table.column_names) != len(set(table.column_names)) or set(
        table.column_names
    ) != set(SILVER_SCHEMA.names):
        raise ValueError(
            "La mostra ha de contenir exactament les vuit columnes silver."
        )
    if table.num_rows == 0:
        raise ValueError("La mostra és buida.")
    if expected_rows is not None and table.num_rows != expected_rows:
        raise ValueError("El recompte de files no coincideix amb l'esperat.")

    for field in SILVER_SCHEMA:
        column = table[field.name]
        if not field.nullable and column.null_count:
            raise ValueError(f"El camp {field.name} conté valors nuls.")
        allowed = [field.type]
        if pa.types.is_string(field.type):
            allowed.append(pa.large_string())
        if field.nullable:
            allowed.append(pa.null())
        if column.type not in allowed:
            raise ValueError(f"Tipus de dades incorrecte al camp {field.name}.")
        if pa.types.is_string(field.type) and not field.nullable:
            values = column.to_pylist()
            if any(not value.strip() for value in values):
                raise ValueError(f"El camp {field.name} conté textos buits.")
            if field.name in {"review_id", "listing_id"} and any(
                value != value.strip() for value in values
            ):
                raise ValueError(f"El camp {field.name} conté espais als extrems.")
    if len(set(table["review_id"].to_pylist())) != table.num_rows:
        raise ValueError("Els identificadors de ressenya no són únics.")
    if set(table["language"].to_pylist()) != {"en"}:
        raise ValueError("La primera mostra silver ha de contenir només anglès.")
    return table.select(SILVER_SCHEMA.names).cast(SILVER_SCHEMA)


def read_sample(path: Path, *, expected_rows: int | None = None) -> pa.Table:
    return validate_silver(pq.read_table(path), expected_rows=expected_rows)


def write_local_sample(
    table: pa.Table, path: Path, *, expected_rows: int | None = None
) -> None:
    """Desa un Parquet local validat i conserva qualsevol fitxer de destí existent."""
    write_local_parquet(validate_silver(table, expected_rows=expected_rows), path)


def write_local_parquet(table: pa.Table, path: Path) -> None:
    """Publica un Parquet local complet sense substituir el fitxer de destí."""
    if path.exists():
        raise FileExistsError("El fitxer de destí ja existeix.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=f".{path.stem}.", suffix=".part", delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
    try:
        pq.write_table(table, temporary_path, compression="snappy")
        path.hardlink_to(temporary_path)
    finally:
        temporary_path.unlink(missing_ok=True)
