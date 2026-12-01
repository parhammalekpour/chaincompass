from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
from numpy.typing import NDArray
from sklearn.metrics import roc_auc_score

from app.ml.dataset import Dataset, DatasetRow, Fold

FloatArray = NDArray[np.float64]
IntArray = NDArray[np.int8]
INDEXED_SERIES = ("B0", "B1", "B3", "M1", "M2")
WITHIN_FOLD_AUC_SERIES = ("B1", "B3", "M1", "M2")
RATE_SERIES = ("B0", "B1", "M1", "M2")


def within_fold_rank_percentile(scores: FloatArray) -> FloatArray:
    values = np.asarray(scores, dtype=np.float64)
    if values.ndim != 1 or len(values) == 0 or not np.all(np.isfinite(values)):
        raise ValueError("rank percentiles require non-empty finite scores")
    if len(values) == 1:
        return np.asarray([0.5], dtype=np.float64)

    order = np.argsort(values, kind="stable")
    sorted_values = values[order]
    percentiles = np.empty(len(values), dtype=np.float64)
    start = 0
    while start < len(values):
        end = start + 1
        while end < len(values) and sorted_values[end] == sorted_values[start]:
            end += 1
        average_rank = (start + end - 1) / 2.0
        percentiles[order[start:end]] = average_rank / (len(values) - 1)
        start = end
    return percentiles


def summarize_fold_auc(
    labels: IntArray,
    probabilities: FloatArray,
    folds: Sequence[Sequence[int]],
) -> dict[str, Any]:
    y = np.asarray(labels, dtype=np.int8)
    p = np.asarray(probabilities, dtype=np.float64)
    if y.ndim != 1 or p.shape != y.shape or len(y) == 0:
        raise ValueError("fold AUC inputs must be aligned non-empty vectors")

    per_fold: list[dict[str, float | int | None]] = []
    values: list[float] = []
    for fold_number, indices in enumerate(folds):
        selected = np.asarray(indices, dtype=np.intp)
        fold_labels = y[selected]
        fold_probabilities = p[selected]
        auc = (
            float(roc_auc_score(fold_labels, fold_probabilities))
            if np.unique(fold_labels).size == 2
            else None
        )
        per_fold.append(
            {
                "fold": fold_number,
                "rows": len(selected),
                "positives": int(np.sum(fold_labels)),
                "auc": auc,
            }
        )
        if auc is not None:
            values.append(auc)
    return {
        "per_fold": per_fold,
        "defined_fold_count": len(values),
        "mean": float(np.mean(values)) if values else None,
        "median": float(np.median(values)) if values else None,
        "fraction_below_0_5": (
            float(np.mean(np.asarray(values) < 0.5)) if values else None
        ),
    }


def aggregate_fold_rates(
    training_labels: IntArray,
    test_labels: IntArray,
    test_probabilities: Mapping[str, FloatArray],
) -> dict[str, Any]:
    train_y = np.asarray(training_labels, dtype=np.int8)
    test_y = np.asarray(test_labels, dtype=np.int8)
    if train_y.ndim != 1 or len(train_y) == 0:
        raise ValueError("fold aggregation requires non-empty training labels")
    if test_y.ndim != 1 or len(test_y) == 0:
        raise ValueError("fold aggregation requires non-empty test labels")
    series: dict[str, dict[str, float]] = {}
    for name in INDEXED_SERIES:
        probabilities = np.asarray(test_probabilities[name], dtype=np.float64)
        if probabilities.shape != test_y.shape or not np.all(
            np.isfinite(probabilities)
        ):
            raise ValueError(f"{name} probabilities must align with test labels")
        series[name] = {
            "mean_predicted_probability": float(np.mean(probabilities)),
        }
    return {
        "training_rows": len(train_y),
        "training_positives": int(np.sum(train_y)),
        "training_positive_rate": float(np.mean(train_y)),
        "test_rows": len(test_y),
        "test_positives": int(np.sum(test_y)),
        "test_positive_rate": float(np.mean(test_y)),
        "mean_predicted_probability": series,
    }


def _aligned_test_indices(dataset: Dataset, folds: Sequence[Fold]) -> list[int]:
    return sorted(
        {index for fold in folds for index in fold.test_indices},
        key=lambda index: (
            dataset.rows[index].obs_date,
            dataset.rows[index].chain,
        ),
    )


def reproduce_pooled_briers(
    dataset: Dataset,
    folds: Sequence[Fold],
    probabilities: Mapping[str, FloatArray],
    published_metrics: Mapping[str, Mapping[str, Any]],
    *,
    tolerance: float = 1e-12,
) -> dict[str, dict[str, float | bool]]:
    indices = _aligned_test_indices(dataset, folds)
    labels = np.asarray([dataset.rows[index].y for index in indices], dtype=np.float64)
    comparisons: dict[str, dict[str, float | bool]] = {}
    for name in ("B0", "B1", "B2", "B3", "M1", "M2", "M3"):
        selected_probabilities = probabilities[name][np.asarray(indices, dtype=np.intp)]
        actual = float(np.mean((selected_probabilities - labels) ** 2))
        expected = float(published_metrics[name]["brier"])
        comparisons[name] = {
            "published": expected,
            "recomputed": actual,
            "absolute_difference": abs(expected - actual),
            "passed": abs(expected - actual) <= tolerance,
        }
    return comparisons


def _rate_summary(
    rows: Sequence[DatasetRow],
    probabilities: Mapping[str, FloatArray],
    indices: Sequence[int],
) -> dict[str, Any]:
    selected_rows = [rows[index] for index in indices]
    if not selected_rows:
        return {"rows": 0, "positives": 0, "realized_positive_rate": None, "series": {}}
    labels = np.asarray([row.y for row in selected_rows], dtype=np.int8)
    return {
        "rows": len(selected_rows),
        "positives": int(np.sum(labels)),
        "realized_positive_rate": float(np.mean(labels)),
        "series": {
            name: {
                "mean_predicted_probability": float(
                    np.mean(probabilities[name][np.asarray(indices, dtype=np.intp)])
                ),
            }
            for name in RATE_SERIES
        },
    }


def build_diagnostics(
    dataset: Dataset,
    folds: Sequence[Fold],
    probabilities: Mapping[str, FloatArray],
) -> dict[str, Any]:
    rows = dataset.rows
    test_indices = _aligned_test_indices(dataset, folds)
    if not test_indices:
        raise ValueError("diagnostics require test rows")
    labels = np.asarray([rows[index].y for index in test_indices], dtype=np.int8)
    test_positions = {
        dataset_index: position for position, dataset_index in enumerate(test_indices)
    }
    fold_test_positions = [
        [test_positions[index] for index in fold.test_indices] for fold in folds
    ]

    per_fold: list[dict[str, Any]] = []
    within_fold_auc: dict[str, Any] = {}
    for fold, test_positions_for_fold in zip(folds, fold_test_positions, strict=True):
        fold_probabilities = {
            name: probabilities[name][np.asarray(fold.test_indices, dtype=np.intp)]
            for name in INDEXED_SERIES
        }
        summary = aggregate_fold_rates(
            np.asarray([rows[index].y for index in fold.train_indices], dtype=np.int8),
            np.asarray([rows[index].y for index in fold.test_indices], dtype=np.int8),
            fold_probabilities,
        )
        per_fold.append(
            {
                "fold": fold.index,
                "test_start": fold.test_start.isoformat(),
                "test_end_exclusive": fold.test_end_exclusive.isoformat(),
                **summary,
            }
        )
        fold_labels = labels[np.asarray(test_positions_for_fold, dtype=np.intp)]
        for name in WITHIN_FOLD_AUC_SERIES:
            within_fold_auc.setdefault(name, []).append(
                (fold.index, fold_labels, fold_probabilities[name])
            )

    auc_results: dict[str, Any] = {}
    for name in within_fold_auc:
        fold_indices = [
            [test_positions[index] for index in fold.test_indices] for fold in folds
        ]
        auc_results[name] = summarize_fold_auc(
            labels,
            probabilities[name][np.asarray(test_indices, dtype=np.intp)],
            fold_indices,
        )

    rank_percentile_auc: dict[str, float | None] = {}
    for name in WITHIN_FOLD_AUC_SERIES:
        pooled_probabilities = probabilities[name][
            np.asarray(test_indices, dtype=np.intp)
        ]
        ranked = np.empty(len(test_indices), dtype=np.float64)
        for fold, positions in zip(folds, fold_test_positions, strict=True):
            fold_values = probabilities[name][
                np.asarray(fold.test_indices, dtype=np.intp)
            ]
            ranked[np.asarray(positions, dtype=np.intp)] = within_fold_rank_percentile(
                fold_values
            )
        rank_percentile_auc[name] = (
            float(roc_auc_score(labels, ranked))
            if np.unique(labels).size == 2
            else None
        )
        if len(pooled_probabilities) != len(ranked):
            raise ValueError("rank-percentile transform lost test rows")

    first_test_start = min(fold.test_start for fold in folds)
    last_test_end = max(fold.test_end_exclusive for fold in folds)
    midpoint = first_test_start + (last_test_end - first_test_start) // 2
    halves = {
        "first": _rate_summary(
            rows,
            probabilities,
            [index for index in test_indices if rows[index].obs_date < midpoint],
        ),
        "second": _rate_summary(
            rows,
            probabilities,
            [index for index in test_indices if rows[index].obs_date >= midpoint],
        ),
    }
    years = sorted({rows[index].obs_date.year for index in test_indices})
    calendar_years = {
        str(year): _rate_summary(
            rows,
            probabilities,
            [index for index in test_indices if rows[index].obs_date.year == year],
        )
        for year in years
    }

    training_indices = sorted({index for fold in folds for index in fold.train_indices})
    training_labels = np.asarray(
        [rows[index].y for index in training_indices], dtype=np.int8
    )
    test_labels = np.asarray([rows[index].y for index in test_indices], dtype=np.int8)
    return {
        "per_fold": per_fold,
        "within_fold_auc": auc_results,
        "pooled_rank_percentile_auc": rank_percentile_auc,
        "period_rates": {
            "chronological_halves": halves,
            "calendar_years": calendar_years,
        },
        "training_history_vs_test_union": {
            "training_rows": len(training_labels),
            "training_positives": int(np.sum(training_labels)),
            "training_positive_rate": float(np.mean(training_labels)),
            "test_rows": len(test_labels),
            "test_positives": int(np.sum(test_labels)),
            "test_positive_rate": float(np.mean(test_labels)),
        },
    }


def render_diagnostics_markdown(diagnostics: Mapping[str, Any]) -> str:
    lines = [
        "Exploratory diagnostics, written after Study 1 results were seen. "
        "They do not change the verdict (NEGATIVE) and are not a model evaluation.",
        "",
        "# Study 1 post-hoc diagnostics D1",
        "",
        "Descriptive diagnostics for historical risk estimates only.",
        "",
        "## Per-fold rates and mean predicted probability",
        "",
        "| Fold | Test rows | Test positives | Test rate | Training rows | "
        "Training positives | Training rate | B0 mean p | B1 mean p | "
        "B3 mean p | M1 mean p | M2 mean p |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for fold in diagnostics["per_fold"]:
        means = fold["mean_predicted_probability"]
        lines.append(
            f"| {fold['fold']} | {fold['test_rows']} | {fold['test_positives']} "
            f"| {fold['test_positive_rate']:.6f} | {fold['training_rows']} "
            f"| {fold['training_positives']} | {fold['training_positive_rate']:.6f} "
            f"| {means['B0']['mean_predicted_probability']:.6f} "
            f"| {means['B1']['mean_predicted_probability']:.6f} "
            f"| {means['B3']['mean_predicted_probability']:.6f} "
            f"| {means['M1']['mean_predicted_probability']:.6f} "
            f"| {means['M2']['mean_predicted_probability']:.6f} |"
        )

    lines.extend(
        [
            "",
            "## Within-fold AUC (descriptive)",
            "",
            "| Series | Fold | Rows | Positives | AUC |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for name, summary in diagnostics["within_fold_auc"].items():
        for fold in summary["per_fold"]:
            auc = "n/a" if fold["auc"] is None else f"{fold['auc']:.6f}"
            lines.append(
                f"| {name} | {fold['fold']} | {fold['rows']} "
                f"| {fold['positives']} | {auc} |"
            )
    lines.extend(
        [
            "",
            "| Series | Defined folds | Mean AUC | Median AUC | Fraction below 0.5 |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for name, summary in diagnostics["within_fold_auc"].items():
        lines.append(
            f"| {name} | {summary['defined_fold_count']} "
            f"| {summary['mean']:.6f} | {summary['median']:.6f} "
            f"| {summary['fraction_below_0_5']:.6f} |"
        )

    lines.extend(
        [
            "",
            "## Pooled AUC after within-fold rank-percentile transformation",
            "",
            "| Series | Pooled rank-percentile AUC |",
            "|---|---:|",
        ]
    )
    for name, auc in diagnostics["pooled_rank_percentile_auc"].items():
        lines.append(f"| {name} | {'n/a' if auc is None else f'{auc:.6f}'} |")

    lines.extend(
        [
            "",
            "## Mean predicted probability versus realized rate",
            "",
            "| Period | Rows | Positives | Realized rate | Series | Mean p |",
            "|---|---:|---:|---:|---|---:|",
        ]
    )
    period_groups = [
        ("half", diagnostics["period_rates"]["chronological_halves"]),
        ("year", diagnostics["period_rates"]["calendar_years"]),
    ]
    for period_type, group in period_groups:
        for period, summary in group.items():
            for name, values in summary["series"].items():
                lines.append(
                    f"| {period_type} {period} | {summary['rows']} "
                    f"| {summary['positives']} "
                    f"| {summary['realized_positive_rate']:.6f} "
                    f"| {name} | {values['mean_predicted_probability']:.6f} |"
                )

    history = diagnostics["training_history_vs_test_union"]
    lines.extend(
        [
            "",
            "## Training-history and test-union positive rates",
            "",
            "| Set | Rows | Positives | Positive rate |",
            "|---|---:|---:|---:|",
            f"| Unique training-history rows | {history['training_rows']} "
            f"| {history['training_positives']} "
            f"| {history['training_positive_rate']:.6f} |",
            f"| Test-union rows | {history['test_rows']} "
            f"| {history['test_positives']} | {history['test_positive_rate']:.6f} |",
            "",
            "These exploratory summaries do not revise the Study 1 verdict or "
            "establish a forecast.",
            "",
        ]
    )
    return "\n".join(lines)
