import json
import subprocess
import sys
from contextlib import nullcontext
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from deltalake import write_deltalake

from sentiturbcn import pipeline
from sentiturbcn.storage import synthetic_sample


@pytest.fixture
def trial(tmp_path):
    silver = synthetic_sample()
    first, second, third = silver["review_id"].to_pylist()
    pq.write_table(silver, tmp_path / "silver.parquet")
    pq.write_table(
        pa.table(
            {
                "review_id": [third, first, second],
                "sentiment": ["negative", "positive", "neutral"],
            }
        ),
        tmp_path / "sentiments.parquet",
    )
    write_deltalake(
        str(tmp_path / "review_topics"),
        pa.table({"review_id": [second, first, third], "topic_id": [0, 0, -1]}),
    )
    return [
        "-m",
        "sentiturbcn.pipeline",
        "--silver",
        str(tmp_path / "silver.parquet"),
        "--sentiments",
        str(tmp_path / "sentiments.parquet"),
        "--review-topics",
        str(tmp_path / "review_topics"),
    ]


def test_pipeline_reports_totals_and_exports_gold(tmp_path, trial):
    output = tmp_path / "gold.parquet"
    command = [sys.executable, *trial, "--gold-output", str(output)]
    result = subprocess.run(command, capture_output=True, text=True, check=True)

    assert json.loads(result.stdout) == {
        "silver_rows": 3,
        "gold_rows": 3,
        "indicator_rows": 3,
        "reviews_counted": 3,
    }
    gold = pq.read_table(output)
    assert gold["review_id"].equals(synthetic_sample()["review_id"])
    assert gold["sentiment"].to_pylist() == ["positive", "neutral", "negative"]
    assert gold["topic_id"].to_pylist() == [0, 0, -1]


def test_pipeline_stops_on_mismatched_review_ids(tmp_path, trial):
    sentiments_path = tmp_path / "sentiments.parquet"
    pq.write_table(pq.read_table(sentiments_path).slice(1), sentiments_path)
    output = tmp_path / "gold.parquet"
    command = [sys.executable, *trial, "--gold-output", str(output)]

    result = subprocess.run(command, capture_output=True, text=True)

    assert result.returncode == 1
    assert "1 absències" in result.stderr
    assert not output.exists()


def test_pipeline_rejects_an_incomplete_catalog_before_export(tmp_path, trial):
    catalog = tmp_path / "topic_catalog.parquet"
    pq.write_table(
        pa.table({"topic_id": [0], "label": ["Neteja"], "keywords": [["clean"]]}),
        catalog,
    )
    output = tmp_path / "gold.parquet"
    command = [
        sys.executable,
        *trial,
        "--topic-catalog",
        str(catalog),
        "--gold-output",
        str(output),
    ]

    result = subprocess.run(command, capture_output=True, text=True)

    assert result.returncode == 1
    assert "Falten temes" in result.stderr
    assert not output.exists()


def test_pipeline_loads_only_with_catalog_and_model_metadata(
    tmp_path, trial, monkeypatch, capsys
):
    connection = object()
    connect = Mock(return_value=nullcontext(connection))
    load_run = Mock(return_value=7)
    monkeypatch.setitem(sys.modules, "psycopg", SimpleNamespace(Error=RuntimeError))
    monkeypatch.setattr(pipeline.indicators_db, "connect", connect)
    monkeypatch.setattr(pipeline.indicators_db, "load_run", load_run)
    args = trial[1:]
    monkeypatch.setattr(sys, "argv", args)

    pipeline.main()
    assert "run_id" not in json.loads(capsys.readouterr().out)
    connect.assert_not_called()

    monkeypatch.setattr(sys, "argv", [*args, "--load"])
    with pytest.raises(SystemExit) as exc:
        pipeline.main()
    assert exc.value.code == 2
    connect.assert_not_called()

    topic_catalog = tmp_path / "topic_catalog.parquet"
    topics = pa.table(
        {
            "topic_id": [-1, 0],
            "label": ["Sense tema", "Neteja"],
            "keywords": [[], ["clean"]],
        }
    )
    pq.write_table(topics, topic_catalog)
    catalog_args = [*args, "--topic-catalog", str(topic_catalog)]
    monkeypatch.setattr(sys, "argv", catalog_args)
    pipeline.main()
    assert json.loads(capsys.readouterr().out)["topics"] == 2
    connect.assert_not_called()

    monkeypatch.setattr(
        sys,
        "argv",
        [
            *catalog_args,
            "--load",
            "--sentiment-model",
            "sentiment-model",
            "--embedding-model",
            "embedding-model",
            "--capture-date",
            "2025-01-02",
        ],
    )

    pipeline.main()

    assert json.loads(capsys.readouterr().out)["run_id"] == 7
    connect.assert_called_once_with()
    passed_connection, counts, passed_topics = load_run.call_args.args
    assert passed_connection is connection
    assert sum(counts["review_count"].to_pylist()) == 3
    assert passed_topics.equals(topics)
    assert load_run.call_args.kwargs == {
        "sentiment_model": "sentiment-model",
        "embedding_model": "embedding-model",
        "capture_dates": {"inside_airbnb_bcn": date(2025, 1, 2)},
    }
