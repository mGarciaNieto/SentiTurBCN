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
    spec = charts.satisfaction_line(data.monthly(COUNTS)).to_dict()
    rule, line = spec["layer"]
    assert rule["mark"]["type"] == "rule"
    assert line["encoding"]["y"]["scale"]["domain"] == [-1, 1]


def test_monthly_volume_stacks_counts_by_sentiment():
    shares = data.sentiment_shares(data.monthly(COUNTS), ["period_month"])
    spec = charts.monthly_volume(shares).to_dict()
    assert spec["encoding"]["y"]["field"] == "sentiment_count"
    assert spec["encoding"]["order"]["field"] == "sentiment_order"


@pytest.mark.parametrize("sentiment", ["negative", "positive"])
def test_topic_ranking_uses_the_sentiment_color(sentiment):
    ranking = data.topic_ranking(COUNTS, TOPICS, sentiment)
    spec = charts.topic_ranking(ranking, sentiment).to_dict()
    assert spec["mark"]["color"] == charts.SENTIMENT_COLORS[sentiment]
    assert spec["encoding"]["x"]["field"] == f"{sentiment}_count"
