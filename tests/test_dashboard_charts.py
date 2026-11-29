import pandas as pd
import pytest

alt = pytest.importorskip("altair")

from sentiturbcn import dashboard_charts as charts  # noqa: E402
from sentiturbcn import dashboard_data as data  # noqa: E402


def counts(*rows):
    """Files artificials: (mes, districte, tema, positives, neutres, negatives)."""
    return pd.DataFrame(
        [
            {
                "period_month": pd.Timestamp(2025, month, 1),
                "district": district,
                "topic_id": topic,
                "review_count": positive + neutral + negative,
                "positive_count": positive,
                "neutral_count": neutral,
                "negative_count": negative,
            }
            for month, district, topic, positive, neutral, negative in rows
        ]
    )


COUNTS = counts(
    (7, "Gràcia", 0, 8, 1, 1),
    (7, "Sants", 1, 2, 1, 7),
    (8, "Gràcia", 1, 5, 0, 5),
)
TOPICS = pd.DataFrame(
    {"topic_id": [0, 1], "label": ["Neteja", "Soroll"], "keywords": [[], []]}
)


def color_scale(spec: dict) -> dict:
    layers = spec.get("layer", [spec])
    return next(
        layer["encoding"]["color"]["scale"]
        for layer in layers
        if "scale" in layer["encoding"].get("color", {})
    )


def test_sentiment_colors_are_fixed_and_ordered():
    shares = data.sentiment_shares(data.summarize(COUNTS), [])
    scale = color_scale(charts.sentiment_split(shares).to_dict())
    assert scale["domain"] == ["Negatiu", "Neutre", "Positiu"]
    assert scale["range"] == ["#ec4647", "#9c9c9c", "#257de0"]


def test_groups_are_sorted_by_satisfaction():
    groups = data.summarize(COUNTS, ["district"])
    shares = data.sentiment_shares(groups, ["district"])
    spec = charts.sentiment_by_group(shares, "district", "Districte").to_dict()
    assert spec["encoding"]["y"]["sort"] == ["Gràcia", "Sants"]
    assert spec["encoding"]["x"]["stack"] == "normalize"


def test_satisfaction_line_has_fixed_scale_and_zero_rule():
    spec = charts.satisfaction_line(data.by_period(COUNTS)).to_dict()
    rule, line = spec["layer"]
    assert rule["mark"]["type"] == "rule"
    assert line["encoding"]["y"]["scale"]["domain"] == [-1, 1]


@pytest.mark.parametrize(
    ("period", "unit", "date_format"),
    [
        ("month", "yearmonth", "%m/%Y"),
        ("quarter", "yearquarter", "T%q %Y"),
        ("year", "year", "%Y"),
    ],
)
def test_period_volume_stacks_counts_by_sentiment(period, unit, date_format):
    shares = data.sentiment_shares(data.by_period(COUNTS, period), ["period_start"])
    spec = charts.period_volume(shares, period).to_dict()
    assert spec["encoding"]["y"]["field"] == "sentiment_count"
    assert spec["encoding"]["order"]["field"] == "sentiment_order"
    assert spec["encoding"]["x"]["field"] == "period_label"
    assert spec["encoding"]["tooltip"][0]["timeUnit"] == unit
    assert spec["encoding"]["tooltip"][0]["format"] == date_format


@pytest.mark.parametrize(
    ("period", "starts", "labels"),
    [
        ("month", [(2024, 12), (2025, 1)], ["12/2024", "01/2025"]),
        ("quarter", [(2024, 10), (2025, 1)], ["T4 2024", "T1 2025"]),
        ("year", [(2024, 1), (2025, 1)], ["2024", "2025"]),
    ],
)
def test_period_labels(period, starts, labels):
    starts = pd.Series([pd.Timestamp(year, month, 1) for year, month in starts])
    assert charts.period_labels(starts, period).tolist() == labels
