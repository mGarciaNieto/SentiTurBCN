import json
import sys
from types import SimpleNamespace

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from deltalake import DeltaTable, write_deltalake

from sentiturbcn import sentiment


def test_loader_uses_agreed_model_and_requested_revision(monkeypatch):
    calls = []
    model = object()

    def pipeline(task, **kwargs):
        calls.append((task, kwargs))
        return model

    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(pipeline=pipeline))
    assert sentiment.load_model(revision="fixed-revision") is model
    assert calls == [
        (
            "text-classification",
            {
                "model": sentiment.MODEL_NAME,
                "tokenizer": sentiment.MODEL_NAME,
                "device": "cpu",
                "framework": "pt",
                "revision": "fixed-revision",
            },
        )
    ]


class FakeModel:
    def __init__(self):
        self.calls = []

    def __call__(self, texts, **kwargs):
        self.calls.append((texts, kwargs))
        return [
            [
                {"label": "Positive", "score": 0.8},
                {"label": "Negative", "score": 0.15},
                {"label": "Neutral", "score": 0.05},
            ]
            for _ in texts
        ]


def reviews():
    return pa.table(
        {
            "review_id": ["9007199254740992", "9007199254740993"],
            "text_clean": ["Great room! 😊", "Not clean. @someone https://example.org"],
            "district": [None, "Synthetic district"],
        }
    )


def test_predictions_map_labels_scores_and_preserve_ids_without_text():
    model = FakeModel()
    table = reviews()
    result = sentiment.predict_reviews(table, model=model, batch_size=2)
    assert result.schema == sentiment.SENTIMENT_SCHEMA
    assert result["review_id"].to_pylist() == table["review_id"].to_pylist()
    assert result["sentiment"].to_pylist() == ["positive"] * 2
    assert result["probability_negative"].to_pylist() == pytest.approx([0.15] * 2)
    assert result["sentiment_score"].to_pylist() == pytest.approx([0.8] * 2)
    assert "text_clean" not in result.column_names
    assert model.calls == [
        (
            ["Great room! 😊", "Not clean. @user http"],
            {
                "batch_size": 2,
                "top_k": None,
                "truncation": True,
                "max_length": 512,
                "padding": True,
            },
        )
    ]
    assert table.equals(reviews())


@pytest.mark.parametrize("kind", ["negative", "neutral", "positive"])
def test_all_three_classes_are_supported(kind):
    def model(texts, **kwargs):
        return [
            [
                {"label": name, "score": 1.0 if name == kind else 0.0}
                for name in sentiment.LABELS
            ]
            for _ in texts
        ]

    assert (
        sentiment.predict_reviews(reviews(), model=model)["sentiment"].to_pylist()
        == [kind] * 2
    )


@pytest.mark.parametrize("batch_size", [0, -1, True, 1.5])
def test_invalid_batch_size(batch_size):
    with pytest.raises(ValueError):
        sentiment.predict_reviews(reviews(), model=FakeModel(), batch_size=batch_size)


@pytest.mark.parametrize(
    "table",
    [
        pa.table({"review_id": ["1"], "text": ["Great"]}),
        pa.table({"review_id": [1], "text_clean": ["Great"]}),
        pa.table({"review_id": ["1", "1"], "text_clean": ["Great", "Fine"]}),
        pa.table({"review_id": [" "], "text_clean": ["Great"]}),
        pa.table({"review_id": ["1 "], "text_clean": ["Great"]}),
        pa.table(
            {"review_id": ["1"], "text_clean": pa.array([None], type=pa.string())}
        ),
        pa.table({"review_id": ["1"], "text_clean": [" "]}),
    ],
)
def test_invalid_input_is_rejected_before_inference(table):
    model = FakeModel()
    with pytest.raises(ValueError):
        sentiment.predict_reviews(table, model=model)
    assert not model.calls


@pytest.mark.parametrize(
    "prediction",
    [
        [],
        [{"label": "LABEL_0", "score": 1}],
        [{"label": name, "score": float("nan")} for name in sentiment.LABELS],
        [{"label": name, "score": 0.5} for name in sentiment.LABELS],
        [{"label": name, "score": 2} for name in sentiment.LABELS],
    ],
)
def test_invalid_model_response_is_rejected(prediction):
    with pytest.raises(ValueError):
        sentiment.predict_reviews(
            reviews(), model=lambda texts, **kw: [prediction] * len(texts)
        )


def test_empty_input_does_not_call_model():
    model = FakeModel()
    result = sentiment.predict_reviews(reviews().slice(0, 0), model=model)
    assert result.schema == sentiment.SENTIMENT_SCHEMA
    assert result.num_rows == 0
    assert not model.calls


def test_parquet_chunking_and_overwrite_protection(tmp_path):
    source, output = tmp_path / "silver.parquet", tmp_path / "sentiment.parquet"
    pq.write_table(reviews(), source)
    report = sentiment.predict_parquet(source, output, model=FakeModel(), chunk_size=1)
    assert report["rows"] == 2
    assert report["counts_by_sentiment"] == {"positive": 2}
    expected = sentiment.predict_reviews(reviews(), model=FakeModel())
    assert pq.read_table(output).equals(expected)
    with pytest.raises(FileExistsError):
        sentiment.predict_parquet(source, output, model=FakeModel())
    assert pq.read_table(output).equals(expected)


def test_duplicate_across_chunks_publishes_no_partial_result(tmp_path):
    source, output = tmp_path / "silver.parquet", tmp_path / "sentiment.parquet"
    pq.write_table(pa.concat_tables([reviews(), reviews()]), source)
    with pytest.raises(ValueError, match="not unique"):
        sentiment.predict_parquet(source, output, model=FakeModel(), chunk_size=2)
    assert not output.exists()
    assert list(tmp_path.iterdir()) == [source]


def test_delta_input_and_single_commit_output(tmp_path):
    source, output = tmp_path / "silver", tmp_path / "sentiment"
    write_deltalake(str(source), reviews())
    report = sentiment.predict_delta(source, output, model=FakeModel(), chunk_size=1)
    restored = DeltaTable(str(output))
    assert restored.version() == 0
    assert (
        restored.to_pyarrow_table()
        .sort_by("review_id")
        .equals(sentiment.predict_reviews(reviews(), model=FakeModel()))
    )
    assert report["output_format"] == "delta"
    with pytest.raises(FileExistsError):
        sentiment.predict_delta(source, output, model=FakeModel())
    assert DeltaTable(str(output)).version() == 0


def test_failed_model_publishes_no_delta(tmp_path):
    source, output = tmp_path / "silver.parquet", tmp_path / "sentiment"
    pq.write_table(reviews(), source)

    def fail(texts, **kwargs):
        raise RuntimeError("Synthetic failure")

    with pytest.raises(RuntimeError):
        sentiment.predict_delta(source, output, model=fail)
    assert not output.exists()


def test_cli_uses_model_and_writes_only_summary(tmp_path, monkeypatch, capsys):
    source, output = tmp_path / "silver.parquet", tmp_path / "sentiment.parquet"
    pq.write_table(reviews(), source)
    monkeypatch.setattr(sentiment, "load_model", lambda **kwargs: FakeModel())
    monkeypatch.setattr(sentiment, "version", lambda name: "test")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "sentiment",
            "--input",
            str(source),
            "--output",
            str(output),
            "--output-format",
            "parquet",
        ],
    )
    sentiment.main()
    report = json.loads(capsys.readouterr().out)
    assert report["rows"] == 2
    assert "Great room" not in json.dumps(report)
    assert pq.read_table(output).num_rows == 2
