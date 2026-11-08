# UHAI official model v1

retrospective daytime land surface temperature (Celsius).

Primary model: urban_primary. Fixed 120 m provisional analysis scale.
Training, validation and test use disjoint fixed 8-day blocks, with a 24-hour embargo.
The previously inspected 7 August 2026 block is forced to training.
Primary role was declared before scores. Models are trained on training data only;
validation chooses between 15 and 31 leaves; test is evaluated after that choice.
All comparisons use exactly the same urban-weather cohort. Missing inputs remain NaN.
Equal date weights are used during fitting; no target, IDs, x/y, quality or source-distance fields are model inputs.

| Split | Cells | Dates | Time blocks |
|---|---:|---:|---:|
| train | 202794 | 32 | 18 |
| validation | 62588 | 8 | 4 |
| test | 76648 | 11 | 7 |

| Model | Test cell MAE | Test RMSE | Test R² | Equal-date MAE |
|---|---:|---:|---:|---:|
| median | 9.174 | 11.107 | -1.071 | 8.477 |
| satellite_only | 3.685 | 4.396 | 0.676 | 3.091 |
| urban_primary | 2.531 | 3.181 | 0.830 | 2.748 |
| urban_sir | 2.316 | 2.866 | 0.862 | 2.815 |
| urban_slstr | 2.372 | 2.980 | 0.851 | 2.471 |

Primary equal-date MAE 95% block bootstrap interval: [1.985002506315547, 3.686663687069463].
Urban minus satellite equal-date MAE 95% interval: [-1.7718881731705298, 1.1474816499034963].
Intervals are conditional on this limited set of held-out blocks, not guarantees for future years.

## Limits

- One observed annual cycle; blocked interleaved dates are not future-year validation.
- Same geographic study area across splits; no claim of out-of-area or independent-station generalization.
- 120 m is provisional and fixed for v1, not optimized or a native thermal resolution.
- Latest preceding S2 only; heavily cloudy scenes may eliminate otherwise useful Landsat dates.
- Pending/flagged deliveries admitted under explicit policy; resampling and instrument QC not independently certified.
- Urban cohort depends on time-varying station availability; no causal meteorological interpretation.
- S3 is retrospective; exact sensing time, footprint and real-time availability are not established.
- No uncertainty calibration or rural reference; this is neither SUHI nor air temperature.

## Interpretation and diagnostics

The primary model uses 202,794 training cells on 32 dates, with 8 validation dates
and 11 test dates. These are 18/4/7 time blocks, not 342,030 independent weather
events. The validation MAE is 3.706 Celsius (RMSE 4.340; equal-date MAE 3.764),
higher than the test MAE. Complexity 31 leaves was selected using validation
only; the two validation equal-date MAEs were 3.790 (15 leaves) and 3.764
(31 leaves). This small difference is not evidence of an optimal architecture.

On test, per-date MAE ranges from 1.245 to 4.911 Celsius. Mean test bias is
-1.736 Celsius, showing systematic underestimation. A **post hoc diagnostic**
for the 560 test cells with observed LST >=50 Celsius gives MAE 5.903 and bias
-5.903 Celsius: the hottest surfaces are materially underestimated. This
threshold was not used to select or retrain the model. It is a limitation for
heat-hotspot applications, not evidence of calibrated operational performance.

Adding urban weather lowers point-estimate MAE versus the satellite-only
comparison. The paired block-bootstrap interval for equal-date improvement
includes zero; a stable incremental benefit is not established. SIR lowers
cell-weighted MAE but worsens equal-date MAE. SLSTR has a lower test point
estimate, but remains a declared supplementary retrospective configuration;
the primary role is not changed after inspecting test scores.

Training includes October 2025 and February–October 2026; no December/January
examples survive in the primary dataset. Validation is limited to June–August
2026. Test dates are in November 2025 and April, June, August, September and
October 2026. There is no validated full-winter or future-year capability.
October weather extension could add coverage, but already inspected test dates
must not be repeatedly reused to tune future versions.

## Reproducibility and checks

- Run: `data/reports/official-v1-20261108` (local, ignored by Git).
- All 96 Landsat scenes audited; 878,460 quality-filtered aggregate rows;
  342,030 urban-weather rows across training/validation/test.
- 81 artifact hashes verified, all saved-model predictions reproduced, metrics
  independently recomputed with NumPy, date embargo/source separation checked.
- Six maintained unit tests passed, plus synthetic end-to-end training/report
  generation. The real prediction CLI reproduced all 10,926 eligible cells of
  the held-out 15 August scene, with maximum difference zero.
- Both scientific plots visually inspected. Frontend dependency/type/lint/build
  checks passed; existing hook and bundle-size warnings remain unrelated.
- Approximate complete run size: 109 MiB. No raw observation copy, new database
  table or materialized view was created. Raw inputs and acceptance flags remain
  unchanged. The exact original pipeline/environment/policy are in run artifacts.

Primary bundle SHA-256: `48c73dc304acde9dca2acf9217d6785ca5acf58e06d60fb3634ca32580f2151d`.

The official v1 is a reproducible research baseline with measured limitations;
it is not certified for alerts, extreme-temperature estimation or operational
forecasting. Subsequent modelling must state new development/test boundaries
before changing scale, features or hyperparameters.
