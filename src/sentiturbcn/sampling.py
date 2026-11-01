"""Mostreig reproduïble de ressenyes prèviament identificades com a anglès."""

import hashlib
import heapq
import json
from collections.abc import Sequence

import pyarrow as pa
import pyarrow.compute as pc

DEFAULT_SAMPLE_SIZE = 1000
DEFAULT_SEED = 42
SAMPLING_ALGORITHM = "sha256-v1"


def _selection_key(identifier: str, seed: int) -> tuple[bytes, str]:
    payload = json.dumps(
        [SAMPLING_ALGORITHM, seed, identifier],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).digest(), identifier


def select_review_ids(
    review_ids: Sequence[str],
    *,
    sample_size: int = DEFAULT_SAMPLE_SIZE,
    seed: int = DEFAULT_SEED,
) -> list[str]:
    """Selecciona identificadors únics sense dependre de l'ordre d'entrada."""
    if type(sample_size) is not int or sample_size < 1:
        raise ValueError("La mida de la mostra ha de ser un enter positiu.")
    if type(seed) is not int:
        raise ValueError("La llavor ha de ser un enter.")
    if isinstance(review_ids, (str, bytes)):
        raise ValueError("Cal una seqüència d'identificadors, no un únic text.")
    identifiers = list(review_ids)
    if any(not isinstance(identifier, str) for identifier in identifiers):
        raise ValueError("Els identificadors han de ser cadenes de text.")
    if any(
        not identifier.strip() or identifier != identifier.strip()
        for identifier in identifiers
    ):
        raise ValueError("Hi ha identificadors buits o amb espais als extrems.")
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("Els identificadors de ressenya no són únics.")
    if len(identifiers) < sample_size:
        raise ValueError("No hi ha prou ressenyes elegibles per a la mostra demanada.")

    selected = heapq.nsmallest(
        sample_size,
        identifiers,
        key=lambda identifier: _selection_key(identifier, seed),
    )
    return sorted(selected)


def select_reviews(
    table: pa.Table,
    *,
    sample_size: int = DEFAULT_SAMPLE_SIZE,
    seed: int = DEFAULT_SEED,
) -> pa.Table:
    """Selecciona ressenyes etiquetades com a anglès i conserva tots els seus camps."""
    if len(table.column_names) != len(set(table.column_names)):
        raise ValueError("Hi ha columnes repetides a les ressenyes elegibles.")
    if not {"review_id", "language"}.issubset(table.column_names):
        raise ValueError("Falten els camps review_id o language.")
    for name in ("review_id", "language"):
        column = table[name]
        if not (
            pa.types.is_string(column.type) or pa.types.is_large_string(column.type)
        ):
            raise ValueError(f"El camp {name} ha de ser text.")
        if column.null_count:
            raise ValueError(f"El camp {name} conté valors nuls.")
    if set(table["language"].to_pylist()) != {"en"}:
        raise ValueError(
            "Les ressenyes elegibles han d'estar etiquetades com a anglès."
        )

    selected = select_review_ids(
        table["review_id"].to_pylist(), sample_size=sample_size, seed=seed
    )
    mask = pc.is_in(
        table["review_id"],
        value_set=pa.array(selected, type=table["review_id"].type),
    )
    return table.filter(mask).sort_by([("review_id", "ascending")])
