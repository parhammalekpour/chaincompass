from __future__ import annotations

import importlib.util
import os
from typing import Any

import pytest


def _research_import(name: str) -> Any:
    if os.getenv("CI", "").lower() == "true" and importlib.util.find_spec(name) is None:
        pytest.fail(f"required research dependency is missing in CI: {name}")
    return pytest.importorskip(name)


np = _research_import("numpy")
_research_import("sklearn")

from app.ml.diagnostics import (  # noqa: E402
    aggregate_fold_rates,
    summarize_fold_auc,
    within_fold_rank_percentile,
)


def test_within_fold_rank_percentiles_average_ties() -> None:
    scores = np.asarray([0.2, 0.9, 0.2, 0.5], dtype=np.float64)

    percentiles = within_fold_rank_percentile(scores)

    assert percentiles == pytest.approx([1 / 6, 1.0, 1 / 6, 2 / 3])


def test_within_fold_auc_skips_and_counts_single_class_folds() -> None:
    labels = np.asarray([0, 1, 0, 1, 0, 0], dtype=np.int8)
    probabilities = np.asarray([0.1, 0.9, 0.4, 0.6, 0.8, 0.7], dtype=np.float64)

    result = summarize_fold_auc(labels, probabilities, ([0, 1, 2, 3], [4, 5]))

    assert result["defined_fold_count"] == 1
    assert result["per_fold"][0]["auc"] == pytest.approx(1.0)
    assert result["per_fold"][1]["auc"] is None
    assert result["mean"] == pytest.approx(1.0)
    assert result["median"] == pytest.approx(1.0)
    assert result["fraction_below_0_5"] == pytest.approx(0.0)


def test_per_fold_aggregation_reports_rates_and_mean_probability() -> None:
    result = aggregate_fold_rates(
        np.asarray([1, 0, 1], dtype=np.int8),
        np.asarray([0, 1], dtype=np.int8),
        {
            "B0": np.asarray([0.2, 0.4], dtype=np.float64),
            "B1": np.asarray([0.1, 0.9], dtype=np.float64),
            "B3": np.asarray([0.3, 0.7], dtype=np.float64),
            "M1": np.asarray([0.25, 0.75], dtype=np.float64),
            "M2": np.asarray([0.15, 0.85], dtype=np.float64),
        },
    )

    assert result["training_rows"] == 3
    assert result["training_positives"] == 2
    assert result["training_positive_rate"] == pytest.approx(2 / 3)
    assert result["test_rows"] == 2
    assert result["test_positives"] == 1
    assert result["test_positive_rate"] == pytest.approx(0.5)
    assert result["mean_predicted_probability"]["B0"][
        "mean_predicted_probability"
    ] == pytest.approx(0.3)
