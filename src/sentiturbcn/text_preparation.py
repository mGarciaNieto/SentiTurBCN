"""Prepare anonymized silver text for pretrained NLP models."""

import argparse
import html
import json
import re
import unicodedata
from pathlib import Path

import pyarrow as pa

from sentiturbcn.storage import read_sample, validate_silver, write_local_sample

FORMATTING_TAG = re.compile(
    r"</?(?:p|br|div|span|b|strong|i|em|u|ul|ol|li|a)"
    r"(?:\s+[^<>]*?)?\s*/?>",
    re.IGNORECASE,
)


def prepare_text(text: str) -> str:
    """Normalize common formatting while retaining sentiment cues and markers."""
    if not isinstance(text, str):
        raise ValueError("Review text must be a string.")
    text = html.unescape(text)
    text = FORMATTING_TAG.sub(" ", text)
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\u200b", "").replace("\ufeff", "")
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        raise ValueError("Review text is empty after preparation.")
    return text


def prepare_reviews(table: pa.Table) -> pa.Table:
    """Prepare text_clean and preserve the English silver sample contract."""
    table = validate_silver(table)
    texts = [prepare_text(text) for text in table["text_clean"].to_pylist()]
    index = table.schema.get_field_index("text_clean")
    return table.set_column(index, table.schema.field(index), pa.array(texts))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        original = read_sample(args.input)
        prepared = prepare_reviews(original)
        write_local_sample(prepared, args.output)
    except (OSError, ValueError, pa.ArrowException):
        parser.exit(1, "Error: check silver schema, texts and input/output paths.\n")
    print(
        json.dumps(
            {
                "rows": prepared.num_rows,
                "changed_texts": sum(
                    before != after
                    for before, after in zip(
                        original["text_clean"].to_pylist(),
                        prepared["text_clean"].to_pylist(),
                        strict=True,
                    )
                ),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
