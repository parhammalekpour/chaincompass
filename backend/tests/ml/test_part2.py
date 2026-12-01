from __future__ import annotations

import importlib.util
import os
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest


def _research_import(name: str) -> Any:
    if os.getenv("CI", "").lower() == "true" and importlib.util.find_spec(name) is None:
        pytest.fail(f"required research dependency is missing in CI: {name}")
    return pytest.importorskip(name)


np = _research_import("numpy")
_research_import("sklearn")

from app.ml.bootstrap import (  # noqa: E402
    BlockSamples,
    BootstrapInterval,
    paired_brier_intervals,
)
from app.ml.dataset import Dataset, DatasetRow, Fold  # noqa: E402
from app.ml.models import fit_predict_fold  # noqa: E402
from app.ml.part2 import (  # noqa: E402
    CHAIN_SERIES,
    FeaturePair,
    build_fold_plans,
    build_part2_features,
    calendar_date_ids,
    causal_stale_dates,
    chain_succeeds,
    ensure_part2_outputs_absent,
    log_change_at,
    paired_fold_features,
    part2_bootstrap_intervals,
    part2_verdict,
    run_part2_analysis,
    synthetic_leaky_canary_auc,
)


def _dataset_and_fold(
    training_rows: int = 365,
    test_rows: int = 2,
    training_positives: int = 10,
) -> tuple[Dataset, Fold, dict[int, FeaturePair]]:
    first = date(2020, 1, 1)
    test_start_offset = training_rows + 30
    rows = []
    for index in range(training_rows + test_rows):
        obs_offset = (
            index
            if index < training_rows
            else test_start_offset + index - training_rows
        )
        rows.append(
            DatasetRow(
                chain="btc",
                obs_date=first + timedelta(days=obs_offset),
                y=int(index < training_positives),
                features=tuple(index % 3 for _ in range(16)),
                rv7=1,
                rv30=1,
                q80=1,
                rv30_fwd=1,
            )
        )
    train_indices = tuple(range(training_rows))
    test_indices = tuple(range(training_rows, training_rows + test_rows))
    test_start = first + timedelta(days=test_start_offset)
    fold = Fold(
        index=0,
        test_start=test_start,
        test_end_exclusive=test_start + timedelta(days=test_rows),
        train_cutoff=test_start - timedelta(days=31),
        train_indices=train_indices,
        test_indices=test_indices,
    )
    features = {
        index: FeaturePair(
            price=np.full(16, index % 3, dtype=np.int64),
            with_fundamentals=np.full(19, index % 3, dtype=np.int64),
        )
        for index in range(len(rows))
    }
    return Dataset(tuple(rows), "synthetic"), fold, features


def test_causal_stale_marks_seventh_day_and_is_prefix_stable() -> None:
    first = date(2024, 1, 1)
    values = {first + timedelta(days=index): Decimal("7") for index in range(10)}
    stale = causal_stale_dates(values)
    cutoff = first + timedelta(days=7)
    truncated = {
        obs_date: value for obs_date, value in values.items() if obs_date <= cutoff
    }
    truncated_stale = causal_stale_dates(truncated)

    assert first + timedelta(days=5) not in stale
    assert first + timedelta(days=6) in stale
    assert first + timedelta(days=7) in stale
    assert truncated_stale == frozenset(
        obs_date for obs_date in stale if obs_date <= cutoff
    )


def test_log_change_at_is_unchanged_by_later_observations() -> None:
    first = date(2024, 1, 1)
    values = {first + timedelta(days=index): Decimal(index + 1) for index in range(101)}
    target = first + timedelta(days=100)
    values.update(
        {first + timedelta(days=index): Decimal(1000) for index in range(101, 111)}
    )
    full_change = log_change_at(values, causal_stale_dates(values), target)
    prefix = {day: value for day, value in values.items() if day <= target}
    prefix_change = log_change_at(prefix, causal_stale_dates(prefix), target)

    assert full_change == prefix_change
    assert full_change is not None


def test_feature_eligibility_requires_exact_positive_values_for_every_series() -> None:
    target = date(2024, 6, 1)
    prior = target - timedelta(days=90)
    row = DatasetRow(
        chain="btc",
        obs_date=target,
        y=0,
        features=tuple(0 for _ in range(16)),
        rv7=1,
        rv30=1,
        q80=1,
        rv30_fwd=1,
    )
    dataset = Dataset((row,), "synthetic")
    series = {
        (chain, metric): {prior: Decimal("10"), target: Decimal("20")}
        for chain, metrics in CHAIN_SERIES.items()
        if chain == "btc"
        for metric in metrics
    }
    del series[("btc", "tx_count")][prior]

    assert build_part2_features(dataset, series) == {}
    series[("btc", "tx_count")][prior] = Decimal("10")
    assert set(build_part2_features(dataset, series)) == {0}


def test_training_minimum_and_non_evaluated_test_exclusion() -> None:
    dataset, fold, features = _dataset_and_fold(training_positives=10)
    plan = build_fold_plans(dataset, (fold,), features)[0]
    assert len(plan.training_indices) == 365
    assert plan.training_positives == 10
    assert plan.evaluated
    assert plan.scored_test_indices == plan.eligible_test_indices

    training_price, training_pf, test_price, test_pf = paired_fold_features(
        plan,
        features,
    )
    assert len(training_price) == len(training_pf) == 365
    assert len(test_price) == len(test_pf) == len(plan.scored_test_indices)

    below_row_floor_dataset, below_row_floor_fold, below_row_floor_features = (
        _dataset_and_fold(training_rows=364, training_positives=10)
    )
    below_row_floor = build_fold_plans(
        below_row_floor_dataset,
        (below_row_floor_fold,),
        below_row_floor_features,
    )[0]
    assert not below_row_floor.evaluated
    assert below_row_floor.eligible_test_indices
    assert below_row_floor.scored_test_indices == ()

    (
        below_positive_floor_dataset,
        below_positive_floor_fold,
        below_positive_floor_features,
    ) = _dataset_and_fold(training_positives=9)
    below_positive_floor = build_fold_plans(
        below_positive_floor_dataset,
        (below_positive_floor_fold,),
        below_positive_floor_features,
    )[0]
    assert len(below_positive_floor.training_indices) == 365
    assert below_positive_floor.training_positives == 9
    assert not below_positive_floor.evaluated
    assert below_positive_floor.scored_test_indices == ()


def test_calendar_bootstrap_includes_empty_days_without_weighting_them() -> None:
    first = date(2024, 1, 1)
    calendar, date_ids = calendar_date_ids((first, first + timedelta(days=2)))
    assert len(calendar) == 3
    assert date_ids.tolist() == [0, 2]

    samples = BlockSamples(
        block_length=3,
        starts=np.asarray([[0]], dtype=np.int64),
        date_indices=np.asarray([[0, 1, 2]], dtype=np.int64),
    )
    labels = np.asarray([0, 1], dtype=np.int8)
    interval = paired_brier_intervals(
        labels,
        date_ids,
        {
            "PF": np.asarray([0.1, 0.9], dtype=np.float64),
            "P": np.asarray([0.5, 0.5], dtype=np.float64),
        },
        (("PF", "P"),),
        samples,
        total_alpha=0.05 / 4,
    )[("PF", "P")]
    assert interval.mean_difference == pytest.approx(-0.24)

    short_intervals = part2_bootstrap_intervals(
        (first, first + timedelta(days=1)),
        labels,
        np.asarray([0.5, 0.5], dtype=np.float64),
        np.asarray([0.1, 0.9], dtype=np.float64),
    )
    assert short_intervals[30] is None
    assert short_intervals[60] is None
    assert not chain_succeeds(True, 0.2, 0.1, short_intervals)


def test_success_requires_both_negative_bootstrap_bounds_and_two_percent_gain() -> None:
    passing_intervals = {
        30: BootstrapInterval(-0.1, -0.01, -0.05, 2000),
        60: BootstrapInterval(-0.1, -0.01, -0.05, 2000),
    }
    one_nonnegative_upper = {
        **passing_intervals,
        60: BootstrapInterval(-0.1, 0, -0.01, 2000),
    }

    assert chain_succeeds(True, 0.2, 0.19, passing_intervals)
    assert not chain_succeeds(True, 0.2, 0.199, passing_intervals)
    assert not chain_succeeds(True, 0.2, 0.19, one_nonnegative_upper)


def test_synthetic_analysis_uses_evaluated_test_union_and_published_b1_vector() -> None:
    dataset, fold, features = _dataset_and_fold(test_rows=65)
    b1_probabilities = np.full(len(dataset.rows), 0.5, dtype=np.float64)

    results = run_part2_analysis(
        dataset,
        (fold,),
        features,
        b1_probabilities,
    )
    btc = results["chains"]["btc"]

    assert results["verdict"] == "NOT INFORMATIVE"
    assert btc["rows"] == 65
    assert btc["positives"] == 0
    assert btc["brier"]["P"] is not None
    assert btc["brier"]["PF"] is not None
    assert btc["brier"]["B1"] == pytest.approx(0.25)
    assert btc["bootstrap"]["30"] != "not computable"
    assert btc["bootstrap"]["60"] != "not computable"
    assert "predictions" not in results


@pytest.mark.parametrize(
    ("informative", "success", "expected"),
    [
        (
            {"btc": True, "eth": True},
            {"btc": True, "eth": True},
            "FUNDAMENTALS ADD INFORMATION",
        ),
        ({"btc": True, "eth": True}, {"btc": True, "eth": False}, "NEGATIVE"),
        ({"btc": True, "eth": False}, {"btc": True, "eth": False}, "NOT INFORMATIVE"),
    ],
)
def test_verdict_logic(
    informative: dict[str, bool],
    success: dict[str, bool],
    expected: str,
) -> None:
    assert part2_verdict(informative, success) == expected


def test_part2_run_once_refuses_existing_outputs(tmp_path: Any) -> None:
    markdown_path = tmp_path / "ML_RESULTS_PART2.md"
    json_path = tmp_path / "ml_part2_results.json"
    ensure_part2_outputs_absent(markdown_path, json_path)
    json_path.write_text("existing", encoding="utf-8")

    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        ensure_part2_outputs_absent(markdown_path, json_path)


def test_synthetic_canary_detects_leak_and_noise_feature_does_not_succeed() -> None:
    assert synthetic_leaky_canary_auc() >= 0.99

    rng = np.random.default_rng(551)
    training_labels = np.tile(np.asarray([0, 1], dtype=np.int8), 200)
    test_labels = np.tile(np.asarray([0, 1], dtype=np.int8), 120)
    training_signal = training_labels.reshape(-1, 1)
    test_signal = test_labels.reshape(-1, 1)
    training_noise = rng.integers(-1000, 1001, size=len(training_labels))
    test_noise = rng.integers(-1000, 1001, size=len(test_labels))
    training_pf = np.column_stack((training_signal[:, 0], training_noise))
    test_pf = np.column_stack((test_signal[:, 0], test_noise))
    price_fit = fit_predict_fold(
        "M1",
        training_signal,
        training_labels,
        test_signal,
    )
    fundamental_fit = fit_predict_fold(
        "M1",
        training_pf,
        training_labels,
        test_pf,
    )
    test_dates = tuple(
        date(2025, 1, 1) + timedelta(days=index) for index in range(len(test_labels))
    )
    intervals = part2_bootstrap_intervals(
        test_dates,
        test_labels,
        price_fit.probabilities,
        fundamental_fit.probabilities,
    )
    price_brier = float(np.mean((price_fit.probabilities - test_labels) ** 2))
    fundamental_brier = float(
        np.mean((fundamental_fit.probabilities - test_labels) ** 2)
    )

    assert not chain_succeeds(
        True,
        price_brier,
        fundamental_brier,
        intervals,
    )
