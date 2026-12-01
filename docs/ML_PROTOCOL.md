# Historical Volatility-Risk Study Protocol

**Pre-registered before any model code or result exists.**

Protocol date: 2026-11-26 (UTC)  
Protocol revision: 1  
The commit that introduces this file is the protocol commit. Later results must
cite that commit hash; it is intentionally not embedded here.

## 0. Header and revision note

This protocol was revised after an external LLM review. That review is
UNVERIFIED: the reviewer had no repository access, and an LLM review is not an
expert review. Adopted changes: a HAR-style baseline; comparators fixed in
advance; synchronized block bootstrap with a 60-day sensitivity run;
calibration slope and intercept; ECE moved to the live-card gate; explicit
label maturity; and Part 2 pre-registered.

## 1. Purpose

A small educational scikit-learn study of historical volatility risk. This is
not a price or direction forecast and is not advice. A NEGATIVE result is a
valid outcome and will be published.

## 2. Label

Let `r(d) = ln(close(d) / close(d-1))`.

- `RV30(s)` is the sample standard deviation (`ddof=1`) of returns on days
  `s-29..s`, multiplied by `sqrt(365)`.
- `RV30_fwd(t)` is the same statistic over days `t+1..t+30`.
- `Q80(t)` is the Hyndman-Fan type 7 80th percentile of
  `{RV30(s) : s <= t}`. It uses only windows ending on or before `t`; each
  `RV30(s)` is observable at `s`. The window expands and requires at least 365
  valid values.
- `y(t) = 1` if `RV30_fwd(t) > Q80(t)`, otherwise `y(t) = 0`.
- Any window containing a missing close is invalid. No filling or
  interpolation is used. Only complete UTC days are used.
- `y(t)` is known only at `t+30`; section 6 handles maturity with purging.

## 3. Part 1 features

Past-only, scale-free features: `RV30`, `RV90`, `RV30/RV90`, `ret_30d`,
`ret_90d`, `drawdown_365d`, `price_vs_sma200`, and `volume_ratio_30_365`, plus
the point-in-time expanding percentile rank of each feature.

The ML module recomputes these from daily closes and volume, independently of
the stored features. Appendix A records stored-feature differences.

- `RV90` uses the `RV30` definition with a 90-day return window.
- `ret_k = ln(close(t)/close(t-k))`, for `k = 30, 90`.
- `drawdown_365d = close(t) / max(close over t-364..t) - 1`.
- `price_vs_sma200 = close(t) / mean(close over t-199..t) - 1`.
- `volume_ratio_30_365 = mean(volume over t-29..t) / mean(volume over
  t-364..t)`.
- The expanding percentile rank of feature `f` at `t` is the fraction of
  `{f(s): s <= t}` that is `<= f(t)`. It requires at least 365 values;
  otherwise the row is ineligible.

No Health Score, regime, or on-chain feature is used in Part 1: these are
derived from price or other stored measurements and could create circularity.
Standardization uses training-fold statistics only. A row is ineligible if
any required feature value cannot be computed.

## 4. Baselines

Comparators are fixed in advance.

- **B0 — base rate:** training-fold frequency of `y`.
- **B1 — persistence:** training-fold frequency of `y` conditional on
  `[RV30(t) > Q80(t)]`.
- **B2 — stored `vol_state` lookup:** training-fold frequency of `y`
  conditional on the stored `vol_state` category; retained only if Appendix A
  shows `vol_state` is CAUSAL, otherwise it is dropped and the reason is
  recorded.
- **B3 — HAR-style:** OLS of `ln(RV30_fwd)` on `[1, ln(RV7), ln(RV30),
  ln(RV90)]`, fitted on the training fold. `RV7` uses the same statistic over
  a 7-day window. Let `sigma` be residual standard deviation on the training
  fold. Then
  `P(y=1) = 1 - Phi((ln Q80(t) - prediction) / sigma)`, with `Phi` computed
  using `math.erf`. This adapts HAR-RV to daily data; it is not the original
  specification.

## 5. Models

`random_state=12345` everywhere. No hyperparameter tuning and no calibration
step.

- **M1:** `LogisticRegression` (L2, `C=1.0`, `max_iter=1000`).
- **M2:** `HistGradientBoostingClassifier` (`max_depth=3`,
  `learning_rate=0.05`, `max_iter=200`, `early_stopping=False`).
- **M3:** `MLPClassifier` (`hidden_layer_sizes=(16,)`, `alpha=0.01`,
  `max_iter=500`, `early_stopping=False`). Exploratory, lowest priority.

## 6. Protocol

Pool the four chains. Use calendar-date folds with an expanding training
window, an initial training period of at least 730 days, and 90-day test
blocks. Purge training rows whose `t > test_start - 31 days`, because labels
look 30 days ahead. Within each fold, all models and comparators use identical
eligible rows.

## 7. Metrics

Brier score is primary. Also report log loss, AUC, a reliability table with
10 equal-count bins and ECE, and calibration slope and intercept from
unpenalized logistic regression of `y` on `logit(p)`, with `p` clipped to
`[1e-6, 1-1e-6]`.

Report pooled metrics, each chain, the macro-average across chains, both
chronological halves, and calendar years (supplementary only).

## 8. Uncertainty

Use moving-block bootstrap over calendar dates, synchronized across chains
(the same date blocks apply to every chain). Use block length 30 days as
primary and 60 days for sensitivity; 2,000 resamples and seed 12345. Compute
paired differences against each comparator. Use Bonferroni-adjusted intervals
at level `1 - 0.05/3`.

## 9. Success criteria

- **Tier A**, assessed against each comparator in `{B1, B3, and B2 if kept}`:
  (i) the upper bound of the pooled paired Brier-difference confidence
  interval is below zero at both block lengths; (ii) pooled relative Brier
  improvement is at least 2%; (iii) Brier score is lower in at least 3 of 4
  chains; and (iv) Brier score is lower in both chronological halves.
- **Tier B**, M1 only and required for any live card: Tier A plus calibration
  slope in `[0.8, 1.2]` and ECE at most `0.05`.
- Otherwise the result is **NEGATIVE**. M2 and M3 appear on the Lab page only
  and cannot trigger a live card.

## 10. Informativeness

If the pooled test set has fewer than 100 positive labels, or any chain's test
set has fewer than 20, label the result **NOT INFORMATIVE**.

## 11. Leakage controls

All controls must pass before any result is produced:

1. A unit test shows features, `RV30`, and `Q80` at `t` are unchanged when data
   after `t` is altered.
2. A unit test confirms every `RV30(s)` used in `Q80(t)` has `s <= t`.
3. A label-permutation run has AUC approximately 0.5.
4. A leaky canary using `RV30_fwd` as a feature has near-perfect AUC.

## 12. Reproducibility

Provide one CLI command against the local database and fixed seeds. Output
records a dataset hash and the protocol commit hash. Do not commit raw prices.
Publish all results on the Lab page, whatever the outcome. Any change is a
dated amendment written before another run.

## 13. Storage and exposure

This is future work and applies only if the live-card gate is met. Use `float`
only inside the training module; store values as Decimal strings. Store M1 as
JSON (coefficients, intercept, feature names, standardization statistics,
data hash, and protocol commit hash); do not use pickle.

Required wording: “experimental historical volatility-risk estimate, not a
forecast”. An optional read-only agent tool `get_risk_model_estimate` may be
added only if the live card is approved, and must follow the same
number-grounding rules.

## 14. Dependencies

Add scikit-learn and numpy to an optional research dependency group, not the
default runtime install.

## 15. Limitations

Overlapping labels reduce effective sample size to about `n/30`; chains are
correlated; there is one historical path; hyperparameters are fixed; the HAR
baseline is an adaptation; thresholds are a priori; and results use one data
snapshot at course scale. An LLM review is not an expert review.

Expectation (a guess, not a result): volatility clusters, so persistence may
be strong and the models may add little.

## 16. Part 2 — planned after Part 1

Question: “Do fundamental metrics add information about volatility risk
beyond price features?”

- Use the same label, walk-forward folds, purge, and fixed M1 (M2 exploratory).
- Compare feature set **P**, the Part 1 price-only features, with **PF**, P
  plus the 90-day log change of each available fundamental series:
  `active_addresses`, `tx_count`, `tvl_usd`, `stablecoin_supply_usd`,
  `dex_volume_usd`, and `hashrate`.
- Per-chain availability: BTC `active_addresses`, `tx_count`, `hashrate`;
  ETH `active_addresses`, `tx_count`, `tvl_usd`, `stablecoin_supply_usd`,
  `dex_volume_usd`; SOL and BNB `tvl_usd`, `stablecoin_supply_usd`,
  `dex_volume_usd`, as stored and subject to Appendix A verification.
- A log change is undefined if either value is `<= 0`; exclude that row. Run
  per chain on identical rows for P and PF, with no imputation and no
  forward-fill.
- A fundamental value is usable at `t` only if its complete UTC day is
  `<= t`. Vintage/revision risk and unverified DEX-volume units are
  limitations.
- Per-chain success requires the Bonferroni-adjusted `(1 - 0.05/4)`
  block-bootstrap confidence-interval upper bound for paired Brier difference
  `(PF - P)` to be below zero at both block lengths, and relative improvement
  to be at least 2%.
- Claim “fundamentals add information” only if at least 2 of 4 chains succeed;
  otherwise report **NEGATIVE** or **INCONCLUSIVE**. Sections 10 and 11 apply.
  Wording is limited to statistical information about volatility risk; no
  trading claim.

## Appendix A: Verified facts at protocol time

Checked 2026-11-26 UTC from the codebase and local PostgreSQL using
SELECT-only queries. Observation dates below are database `obs_date` values.
No data was changed.

### A(a). Stored daily feature computation

The implementation is in `backend/app/analytics/features.py`, principally
`compute_series_features`, `_append_price_features`, `_append_volume_features`,
`_input_window`, `_median_window`, and `_required_coverage`.
For every feature date, the routine processes points dated up to that date;
the per-date 30-consecutive-nonzero effective-start gate is also advanced
point-in-time. It does not use later observations to calculate that date.

| Stored feature | Lookback and day-t inclusion | Stored calculation and missing-data rule | Causal |
|---|---|---|---|
| `realized_vol_30d` | 30 one-day log returns dated `t-29..t`; includes return day `t` and uses close pairs spanning `t-30..t` | Sample standard deviation, `ddof=1`, annualized by `sqrt(365)`; needs at least 27 of 30 returns (90%); no filling | Yes |
| `realized_vol_90d` | 90 one-day log returns dated `t-89..t`; includes `t`, spanning closes `t-90..t` | Sample standard deviation, `ddof=1`, annualized by `sqrt(365)`; needs at least 81 of 90 returns (90%); no filling | Yes |
| `ret_30d` | Endpoint closes `t-30` and `t`; both endpoints are used | Simple return `close(t)/close(t-30)-1`; intermediate closes are not required | Yes |
| `ret_90d` | Endpoint closes `t-90` and `t`; both endpoints are used | Simple return `close(t)/close(t-90)-1`; intermediate closes are not required | Yes |
| `drawdown_365d` | 365 closes `t-364..t`, inclusive of `t` | `close(t)/max(available closes)-1`; at least 329 of 365 closes (90%); no filling | Yes |
| `price_vs_sma200` | 200 closes `t-199..t`, inclusive of `t` | `close(t)/arithmetic mean(available closes)-1`; at least 180 of 200 closes (90%); no filling | Yes |
| `volume_ratio_30_365` | Both quote-volume windows include `t`: 30 days `t-29..t` and 365 days `t-364..t` | Median of available 30-day values divided by median of available 365-day values; the 30-day window needs at least 24 observations, and the 365-day window at least 329; denominator must be positive | Yes |

For comparison, this protocol recomputes features using its stated windows and
requires complete windows. The stored `ret_30d` and `ret_90d` are simple
returns, while Part 1 uses log returns. The stored volume ratio uses medians;
Part 1 specifies means. Stored realized-volatility features allow 90%
coverage, while the registered label and ML features invalidate a window
containing any missing close. `RV7` is not a stored feature and is recomputed
for B3. Stored calculations use Decimal arithmetic and quantize feature
values to 12 decimal places.

Daily volume is stored in `observations` with metric key `volume_usd`, source
`binance`, and one date-keyed row per chain/day. The Binance kline provider
reads quote volume (`row[7]`) and converts the candle open timestamp to a UTC
date; its quote currency is USDT, so `volume_usd` is a USD proxy, not a
separately verified USD-denominated volume. The source table also records
`fetched_at`; it is not a historical data-vintage record.

### A(b). Stored `vol_state` causality

**CAUSAL.** `backend/app/analytics/scoring.py`,
`point_in_time_percentiles`, orders realized-volatility records by date and
adds only records with `as_of_date <= t`; it then removes records older than
the rolling 1,095-calendar-day window ending at `t`. At least 365 observations
are required. The current value is ranked against this point-in-time window
using a midrank for ties. `compute_analytics` supplies this rank for
`realized_vol_90d`, and `_regime_values` maps ranks `>= 80` to high,
`<= 20` to low, and other ranks to normal. These are rolling point-in-time
percentile ranks, not thresholds fitted on the full sample. `vol_state` is
therefore eligible for B2 under the pre-registered rule.

### A(c). Daily close coverage

The query counted stored `price_close_usd` / `binance` observations and checked
every calendar date between each chain's first and last close. The ingestion
provider converts Binance daily candle open times to UTC dates. These are
complete, gap-free UTC date sequences in this database snapshot.

| Chain | First date | Last date | Rows | Calendar gaps |
|---|---|---|---:|---:|
| BTC | 2017-08-17 | 2026-11-19 | 3,382 | 0 |
| ETH | 2017-08-17 | 2026-11-19 | 3,382 | 0 |
| SOL | 2020-08-11 | 2026-11-19 | 2,292 | 0 |
| BNB | 2017-11-06 | 2026-11-19 | 3,301 | 0 |

### A(d). Fundamental and other stored observation series

Each row gives the exact database metric key, source, first and last
`obs_date`, row count, and calendar-gap count within that series' own date
range. For gap counts of 10 or fewer, the missing dates are listed. Metric
keys, units, and daily frequency were also read from `metric_definitions`.
`market_cap_usd` appears from two sources where shown. Database-declared units
are daily: `active_addresses` (addresses), `tx_count` (transactions),
`hashrate` (H/s), and the `_usd` keys (USD). These declarations do not
independently verify provider-specific semantics; DEX-volume units are
UNVERIFIED. The `validators` key is defined but has no observation rows for
these four chains. No other observation series were found for these chains
beyond the rows listed here, their `price_close_usd`, and their `volume_usd`.

| Chain | Metric key | Source | First date | Last date | Rows | Gaps and dates when <=10 |
|---|---|---|---|---|---:|---|
| BTC | `active_addresses` | `coin_metrics` | 2017-01-01 | 2026-11-19 | 3,610 | 0 |
| BTC | `dex_volume_usd` | `defillama` | 2017-01-01 | 2026-11-19 | 3,610 | 0; unit semantics UNVERIFIED |
| BTC | `fees_usd` | `blockchain_info` | 2017-08-17 | 2026-11-18 | 3,378 | 3: 2025-11-13, 2025-11-14, 2025-11-15 |
| BTC | `hashrate` | `blockchain_info` | 2017-01-01 | 2026-11-18 | 3,606 | 3: 2025-11-13, 2025-11-14, 2025-11-15 |
| BTC | `market_cap_usd` | `coin_metrics` | 2017-01-01 | 2026-11-19 | 3,610 | 0 |
| BTC | `market_cap_usd` | `coingecko` | 2026-11-18 | 2026-11-19 | 2 | 0 |
| BTC | `protocol_fees_usd` | `defillama` | 2021-04-12 | 2026-11-19 | 1,954 | 94 |
| BTC | `tx_count` | `coin_metrics` | 2017-01-01 | 2026-11-19 | 3,610 | 0 |
| ETH | `active_addresses` | `coin_metrics` | 2017-01-01 | 2026-11-19 | 3,610 | 0 |
| ETH | `dex_volume_usd` | `defillama` | 2018-11-02 | 2026-11-19 | 2,940 | 0; unit semantics UNVERIFIED |
| ETH | `market_cap_usd` | `coin_metrics` | 2017-01-01 | 2026-11-19 | 3,610 | 0 |
| ETH | `market_cap_usd` | `coingecko` | 2026-11-18 | 2026-11-19 | 2 | 0 |
| ETH | `protocol_fees_usd` | `defillama` | 2018-03-26 | 2026-11-19 | 3,155 | 6: 2018-04-27, 2018-05-18, 2018-06-11, 2018-07-04, 2018-07-06, 2018-07-07 |
| ETH | `stablecoin_supply_usd` | `defillama` | 2017-11-29 | 2026-11-19 | 3,278 | 0 |
| ETH | `tvl_usd` | `defillama` | 2017-09-27 | 2026-11-19 | 3,341 | 0 |
| ETH | `tx_count` | `coin_metrics` | 2017-01-01 | 2026-11-19 | 3,610 | 0 |
| SOL | `dex_volume_usd` | `defillama` | 2021-10-02 | 2026-11-19 | 1,872 | 3: 2021-10-03, 2021-10-04, 2021-12-09; unit semantics UNVERIFIED |
| SOL | `market_cap_usd` | `coingecko` | 2026-11-18 | 2026-11-19 | 2 | 0 |
| SOL | `protocol_fees_usd` | `defillama` | 2022-02-14 | 2026-11-19 | 1,740 | 0 |
| SOL | `stablecoin_supply_usd` | `defillama` | 2021-09-10 | 2026-11-19 | 1,654 | 243 |
| SOL | `tvl_usd` | `defillama` | 2021-03-17 | 2026-11-19 | 2,074 | 0 |
| BNB | `dex_volume_usd` | `defillama` | 2020-09-19 | 2026-11-19 | 2,253 | 0; unit semantics UNVERIFIED |
| BNB | `market_cap_usd` | `coingecko` | 2026-11-18 | 2026-11-19 | 2 | 0 |
| BNB | `protocol_fees_usd` | `defillama` | 2021-02-17 | 2026-11-19 | 2,102 | 0 |
| BNB | `stablecoin_supply_usd` | `defillama` | 2020-08-29 | 2026-11-19 | 2,223 | 51 |
| BNB | `tvl_usd` | `defillama` | 2020-10-30 | 2026-11-19 | 2,212 | 0 |

The Part 2 feature availability stated in section 16 is confirmed by stored
rows: BTC has active addresses, transaction count, and hashrate; ETH has
active addresses, transaction count, TVL, stablecoin supply, and DEX volume;
SOL and BNB have TVL, stablecoin supply, and DEX volume. Additional stored
series are listed above; market capitalization, protocol fees, and BTC DEX
volume are not in the Part 2 feature set. `dex_volume_usd` unit semantics
remain UNVERIFIED.

### Approximate eligible row counts

These are approximate Part 1 row counts after the full feature and label
eligibility rules, not a training/test count. Daily close and volume rows are
gap-free. The earliest full-window feature (`drawdown_365d` and the
365-day volume ratio) begins at close index 364; its expanding rank first has
365 values at index 728. Future label maturity removes the final 30 origins.
Thus the rough count is daily close rows minus 758:

| Chain | Approximate eligible rows |
|---|---:|
| BTC | 2,624 |
| ETH | 2,624 |
| SOL | 1,534 |
| BNB | 2,543 |

This count assumes all price/volume feature values are computable; exact
eligibility and the number of positive labels remain UNVERIFIED until the
registered dataset construction is implemented. Each chain has more than
1,500 approximate eligible rows, so the inventory does not make the fixed
walk-forward design impossible. Final informativeness under section 10
remains an empirical, UNVERIFIED outcome.

## Amendment A1 (dated 2026-11-26, written before any result)

1. **Data cutoff:** `DATA_CUTOFF = 2026-11-19`, the last complete UTC close in
   the local database at protocol time. Ignore observations dated after the
   cutoff. An origin `t` is eligible only when `t+30 <= DATA_CUTOFF`.
2. **Eligibility:** All models and comparators use identical rows. At origin
   `t`, every feature, `RV7`, `RV30`, `Q80`, and `RV30_fwd` must be
   computable with no missing close inside any required window. Each expanding
   feature percentile rank needs at least 365 values; `Q80` needs at least 365
   `RV30` values. Required logs must be defined (`RV7`, `RV30`, and `RV90`
   positive; volume mean positive). Otherwise the row is ineligible. The 16
   model features are `RV30`, `RV90`, `RV30/RV90`, `ret_30d`, `ret_90d`,
   `drawdown_365d`, `price_vs_sma200`, and `volume_ratio_30_365`, plus the
   expanding percentile rank of each of those eight. `RV7` and log values are
   inputs to B3 only.
3. **Fold schedule:** `first_eligible_date` is the earliest eligible origin
   across all chains. `test_start_k = first_eligible_date + 730 days + 90*k
   days`, for `k = 0, 1, 2, ...`. Test block `k` contains pooled origins
   `test_start_k <= t < test_start_k + 90 days`; include a final partial
   block shorter than 90 days. Training rows for fold `k` are all eligible
   origins from all chains with `t <= test_start_k - 31 days`. A chain with
   no eligible rows in a block is absent from that block.
4. **Leakage-check tolerances:** These are pre-set sanity thresholds, not
   performance claims. For (c), run 20 permutations of `y` using seeds
   `12345..12364`, each shuffling `y` over all eligible rows; use fixed M1,
   the same folds, and pooled test AUC per permutation. PASS when the mean of
   the 20 AUCs is in `[0.45, 0.55]`. For (d), add the single canary feature
   `ln(RV30_fwd/Q80)`; PASS when pooled test AUC is at least `0.99`. Failure
   of (c) or (d) means STOP and investigate a genuine bug; do not tune.
5. **Purge test (e):** For every fold, every training row must satisfy
   `t + 30 days < test_start`.
6. **Dataset hash:** SHA-256 over rows sorted by `(chain, date)`. Serialize
   each row as `"chain|date|y|"` plus all model features, `RV7`, `RV30`,
   `Q80`, and `RV30_fwd` in a fixed order, each float formatted with
   `format(x, ".12e")`. Prepend the cutoff date. Do not hash model output.
7. Until all leakage checks (a)-(e) are green, no model is fit on true labels.

## Amendment A2 (dated 2026-11-26, written before any result)

This amendment supersedes the original section 10 informativeness rule, Tier A
criterion (iii) in section 9, and the Part 2 chain-count rule in section 16.
It is based only on label counts; no model performance has been seen.

1. **Motivation and observed counts:** The 11G-2 `build-dataset` output gives
   the following eligible row and positive-label counts:

   | Chain | Eligible rows | Positive labels |
   |---|---:|---:|
   | BTC | 2,624 | 164 |
   | ETH | 2,624 | 173 |
   | SOL | 1,534 | 42 |
   | BNB | 2,543 | 164 |
   | Pooled | 9,325 | 543 |

   Summed over the union of all test blocks, the counts are:

   | Chain | Test rows | Test positives |
   |---|---:|---:|
   | BTC | 1,894 | 38 |
   | ETH | 1,894 | 58 |
   | SOL | 1,534 | 42 |
   | BNB | 1,894 | 0 |
   | Pooled | 7,216 | 138 |

   All 164 BNB positive labels are dated 2020-02-11 through 2021-05-30,
   before the first test block starts on 2021-08-14; they fall in the
   training-only initial period. Thus BNB has no positives in the test union.
2. **Amended informativeness rule:** Evaluate informativeness on the union of
   all test blocks, not separately per fold; per-fold counts are descriptive.
   (i) If the pooled test union has fewer than 100 positive labels, the whole
   result is **NOT INFORMATIVE**. (ii) A chain with fewer than 20 positive
   labels over that union is labelled **chain not informative**. Its results
   are still reported descriptively, including Brier score, and its rows
   remain in pooled evaluation; it is excluded from Tier A criterion (iii),
   the per-chain macro-average, and the Part 2 chain count. (iii) If fewer
   than 2 chains are informative, the whole result is **NOT INFORMATIVE**.
3. **Tier A criterion (iii):** Replace “Brier score is lower in at least 3 of
   4 chains” with “Brier score is lower in at least
   `ceil(0.75 * n_inf)` of the `n_inf` informative chains.” With 4 informative
   chains this requires 3; with 3 it requires all 3.
4. **Part 2:** A chain counts toward “at least 2 of 4 chains succeed” only if
   it is informative on Part 2's own identical P/PF test rows. Apply the same
   100 pooled-positive and 20 per-chain-positive rules to those rows; fewer
   than 2 informative chains makes the whole Part 2 result **NOT INFORMATIVE**.
5. Labels, features, folds, models, hyperparameters, metrics, bootstrap
   settings, and all other thresholds are unchanged.
6. **Limitation (hypothesis, unverified):** The measured positive rate is
   543/9,325 (5.82%) overall and 138/7,216 (1.91%) over the test union, far
   below the nominal 20%. The expanding Q80 is anchored by the very high
   volatility of 2017-2021; whether that explains the lower rates is a
   hypothesis and remains unverified.

## Amendment A3 (dated 2026-11-26, written before any result)

This amendment clarifies implementation of Study 1. Labels, features, folds,
models, hyperparameters, metrics, success criteria, and thresholds are
unchanged, except for the explicit smoothing rule in item 5.

1. **Evaluation set:** Concatenate predictions from all 22 folds. Compute all
   metrics on the union of test blocks, using the same eligible rows for every
   model and comparator.
2. **Training per fold:** Use all training rows pooled over chains, applying
   the A1 purge rule. Fit `StandardScaler` on the training fold only and apply
   it to the 16 features for M1, M2, and M3. Clip probabilities to
   `[1e-6, 1-1e-6]` before log loss and logit. Use no class weights.
3. **Metrics:** Report Brier score, log loss, AUC (`sklearn.metrics.roc_auc_score`),
   a reliability table with 10 equal-count bins, ECE, and calibration slope
   and intercept. Sort probabilities with a stable `argsort`, split their
   indices using `numpy.array_split`, and compute
   `ECE = sum_b (n_b/n) * |mean(p_b) - mean(y_b)|`. Report AUC as `n/a` if
   the evaluated set has one class. Fit calibration slope and intercept using
   unpenalized `LogisticRegression(penalty=None, max_iter=1000)` of `y` on
   `logit(p)`; report them as undefined if `p` is constant or the fit fails.
   Report pooled metrics; each chain (BTC, ETH, SOL, BNB, with BNB descriptive
   only); the macro-average over informative chains only; both chronological
   halves; and each calendar year as supplementary descriptive output.
4. **Chronological halves:** Let `midpoint = first_test_start +
   floor((last_test_end_exclusive - first_test_start)/2)` days. The first half
   contains test origins `t < midpoint`; the second contains origins `t >=
   midpoint`.
5. **Smoothing (the only substantive clarification):** B0, B1, and B2 use
   the Laplace-smoothed training frequency `(k+1)/(n+2)` per cell, so
   probabilities are never 0 or 1. An empty cell falls back to the smoothed
   overall training rate. If a training fold contains a single class, M1, M2,
   and M3 output the smoothed overall training rate for every test row in that
   fold and do not attempt a fit. Report the number of such folds per model.
6. **Baselines:** B1's cell is the indicator
   `[RV30(t) > Q80(t)]`. B2's cell is the stored `vol_state` for `(chain, date
   t)` from the `regimes` table, read SELECT-only; a missing stored value for
   an eligible row is category `missing`, and its count is reported. For B3,
   fit OLS on the pooled training fold:
   `ln(RV30_fwd) ~ [1, ln(RV7), ln(RV30), ln(RV90)]`. Set
   `sigma = sqrt(sum(residual^2)/(n-4))` and
   `P = 1 - Phi((ln Q80(t) - prediction)/sigma)`, with `Phi` computed using
   `math.erf`.
7. **Bootstrap:** Order unique test-origin calendar dates chronologically
   (`n_dates`). For each `L` in `{30, 60}`, draw `ceil(n_dates/L)` overlapping,
   non-circular block starts uniformly from `0..n_dates-L`, concatenate the
   blocks, and truncate to `n_dates`. Use the same resampled dates for every
   chain and model. A resampled pooled Brier score is the sum over resampled
   dates of squared errors for all rows on each date divided by the number of
   rows on those dates. A paired difference is `Brier(model) -
   Brier(comparator)` on the same resample (ratio of sums). Use 2,000
   resamples and recreate `numpy.default_rng(12345)` for each block length.
   Report the two-sided percentile interval with total `alpha = 0.05/3`
   (quantiles `alpha/2` and `1-alpha/2`), the Bonferroni reading of section 8.
8. **Informativeness:** Apply A2 first: at least 100 pooled test positives,
   at least 2 informative chains, and a chain is informative at 20 or more
   test positives. If unmet, the verdict is **NOT INFORMATIVE**; still report
   all numbers.
9. **Verdict:** Evaluate Tier A for every model (M1, M2, M3) against each
   comparator (B1, B2, B3; B2 is kept because Appendix A found `vol_state`
   CAUSAL). Require all of: (i) pooled paired-Brier interval upper bound below
   zero for both block lengths; (ii) pooled relative Brier improvement
   `(Brier_comparator - Brier_model)/Brier_comparator >= 0.02`; (iii) lower
   Brier in at least `ceil(0.75*n_inf)` informative chains; and (iv) lower
   pooled Brier in both halves. A model meets Tier A only if it passes all
   four criteria against all comparators. Tier B is M1 only: Tier A plus
   pooled calibration slope in `[0.8, 1.2]` and ECE at most `0.05`. Verdicts
   are **NOT INFORMATIVE**, **NEGATIVE**, **TIER A MET**, or **TIER B MET**.
   M2 and M3 cannot trigger a live card. B0 is context only, not a verdict
   comparator.
10. **Run once:** Execute the study command once on final, committed, clean
    code. Result files record the code commit hash, dataset hash, protocol
    commit hash, and A1/A2/A3 commit hashes if known. Any later run requires
    a dated amendment with its reason written first; preserve the original
    result unchanged.

## Post-hoc diagnostics D1 (dated 2026-12-01, written AFTER Study 1 results were seen)

Purpose: describe fold-level historical probability behavior after the
published Study 1 result. The following hypotheses are **UNVERIFIED**:

- **H-a:** pooled-across-folds AUC may mix fold-specific probability levels;
  folds with higher mean predicted probability may contain no positives.
- **H-b:** the training positive rate may be much higher than the test
  positive rate, indicating distribution shift.

D1 is exploratory and descriptive, not a model evaluation. It cannot change
the Study 1 verdict, any criterion, protocol rule, or published Study 1
number. The following output list is fixed before D1 is run:

1. Per fold: test rows, test positives, test positive rate, training rows,
   training positive rate, and mean predicted probability for B0, B1, B3,
   M1, and M2.
2. Per fold, within-fold AUC for B1, B3, M1, and M2 when both label classes
   are present. For each series, report the number of folds with a defined
   AUC, the mean and median of those AUCs, and the fraction below 0.5.
   These summaries are descriptive and may have small samples.
3. Pooled AUC after replacing each prediction by its within-fold rank
   percentile, for B1, B3, M1, and M2, as a diagnostic of H-a.
4. Mean predicted probability and realized positive rate for the first and
   second chronological halves, and each calendar year, for B0, B1, M1,
   and M2.
5. Positive rate over the whole training history versus the test union. The
   training history is the set union of all fold training indices, with each
   eligible row counted once; the test set is the union of all test indices.

## Part 2 — fundamental metrics (pre-registered, written before any Part 2 result or model run)

Registration date: 2026-12-01 (UTC). This section supersedes the earlier
planning text in section 16. No Part 2 model run or Part 2 performance result
has been seen.

### Question and scope

Do fundamental metrics add information about the 30-day volatility-risk label
`y` beyond price-based features? This study makes no claim about trading
decisions or price direction.

### Fixed protocol

- **Label and dates:** Use the same `y`, `DATA_CUTOFF = 2026-11-19`, and the
  same 22 walk-forward fold boundaries as Study 1. Apply the same 30-day label
  maturity and purge: a training origin must satisfy
  `t + 30 days < test_start` (equivalently, `t <= test_start - 31 days`).
  Rows without the required values are excluded from both P and PF; never
  forward-fill, interpolate, or impute.
- **Scaling and probability handling:** Use Study 1's `StandardScaler` in
  the model pipeline, fit on training rows only. Preserve unmodified
  `predict_proba` values for the primary Brier calculation. As in Study 1,
  clip probabilities to `[1e-6, 1 - 1e-6]` only for log loss and calibration
  calculations; neither is a Part 2 primary metric.
- **Feature sets:** P is the 16 Study 1 features. PF is P plus exactly one
  feature for each series in the fixed chain set below:
  `ln(v(t) / v(t-90))`. It is defined only when both exact-calendar-day
  observations exist, both values are positive, and neither value is stale
  under the rule below. No other transform, rank, lag, or feature is added.
- **Fixed chain sets:**

  | Chain | PF fundamental series | Scope |
  |---|---|---|
  | BTC | `active_addresses`, `tx_count`, `hashrate` | Evaluated |
  | ETH | `active_addresses`, `tx_count`, `tvl_usd`, `stablecoin_supply_usd` | Evaluated |
  | SOL | `tvl_usd`, `stablecoin_supply_usd` | Evaluated |
  | BNB | `tvl_usd`, `stablecoin_supply_usd` | Descriptive only; 0 Part 2 test-union positives |

- **Excluded series:** `dex_volume_usd` is excluded because its unit is not
  declared in the raw response and its BTC history is implausible.
  `protocol_fees_usd` is excluded because it represents protocol fees, not
  network fees, its unit is not declared, BTC has gaps, and it has extreme
  swings. `fees_usd` is a derived series. `market_cap_usd` is price-based and
  SOL/BNB each have only 2 stored days. `price_close_usd` and `volume_usd`
  are already represented in P. Adding any excluded series requires a
  separately versioned protocol written before any run.
- **Stale-value rule:** For each chain/series/source, a value that belongs to
  a run of at least 7 identical values on consecutive calendar days is
  treated as missing. A gap or a different value ends a run. Apply the rule
  independently to every series in the chain's fixed set, and to both `t`
  and `t-90`; stale values are not filled. Run membership is identified from
  stored observations, not labels. Because full-run membership can require
  observations after a day, this is a retrospective eligibility mask; the
  raw feature formula remains limited to observations dated `t` or earlier.
- **Model:** M1 only, with Study 1 settings: L2 logistic regression,
  `C=1.0`, `max_iter=1000`, `random_state=12345`, and the same scaler
  pipeline. Within each fold, fit separate P and PF pipelines using only
  that chain's training rows, on identical P/PF rows. Refit for each fold.
  This is one chain-specific P/PF comparison per chain and fold, not Study
  1's pooled four-chain fit. If a training fold has only one label class,
  use the Study 1 Laplace-smoothed constant-probability fallback; do not tune.
- **Primary metric and uncertainty:** On each chain's test-union rows,
  calculate pooled Brier for P and PF and
  `d = Brier(PF) - Brier(P)`. Use the moving-block bootstrap synchronized
  over dates, with `L=30` and `L=60`, 2,000 resamples, and seed `12345`.
  For each chain, index every calendar day from its first through last
  test-union date, including days with no retained rows; map test rows to
  those dates and apply the same sampled date multiplicities to paired P/PF
  errors. Use the Bonferroni level `1 - 0.05/4` for each chain; BNB remains
  in the divisor although it is descriptive only.
- **Per-chain success:** A chain succeeds only if the bootstrap upper bound
  for `d` is below zero under both block lengths and
  `(Brier(P) - Brier(PF)) / Brier(P) >= 0.02`. A chain is informative only
  with at least 20 positive labels among its Part 2 test rows.
- **Verdict:** Report **FUNDAMENTALS ADD INFORMATION** only when at least 2
  informative chains succeed. If fewer than 2 chains are informative,
  report **NOT INFORMATIVE**. Otherwise report **NEGATIVE**.
- **Secondary description:** Report, separately from the verdict, whether
  PF's Brier is below B1's Brier for each chain. B1 is the persistence
  baseline computed with the Study 1 code, evaluated on the same Part 2
  chain test rows. The phrase “useful for risk awareness” is permitted only
  if the verdict is positive and PF beats B1 on those same chains.
- **Pre-run checks:** Before fitting on the registered labels, run the PF
  label-permutation check using the A1 procedure: shuffle labels over the
  pooled Part 2 eligible-row union, keep the folds fixed, fit the per-chain
  PF models, and calculate pooled test AUC for each of 20 permutations with
  seeds `12345` through `12364`; the mean AUC must be in `[0.45, 0.55]`.
  Check that every raw feature value at `t` uses observations dated no later
  than `t`; this check does not make the retrospective stale-mask eligibility
  point-in-time. Require the Study 1 dataset SHA-256 to equal
  `dc409eef38e6f425cc919bd9c52ad53cf5885bee42ce5a016f32eec64a7c8cbe`;
  stop on a mismatch.
- **Run once and report:** Run Part 2 once. Publish the result unedited.
  Amendments are allowed only before any Part 2 result is seen. Planned
  artifacts are `docs/ML_RESULTS_PART2.md`,
  `docs/research/ml_part2_results.json`, and the later CLI command
  `python -m app.ml part2`. This documentation-only change does not implement
  that command or run Part 2.

### Limitations fixed before the run

Stored values are the latest vintage from each source; DefiLlama and Coin
Metrics may revise history, so these are not point-in-time vintages. The
test-union positives span only a few independent volatility episodes: BTC 3,
ETH 4, and SOL 3 test folds with positives. P may itself be a weak model:
Study 1 M1 was worse than the base rate, so P-versus-PF compares two weak
models. A “no evidence” result is expected and acceptable and will be
reported as such. The stale rule retrospectively removes a full repeated-value
run once its full extent is known; identifying a run may use observations
dated after an earlier affected row. This limitation applies to row
eligibility even though the raw log-change feature uses only `t` and `t-90`.

### Informational appendix — descriptive, no labels used

Stale runs and zero ranges below were identified from observation values and
dates only. The requested `y=1` values are aggregate counts for the eligible
and test rows; labels were not used to identify runs or define the stale mask.
The ETH Study 1 eligible date range is `2019-08-15` through `2026-10-20`.
Every listed ETH stale run is before that range.

| Chain | Series | Source | Run start | Run end | Days | Value | Relative to ETH eligible range |
|---|---|---|---|---|---:|---:|---|
| ETH | `tvl_usd` | `defillama` | 2017-09-27 | 2018-02-11 | 138 | `0E-12` | Before |
| ETH | `tvl_usd` | `defillama` | 2018-03-15 | 2018-03-28 | 14 | `10883302.000000000000` | Before |
| ETH | `tvl_usd` | `defillama` | 2018-04-07 | 2018-04-13 | 7 | `11513795.000000000000` | Before |
| ETH | `stablecoin_supply_usd` | `defillama` | 2017-11-29 | 2018-01-10 | 43 | `110105.000000000000` | Before |
| ETH | `stablecoin_supply_usd` | `defillama` | 2018-01-11 | 2018-01-28 | 18 | `30146817.000000000000` | Before |
| ETH | `stablecoin_supply_usd` | `defillama` | 2018-01-29 | 2018-06-09 | 132 | `60183528.000000000000` | Before |
| ETH | `stablecoin_supply_usd` | `defillama` | 2018-06-10 | 2018-07-28 | 49 | `60183060.000000000000` | Before |
| ETH | `stablecoin_supply_usd` | `defillama` | 2018-07-31 | 2018-09-05 | 37 | `15127992.000000000000` | Before |

| ETH series | Zero-value date range |
|---|---|
| `tvl_usd` | 2017-09-27 through 2018-02-11 (138 days) |
| `stablecoin_supply_usd` | None |

| Chain | Part 2 eligible rows | `y=1` | Test-union rows | Test-union `y=1` |
|---|---:|---:|---:|---:|
| BTC | 2,618 | 164 | 1,888 | 38 |
| ETH | 2,624 | 173 | 1,894 | 58 |
| SOL | 1,533 | 42 | 1,533 | 42 |
| BNB | 2,036 | 51 | 1,894 | 0 |

## Amendment P2-A1 (before any Part 2 run)

Amendment date: 2026-12-01 (UTC). Written before any Part 2 result or model
run. This amendment supersedes Part 2 items (e), (g), and (h) above only
where they conflict with the rules below. The reason is look-ahead in the
retrospective stale rule, insufficient per-chain training data in early
folds, and the need to index bootstrap blocks by calendar day. All other
Part 2 rules remain unchanged. Item (i)'s 20-positive informativeness
threshold is unchanged; item 2 below specifies that it is counted on
evaluated test rows only.

### 1. Causal stale rule (supersedes item (e))

For a chain, series, and source, the daily value `v(d)` is **STALE** if and
only if all seven values `v(d-6), v(d-5), ..., v(d)` exist and are exactly
equal. Thus, a value is marked stale on the seventh and every later day of an
identical consecutive-day run; the first six days are not marked stale by
this rule. A stale value counts as missing.

For every series in the chain's fixed Part 2 set, a feature at `t` requires
both `v(t)` and `v(t-90)` to exist exactly, be greater than zero, and be
non-stale under this rule. No filling or interpolation is used. Determining
staleness at `t` uses observations no later than `t`.

### 2. Minimum training rows (supersedes item (g) where it conflicts)

For chain `c` and fold `k`, count Part 2-eligible training rows from the
existing `train_indices` after the existing purge, restricted to chain `c`
and to rows eligible under Amendment P2-A1 item 1. The chain-fold is
**EVALUATED** only if it has at least 365 such rows and at least 10 positive
labels among them.

In a chain-fold that is not evaluated, exclude that chain's test rows from
both P and PF scoring; do not fill them. Models are fit separately per chain,
using only that chain's training rows. If a training fold has a single label
class, use the same Laplace-smoothed overall-rate fallback as Study 1.
Informativeness under Part 2 item (i) is counted only on evaluated test rows:
a chain is informative only if it has at least 20 positive labels among
those rows.

### 3. Bootstrap date index (supersedes item (h) where it conflicts)

Study 1 forms `test_dates` as the sorted unique dates among its pooled test
rows and maps each test row to a position in that date tuple. Its
`moving_block_samples(n_dates, block_length)` helper samples consecutive
integer positions in this index: each start is drawn uniformly with
replacement from `0` through `n_dates - block_length`, enough blocks to cover
`n_dates` are drawn, and the concatenated indices are truncated to
`n_dates`. Dates with no Study 1 test row are therefore not positions in its
index. `paired_brier_intervals` converts sampled positions to date
multiplicities and computes paired per-date errors weighted by those
multiplicities.

For Part 2, build a separate full calendar-day index for each chain, from
the first through the last date of that chain's evaluated test rows,
including days with no evaluated row. Draw blocks of `L` consecutive
calendar days on that index. A day without an evaluated row contributes
nothing. For each resample, `d` is the weighted mean per-row Brier
difference over resampled days, with each row weighted by its date's
multiplicity. The P and PF errors use the same date multiplicities. This is
the Part 2 bootstrap index difference; the remaining Part 2 bootstrap
settings and success criteria are unchanged.

### Informational appendix — descriptive counts, no model used

The prior Part 2 eligible-row counts from Step 1 (BTC 2,618; ETH 2,624;
SOL 1,533; BNB 2,036) used the withdrawn retrospective whole-run rule and
are informational only. The table below reports the evaluated-fold counts
under Amendment P2-A1's causal stale and minimum-training rules. No model was
fit or scored to produce these counts.

| Chain | Evaluated folds | Evaluated test rows | Evaluated test positives | Evaluated folds with test positives | Informative (`>=20` evaluated test positives) |
|---|---:|---:|---:|---:|---|
| BTC | 22 | 1,888 | 38 | 3 | yes |
| ETH | 22 | 1,894 | 58 | 4 | yes |
| SOL | 13 | 1,084 | 12 | 1 | no |
| BNB | 19 | 1,624 | 0 | 0 | no |

## Amendment P2-A2 (before any Part 2 run)

Amendment date: 2026-12-01 (UTC). Written before any Part 2 result or model
run.

1. **Secondary B1 comparison:** B1 is the published Study 1 B1 prediction
   from the shared Study 1 prediction path (the pooled four-chain fit). For
   each chain, compute its Brier on exactly the same evaluated test rows used
   for P and PF. This is descriptive and is not part of the verdict.
2. **Pooled Brier:** For each chain and each of P and PF, pooled Brier is the
   mean per-row squared error over all of that chain's evaluated test rows
   across all evaluated folds. P and PF use identical rows.
3. **Informative chains:** SOL and BNB are descriptive, not informative under
   the P2-A1 counts: SOL has 12 evaluated test positives in 1 fold, and BNB
   has 0. Therefore, a positive verdict can only occur if both BTC and ETH
   are informative and both succeed.
4. **Short bootstrap index:** If a chain's calendar-day index has fewer than
   `L` days, that block length is reported as "not computable"; the chain
   does not succeed.
5. **Scaling and probabilities:** Fit `StandardScaler` on the chain's
   training rows for the fold, separately for P and PF. Preserve unmodified
   `predict_proba` values for primary Brier, paired Brier differences, and
   bootstrap calculations. Clip probabilities to `[1e-6, 1-1e-6]` only for
   log-loss and calibration calculations. Count and report convergence
   warnings.
