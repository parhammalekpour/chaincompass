from __future__ import annotations

import math
import subprocess
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from sklearn.metrics import roc_auc_score
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.ingestion import Observation
from app.ml.bootstrap import (
    BootstrapInterval,
    moving_block_samples,
    paired_brier_intervals,
)
from app.ml.dataset import DATA_CUTOFF, Dataset, Fold
from app.ml.models import fit_predict_fold

EXPECTED_DATASET_HASH = (
    "dc409eef38e6f425cc919bd9c52ad53cf5885bee42ce5a016f32eec64a7c8cbe"
)
CHAIN_SERIES: dict[str, tuple[str, ...]] = {
    "btc": ("active_addresses", "tx_count", "hashrate"),
    "eth": (
        "active_addresses",
        "tx_count",
        "tvl_usd",
        "stablecoin_supply_usd",
    ),
    "sol": ("tvl_usd", "stablecoin_supply_usd"),
    "bnb": ("tvl_usd", "stablecoin_supply_usd"),
}
PERMUTATION_SEEDS = tuple(range(12345, 12365))
MIN_TRAINING_ROWS = 365
MIN_TRAINING_POSITIVES = 10
MIN_TEST_POSITIVES = 20
BLOCK_LENGTHS = (30, 60)
N_BOOTSTRAP = 2000
BOOTSTRAP_SEED = 12345
TOTAL_ALPHA = 0.05 / 4

FloatArray = NDArray[np.float64]
LabelArray = NDArray[np.int8]
IntArray = NDArray[np.int64]
SeriesKey = tuple[str, str]
SeriesMap = Mapping[SeriesKey, Mapping[date, Decimal]]


@dataclass(frozen=True)
class FeaturePair:
    price: FloatArray
    with_fundamentals: FloatArray


@dataclass(frozen=True)
class FoldPlan:
    chain: str
    fold_index: int
    training_indices: tuple[int, ...]
    training_positives: int
    eligible_test_indices: tuple[int, ...]
    evaluated: bool

    @property
    def scored_test_indices(self) -> tuple[int, ...]:
        if not self.evaluated:
            return ()
        return self.eligible_test_indices


@dataclass(frozen=True)
class PermutationResults:
    aucs_by_chain: Mapping[str, tuple[float, ...]]
    means_by_chain: Mapping[str, float]
    passed_by_chain: Mapping[str, bool | None]


async def load_part2_observations(
    session: AsyncSession,
) -> dict[SeriesKey, dict[date, Decimal]]:
    metric_codes = tuple(
        sorted({metric for series in CHAIN_SERIES.values() for metric in series})
    )
    result = await session.execute(
        select(
            Observation.chain_code,
            Observation.metric_code,
            Observation.source_code,
            Observation.obs_date,
            Observation.value,
        )
        .where(
            Observation.chain_code.in_(tuple(CHAIN_SERIES)),
            Observation.metric_code.in_(metric_codes),
            Observation.obs_date <= DATA_CUTOFF,
        )
        .order_by(
            Observation.chain_code,
            Observation.metric_code,
            Observation.source_code,
            Observation.obs_date,
        )
    )
    series: dict[SeriesKey, dict[date, Decimal]] = defaultdict(dict)
    sources: dict[SeriesKey, set[str]] = defaultdict(set)
    for chain, metric, source, obs_date, value in result:
        key = (chain, metric)
        sources[key].add(source)
        if not isinstance(value, Decimal):
            raise TypeError("database observation value must be Decimal")
        series[key][obs_date] = value

    multiple_sources = {
        key: sorted(source_codes)
        for key, source_codes in sources.items()
        if len(source_codes) > 1
    }
    if multiple_sources:
        details = "; ".join(
            f"{chain}/{metric}: {','.join(source_codes)}"
            for (chain, metric), source_codes in sorted(multiple_sources.items())
        )
        raise ValueError(
            "Part 2 series require one stored source per chain and metric; "
            f"found multiple sources: {details}"
        )
    return dict(series)


def causal_stale_dates(values: Mapping[date, Decimal]) -> frozenset[date]:
    stale: set[date] = set()
    for obs_date in sorted(values):
        run_dates = tuple(
            obs_date - timedelta(days=offset) for offset in range(6, -1, -1)
        )
        if all(day in values for day in run_dates) and all(
            values[day] == values[obs_date] for day in run_dates
        ):
            stale.add(obs_date)
    return frozenset(stale)


def log_change_at(
    values: Mapping[date, Decimal],
    stale_dates: frozenset[date],
    obs_date: date,
) -> float | None:
    prior_date = obs_date - timedelta(days=90)
    current = values.get(obs_date)
    prior = values.get(prior_date)
    if (
        current is None
        or prior is None
        or current <= 0
        or prior <= 0
        or obs_date in stale_dates
        or prior_date in stale_dates
    ):
        return None
    change = math.log(float(current / prior))
    if not math.isfinite(change):
        raise ValueError("Part 2 log-change feature is not finite")
    return change


def build_part2_features(
    dataset: Dataset,
    series: SeriesMap,
) -> dict[int, FeaturePair]:
    stale_by_series = {
        key: causal_stale_dates(values) for key, values in series.items()
    }
    features_by_index: dict[int, FeaturePair] = {}
    for row_index, row in enumerate(dataset.rows):
        changes: list[float] = []
        for metric in CHAIN_SERIES[row.chain]:
            key = (row.chain, metric)
            values = series.get(key, {})
            change = log_change_at(
                values,
                stale_by_series.get(key, frozenset()),
                row.obs_date,
            )
            if change is None:
                break
            changes.append(change)
        if len(changes) != len(CHAIN_SERIES[row.chain]):
            continue
        price_features = np.asarray(row.features, dtype=np.float64)
        fundamental_features = np.asarray(changes, dtype=np.float64)
        features_by_index[row_index] = FeaturePair(
            price=price_features,
            with_fundamentals=np.concatenate((price_features, fundamental_features)),
        )
    return features_by_index


def build_fold_plans(
    dataset: Dataset,
    folds: Sequence[Fold],
    features_by_index: Mapping[int, FeaturePair],
) -> tuple[FoldPlan, ...]:
    plans: list[FoldPlan] = []
    eligible = set(features_by_index)
    for chain in CHAIN_SERIES:
        for fold in folds:
            training_indices = tuple(
                index
                for index in fold.train_indices
                if index in eligible and dataset.rows[index].chain == chain
            )
            test_indices = tuple(
                index
                for index in fold.test_indices
                if index in eligible and dataset.rows[index].chain == chain
            )
            training_positives = sum(
                dataset.rows[index].y for index in training_indices
            )
            plans.append(
                FoldPlan(
                    chain=chain,
                    fold_index=fold.index,
                    training_indices=training_indices,
                    training_positives=training_positives,
                    eligible_test_indices=test_indices,
                    evaluated=(
                        len(training_indices) >= MIN_TRAINING_ROWS
                        and training_positives >= MIN_TRAINING_POSITIVES
                    ),
                )
            )
    return tuple(plans)


def paired_fold_features(
    plan: FoldPlan,
    features_by_index: Mapping[int, FeaturePair],
) -> tuple[FloatArray, FloatArray, FloatArray, FloatArray]:
    if not plan.evaluated or not plan.scored_test_indices:
        raise ValueError(
            "paired model features require an evaluated fold with test rows"
        )
    training_price = np.asarray(
        [features_by_index[index].price for index in plan.training_indices],
        dtype=np.float64,
    )
    training_fundamental = np.asarray(
        [features_by_index[index].with_fundamentals for index in plan.training_indices],
        dtype=np.float64,
    )
    test_price = np.asarray(
        [features_by_index[index].price for index in plan.scored_test_indices],
        dtype=np.float64,
    )
    test_fundamental = np.asarray(
        [
            features_by_index[index].with_fundamentals
            for index in plan.scored_test_indices
        ],
        dtype=np.float64,
    )
    return training_price, training_fundamental, test_price, test_fundamental


def calendar_date_ids(
    dates: Sequence[date],
) -> tuple[tuple[date, ...], IntArray]:
    if not dates:
        raise ValueError("calendar date index requires at least one row date")
    first_date = min(dates)
    last_date = max(dates)
    calendar = tuple(
        first_date + timedelta(days=offset)
        for offset in range((last_date - first_date).days + 1)
    )
    date_positions = {obs_date: index for index, obs_date in enumerate(calendar)}
    date_ids = np.asarray(
        [date_positions[obs_date] for obs_date in dates],
        dtype=np.int64,
    )
    return calendar, date_ids


def part2_bootstrap_intervals(
    dates: Sequence[date],
    labels: LabelArray,
    price_probabilities: FloatArray,
    fundamental_probabilities: FloatArray,
) -> dict[int, BootstrapInterval | None]:
    if not dates:
        return {block_length: None for block_length in BLOCK_LENGTHS}
    calendar, date_ids = calendar_date_ids(dates)
    results: dict[int, BootstrapInterval | None] = {}
    for block_length in BLOCK_LENGTHS:
        if len(calendar) < block_length:
            results[block_length] = None
            continue
        samples = moving_block_samples(
            len(calendar),
            block_length,
            resamples=N_BOOTSTRAP,
            seed=BOOTSTRAP_SEED,
        )
        interval = paired_brier_intervals(
            labels,
            date_ids,
            {
                "PF": fundamental_probabilities,
                "P": price_probabilities,
            },
            (("PF", "P"),),
            samples,
            total_alpha=TOTAL_ALPHA,
        )[("PF", "P")]
        results[block_length] = interval
    return results


def chain_succeeds(
    informative: bool,
    price_brier: float | None,
    fundamental_brier: float | None,
    intervals: Mapping[int, BootstrapInterval | None],
) -> bool:
    if not informative or price_brier is None or fundamental_brier is None:
        return False
    if price_brier <= 0:
        return False
    relative_improvement = (price_brier - fundamental_brier) / price_brier
    if relative_improvement < 0.02:
        return False
    for block_length in BLOCK_LENGTHS:
        interval = intervals.get(block_length)
        if interval is None or interval.upper >= 0:
            return False
    return True


def part2_verdict(
    informative_by_chain: Mapping[str, bool],
    success_by_chain: Mapping[str, bool],
) -> str:
    informative_count = sum(informative_by_chain.values())
    if informative_count < 2:
        return "NOT INFORMATIVE"
    if (
        sum(
            success_by_chain.get(chain, False)
            for chain, informative in informative_by_chain.items()
            if informative
        )
        >= 2
    ):
        return "FUNDAMENTALS ADD INFORMATION"
    return "NEGATIVE"


def ensure_part2_outputs_absent(
    markdown_path: Path,
    json_path: Path,
) -> None:
    existing = [path for path in (markdown_path, json_path) if path.exists()]
    if existing:
        paths = ", ".join(str(path) for path in existing)
        raise FileExistsError(
            f"Part 2 run-once outputs already exist; refusing to overwrite: {paths}"
        )


def git_worktree_is_clean(repository_root: Path) -> bool:
    result = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=normal"],
        cwd=repository_root,
        check=True,
        capture_output=True,
        text=True,
    )
    return not result.stdout.strip()


def run_permutation_check(
    dataset: Dataset,
    plans: Sequence[FoldPlan],
    features_by_index: Mapping[int, FeaturePair],
    *,
    seeds: Sequence[int] = PERMUTATION_SEEDS,
) -> PermutationResults:
    eligible_indices = tuple(sorted(features_by_index))
    if not eligible_indices:
        raise ValueError("Part 2 permutation check has no eligible rows")
    original_labels = np.asarray(
        [dataset.rows[index].y for index in eligible_indices],
        dtype=np.int8,
    )
    aucs_by_chain: dict[str, list[float]] = {chain: [] for chain in CHAIN_SERIES}

    for seed in seeds:
        shuffled_labels = np.random.default_rng(seed).permutation(original_labels)
        labels_by_index = {
            index: int(label)
            for index, label in zip(
                eligible_indices,
                shuffled_labels,
                strict=True,
            )
        }
        test_labels_by_chain: dict[str, list[int]] = {
            chain: [] for chain in CHAIN_SERIES
        }
        test_probabilities_by_chain: dict[str, list[float]] = {
            chain: [] for chain in CHAIN_SERIES
        }
        for plan in plans:
            if not plan.evaluated or not plan.scored_test_indices:
                continue
            train_features = np.asarray(
                [
                    features_by_index[index].with_fundamentals
                    for index in plan.training_indices
                ],
                dtype=np.float64,
            )
            train_labels = np.asarray(
                [labels_by_index[index] for index in plan.training_indices],
                dtype=np.int8,
            )
            test_features = np.asarray(
                [
                    features_by_index[index].with_fundamentals
                    for index in plan.scored_test_indices
                ],
                dtype=np.float64,
            )
            prediction = fit_predict_fold(
                "M1",
                train_features,
                train_labels,
                test_features,
            )
            test_labels_by_chain[plan.chain].extend(
                labels_by_index[index] for index in plan.scored_test_indices
            )
            test_probabilities_by_chain[plan.chain].extend(
                float(value) for value in prediction.probabilities
            )

        for chain in CHAIN_SERIES:
            chain_labels = np.asarray(
                test_labels_by_chain[chain],
                dtype=np.int8,
            )
            chain_probabilities = np.asarray(
                test_probabilities_by_chain[chain],
                dtype=np.float64,
            )
            if not len(chain_labels) or np.unique(chain_labels).size != 2:
                raise ValueError(
                    f"permuted-label AUC is undefined for chain={chain}, seed={seed}"
                )
            aucs_by_chain[chain].append(
                float(roc_auc_score(chain_labels, chain_probabilities))
            )

    means = {
        chain: float(np.mean(values)) if values else math.nan
        for chain, values in aucs_by_chain.items()
    }
    passed: dict[str, bool | None] = {
        chain: 0.45 <= means[chain] <= 0.55 for chain in ("btc", "eth")
    }
    for chain in ("sol", "bnb"):
        passed[chain] = None
    return PermutationResults(
        aucs_by_chain={chain: tuple(values) for chain, values in aucs_by_chain.items()},
        means_by_chain=means,
        passed_by_chain=passed,
    )


def synthetic_leaky_canary_auc() -> float:
    labels = np.tile(np.asarray([0, 1], dtype=np.int8), 100)
    feature_values = labels.astype(np.float64).reshape(-1, 1)
    split = 160
    prediction = fit_predict_fold(
        "M1",
        feature_values[:split],
        labels[:split],
        feature_values[split:],
    )
    return float(roc_auc_score(labels[split:], prediction.probabilities))


def run_part2_analysis(
    dataset: Dataset,
    folds: Sequence[Fold],
    features_by_index: Mapping[int, FeaturePair],
    b1_probabilities: FloatArray,
) -> dict[str, Any]:
    plans = build_fold_plans(dataset, folds, features_by_index)
    results_by_chain: dict[str, Any] = {}
    informative_by_chain: dict[str, bool] = {}
    success_by_chain: dict[str, bool] = {}

    for chain in CHAIN_SERIES:
        chain_plans = [plan for plan in plans if plan.chain == chain]
        price_predictions: dict[int, float] = {}
        fundamental_predictions: dict[int, float] = {}
        fold_results: list[dict[str, Any]] = []
        convergence_warnings = {"P": 0, "PF": 0}
        single_class_folds: list[int] = []

        for plan in chain_plans:
            fold_result: dict[str, Any] = {
                "fold": plan.fold_index,
                "training_rows": len(plan.training_indices),
                "training_positives": plan.training_positives,
                "evaluated": plan.evaluated,
                "eligible_test_rows": len(plan.scored_test_indices),
                "eligible_test_positives": sum(
                    dataset.rows[index].y for index in plan.scored_test_indices
                ),
            }
            if plan.evaluated and plan.scored_test_indices:
                train_labels = np.asarray(
                    [dataset.rows[index].y for index in plan.training_indices],
                    dtype=np.int8,
                )
                (
                    train_price,
                    train_fundamental,
                    test_price,
                    test_fundamental,
                ) = paired_fold_features(plan, features_by_index)
                price_fit = fit_predict_fold(
                    "M1",
                    train_price,
                    train_labels,
                    test_price,
                )
                fundamental_fit = fit_predict_fold(
                    "M1",
                    train_fundamental,
                    train_labels,
                    test_fundamental,
                )
                if len(price_fit.probabilities) != len(fundamental_fit.probabilities):
                    raise RuntimeError("P and PF predictions are not row-aligned")
                for index, price_probability, fundamental_probability in zip(
                    plan.scored_test_indices,
                    price_fit.probabilities,
                    fundamental_fit.probabilities,
                    strict=True,
                ):
                    if index in price_predictions or index in fundamental_predictions:
                        raise RuntimeError("Part 2 test folds contain duplicate rows")
                    price_predictions[index] = float(price_probability)
                    fundamental_predictions[index] = float(fundamental_probability)
                convergence_warnings["P"] += price_fit.convergence_warnings
                convergence_warnings["PF"] += fundamental_fit.convergence_warnings
                if price_fit.used_single_class_fallback:
                    single_class_folds.append(plan.fold_index)
                fold_result["convergence_warnings_P"] = price_fit.convergence_warnings
                fold_result["convergence_warnings_PF"] = (
                    fundamental_fit.convergence_warnings
                )
                fold_result["single_class_fallback"] = (
                    price_fit.used_single_class_fallback
                )
            fold_results.append(fold_result)

        test_indices = tuple(sorted(price_predictions))
        if test_indices != tuple(sorted(fundamental_predictions)):
            raise RuntimeError("P and PF did not use identical evaluated test rows")
        labels = np.asarray(
            [dataset.rows[index].y for index in test_indices],
            dtype=np.int8,
        )
        price_values = np.asarray(
            [price_predictions[index] for index in test_indices],
            dtype=np.float64,
        )
        fundamental_values = np.asarray(
            [fundamental_predictions[index] for index in test_indices],
            dtype=np.float64,
        )
        b1_values = np.asarray(
            [b1_probabilities[index] for index in test_indices],
            dtype=np.float64,
        )
        if test_indices and (
            not np.all(np.isfinite(price_values))
            or not np.all(np.isfinite(fundamental_values))
            or not np.all(np.isfinite(b1_values))
        ):
            raise ValueError("Part 2 evaluated probabilities must be finite")
        price_brier = (
            float(np.mean((price_values - labels) ** 2)) if test_indices else None
        )
        fundamental_brier = (
            float(np.mean((fundamental_values - labels) ** 2)) if test_indices else None
        )
        b1_brier = float(np.mean((b1_values - labels) ** 2)) if test_indices else None
        test_dates = [dataset.rows[index].obs_date for index in test_indices]
        intervals = part2_bootstrap_intervals(
            test_dates,
            labels,
            price_values,
            fundamental_values,
        )
        positives = int(np.sum(labels))
        informative = positives >= MIN_TEST_POSITIVES
        success = chain_succeeds(
            informative,
            price_brier,
            fundamental_brier,
            intervals,
        )
        relative_improvement = (
            (price_brier - fundamental_brier) / price_brier
            if price_brier is not None
            and fundamental_brier is not None
            and price_brier > 0
            else None
        )
        informative_by_chain[chain] = informative
        success_by_chain[chain] = success
        results_by_chain[chain] = {
            "evaluated_folds": sum(plan.evaluated for plan in chain_plans),
            "rows": len(test_indices),
            "positives": positives,
            "informative": informative,
            "brier": {
                "P": price_brier,
                "PF": fundamental_brier,
                "B1": b1_brier,
            },
            "brier_difference_PF_minus_P": (
                fundamental_brier - price_brier
                if fundamental_brier is not None and price_brier is not None
                else None
            ),
            "pf_brier_below_b1": (
                fundamental_brier < b1_brier
                if fundamental_brier is not None and b1_brier is not None
                else None
            ),
            "relative_improvement": relative_improvement,
            "bootstrap": {
                str(block_length): (
                    {
                        "lower": interval.lower,
                        "upper": interval.upper,
                        "mean_difference": interval.mean_difference,
                        "resamples": interval.resamples,
                    }
                    if (interval := intervals[block_length]) is not None
                    else "not computable"
                )
                for block_length in BLOCK_LENGTHS
            },
            "success": success,
            "convergence_warnings": convergence_warnings,
            "single_class_folds": single_class_folds,
            "folds": fold_results,
        }

    return {
        "verdict": part2_verdict(informative_by_chain, success_by_chain),
        "chains": results_by_chain,
    }


def render_part2_markdown(results: Mapping[str, Any]) -> str:
    lines = [
        f"# {results['verdict']}",
        "",
        "Pre-registered; run once; reported unedited.",
        "",
        "## Per-chain results",
        "",
        "| Chain | Rows | Positives | Informative | P Brier | PF Brier | "
        "d=PF-P | B1 Brier (descriptive) | PF below B1 | "
        "Relative improvement | L=30 interval | L=60 interval | Success |",
        "|---|---:|---:|---|---:|---:|---:|---:|---|---:|---|---|---|",
    ]
    for chain, result in results["chains"].items():
        bootstrap = result["bootstrap"]
        interval_30 = bootstrap["30"]
        interval_60 = bootstrap["60"]
        rendered_30 = (
            f"[{interval_30['lower']}, {interval_30['upper']}]"
            if isinstance(interval_30, dict)
            else "not computable"
        )
        rendered_60 = (
            f"[{interval_60['lower']}, {interval_60['upper']}]"
            if isinstance(interval_60, dict)
            else "not computable"
        )
        lines.append(
            f"| {chain.upper()} | {result['rows']} | {result['positives']} | "
            f"{str(result['informative']).lower()} | "
            f"{result['brier']['P']} | {result['brier']['PF']} | "
            f"{result['brier_difference_PF_minus_P']} | "
            f"{result['brier']['B1']} | "
            f"{str(result['pf_brier_below_b1']).lower()} | "
            f"{result['relative_improvement']} | {rendered_30} | {rendered_60} | "
            f"{str(result['success']).lower()} |"
        )
    lines.extend(["", "## Fold and convergence diagnostics", ""])
    lines.append(
        "| Chain | Evaluated folds | P convergence warnings | "
        "PF convergence warnings | Single-class fallback folds |"
    )
    lines.append("|---|---:|---:|---:|---|")
    for chain, result in results["chains"].items():
        warnings_by_model = result["convergence_warnings"]
        fallback_folds = (
            ", ".join(str(fold) for fold in result["single_class_folds"]) or "none"
        )
        lines.append(
            f"| {chain.upper()} | {result['evaluated_folds']} | "
            f"{warnings_by_model['P']} | {warnings_by_model['PF']} | "
            f"{fallback_folds} |"
        )
    lines.extend(["", "No per-row predictions are included.", ""])
    return "\n".join(lines)
