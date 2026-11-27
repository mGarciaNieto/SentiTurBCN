"""Prepara una mostra silver local amb dades personals emmascarades al text."""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

import pyarrow as pa
import pyarrow.parquet as pq

from sentiturbcn.sampling import (
    DEFAULT_SAMPLE_SIZE,
    DEFAULT_SEED,
    SAMPLING_ALGORITHM,
    select_reviews,
)
from sentiturbcn.storage import SILVER_SCHEMA, write_local_sample
from sentiturbcn.text_preparation import prepare_text

if TYPE_CHECKING:
    from spacy.language import Language

PERSON_MODEL = "en_core_web_sm"
EMAIL = re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]+@(?:[\w-]+\.)+[^\W\d_]{2,}\b")
REDACTION_MARKERS = re.compile(r"\[(?:EMAIL|PHONE|PERSON)\]")
INPUT_COLUMNS = [
    "text" if name == "text_clean" else name for name in SILVER_SCHEMA.names
]


def _replace_spans(text: str, spans: Sequence[tuple[int, int]], marker: str) -> str:
    for start, end in reversed(spans):
        text = text[:start] + marker + text[end:]
    return text


def _normalize_text(text: str) -> str:
    # Resol també les entitats HTML escapades en diverses capes abans de T9.
    normalized = prepare_text(text)
    while normalized != text:
        text, normalized = normalized, prepare_text(normalized)
    return normalized


def anonymize_sample(
    source: Path,
    output: Path,
    *,
    nlp: Language,
    sample_size: int = DEFAULT_SAMPLE_SIZE,
    seed: int = DEFAULT_SEED,
) -> dict:
    """Selecciona la mostra anglesa i emmascara el text per a la revisió humana."""
    from phonenumbers import Leniency, PhoneNumberMatcher

    if output.exists():
        raise FileExistsError("El fitxer de destí ja existeix.")
    candidates = pq.read_table(
        source, columns=INPUT_COLUMNS, filters=[("language", "=", "en")]
    )
    sample = select_reviews(candidates, sample_size=sample_size, seed=seed)

    contact_masked = []
    replacements = dict(email=0, phone=0, person=0)
    for raw_text in sample["text"].to_pylist():
        text, email_count = EMAIL.subn("[EMAIL]", _normalize_text(raw_text))
        phones = [
            (match.start, match.end)
            for match in PhoneNumberMatcher(text, "ES", leniency=Leniency.POSSIBLE)
        ]
        contact_masked.append(_replace_spans(text, phones, "[PHONE]"))
        replacements["email"] += email_count
        replacements["phone"] += len(phones)

    # Conserva les posicions dels caràcters sense passar els marcadors al model.
    model_inputs = (
        REDACTION_MARKERS.sub(lambda match: " " * len(match[0]), text)
        for text in contact_masked
    )
    clean_texts = []
    for text, doc in zip(contact_masked, nlp.pipe(model_inputs), strict=True):
        people = [
            (entity.start_char, entity.end_char)
            for entity in doc.ents
            if entity.label_ == "PERSON"
        ]
        clean_texts.append(_replace_spans(text, people, "[PERSON]"))
        replacements["person"] += len(people)

    silver = sample.set_column(
        sample.column_names.index("text"), "text_clean", pa.array(clean_texts)
    )
    write_local_sample(silver, output, expected_rows=sample_size)
    return {
        "rows": silver.num_rows,
        "english_candidates": candidates.num_rows,
        "sample_seed": seed,
        "sampling_algorithm": SAMPLING_ALGORITHM,
        "replacements": replacements,
        "manual_review_required": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sample-size", type=int, default=DEFAULT_SAMPLE_SIZE)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()

    try:
        import spacy

        nlp = spacy.load(
            PERSON_MODEL, exclude=["tagger", "parser", "attribute_ruler", "lemmatizer"]
        )
    except (ImportError, OSError):
        parser.exit(
            1,
            "Error: cal instal·lar les dependències de T6 i el model de spaCy.\n",
        )

    try:
        report = anonymize_sample(
            args.input,
            args.output,
            nlp=nlp,
            sample_size=args.sample_size,
            seed=args.seed,
        )
    except ImportError:
        parser.exit(1, "Error: cal instal·lar les dependències opcionals de T6.\n")
    except FileExistsError:
        parser.exit(1, "Error: tria un fitxer de destí que encara no existeixi.\n")
    except (pa.ArrowException, OSError, ValueError):
        parser.exit(
            1,
            "Error: comprova l'esquema, les rutes i el nombre de candidates.\n",
        )
    report["person_model"] = PERSON_MODEL
    report["person_model_version"] = nlp.meta["version"]
    report["spacy_version"] = version("spacy")
    report["phonenumbers_version"] = version("phonenumbers")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
