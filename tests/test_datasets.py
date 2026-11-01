import csv
import gzip
import json
from io import BytesIO

import pytest

from sentiturbcn.datasets import audit_sources, download_sources


def write_csv(path, columns, rows):
    with gzip.open(path, "wt", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        writer.writerows(rows)


@pytest.fixture
def originals(tmp_path):
    write_csv(
        tmp_path / "listings.csv.gz",
        ["id", "neighbourhood_group_cleansed", "neighbourhood_cleansed", "room_type"],
        [
            ["10", "Districte fictici", "Barri fictici", "Private room"],
            ["20", "", "", "Entire home/apt"],
        ],
    )
    write_csv(
        tmp_path / "reviews.csv.gz",
        ["listing_id", "id", "date", "reviewer_name", "comments"],
        [
            ["10", "9007199254740992", "2020-01-01", "Nom fictici", "Text artificial"],
            ["10", "9007199254740993", "2020-01-02", "Nom fictici", "Línia 1\nLínia 2"],
        ],
    )
    return tmp_path


def test_valid_sources_keep_large_ids_and_do_not_change_originals(originals):
    before = {path.name: path.read_bytes() for path in originals.iterdir()}
    report = audit_sources(originals)
    assert report["status"] == "validated"
    assert report["reviews"]["rows"] == 2
    assert report["reviews"]["unique_ids"] == 2
    assert report["listings"]["missing_values"]["neighbourhood_cleansed"] == 1
    assert report["listings"]["metadata_unique_values"]["neighbourhood_cleansed"] == 1
    assert report["missing_metadata_columns"] == []
    assert {path.name: path.read_bytes() for path in originals.iterdir()} == before
    serialized = json.dumps(report, ensure_ascii=False)
    assert "Nom fictici" not in serialized
    assert "Text artificial" not in serialized
    assert "9007199254740992" not in serialized


def test_conflicts_duplicates_empty_texts_and_unknown_listings(originals):
    first = ["10", "1", "2020-01-01", "Text artificial"]
    write_csv(
        originals / "reviews.csv.gz",
        ["listing_id", "id", "date", "comments"],
        [
            first,
            ["20", "2", "2020-01-02", ""],
            ["20", "1", "2020-01-03", "Un altre text"],
            first,
            ["30", "3", "data incorrecta", "Text artificial"],
        ],
    )
    report = audit_sources(originals)
    reviews = report["reviews"]
    assert report["status"] == "requires_review"
    assert reviews["rows"] == 5
    assert reviews["unique_ids"] == 3
    assert reviews["repeated_ids"] == 1
    assert reviews["extra_rows_with_repeated_ids"] == 2
    assert reviews["duplicate_row_signatures"] == 1
    assert reviews["ids_with_multiple_listings"] == 1
    assert reviews["rows_with_conflicting_ids"] == 3
    assert reviews["missing_values"]["comments"] == 1
    assert reviews["invalid_review_date_rows"] == 1
    assert report["relationship"]["reviews_without_listing"] == 1


def test_missing_required_columns_are_rejected(originals):
    write_csv(originals / "reviews.csv.gz", ["id", "listing_id"], [["1", "10"]])
    with pytest.raises(ValueError, match="Falten columnes"):
        audit_sources(originals)


def test_rows_with_extra_fields_are_rejected(originals):
    write_csv(
        originals / "reviews.csv.gz",
        ["id", "listing_id", "date", "comments"],
        [["1", "10", "2020-01-01", "Text artificial", "camp sobrant"]],
    )
    with pytest.raises(ValueError, match="Nombre de camps incorrecte"):
        audit_sources(originals)


def test_truncated_gzip_is_rejected(originals):
    path = originals / "reviews.csv.gz"
    path.write_bytes(path.read_bytes()[:-8])
    with pytest.raises(EOFError):
        audit_sources(originals)


def test_existing_originals_are_not_downloaded_again(originals, monkeypatch):
    def reject_network(*args, **kwargs):
        pytest.fail("No s'ha de descarregar un original existent")

    monkeypatch.setattr("urllib.request.urlopen", reject_network)
    before = {path.name: path.read_bytes() for path in originals.iterdir()}
    report = download_sources(originals)
    assert all(source["status"] == "existing" for source in report.values())
    assert {path.name: path.read_bytes() for path in originals.iterdir()} == before


@pytest.mark.parametrize("payload, expected_size", [(b"not gzip", 8), (b"short", 100)])
def test_invalid_download_leaves_no_original_or_partial(
    tmp_path, monkeypatch, payload, expected_size
):
    def fake_open(*args, **kwargs):
        response = BytesIO(payload)
        response.headers = {"Content-Length": str(expected_size)}
        return response

    monkeypatch.setattr("urllib.request.urlopen", fake_open)
    with pytest.raises((gzip.BadGzipFile, ValueError)):
        download_sources(tmp_path)
    assert list(tmp_path.iterdir()) == []
