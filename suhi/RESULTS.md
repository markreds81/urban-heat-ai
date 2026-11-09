# Direct SUHI prediction — first trained model

Target: observed Landsat LST at each 100 m municipal cell minus the area-weighted
same-acquisition rural mean from the adopted municipal QGIS mask. Signed anomalies
are retained. No Landsat temperature or rural mean is a predictor.

Core inputs: calibrated S2 bands/indices, preceding valid daytime SLSTR, one paired
local urban temperature/humidity observation with source context, static terrain/
landcover and known seasonal phase. Every core value must be finite. SIR is required
only by a separately named extended contract. No missing values are filled.

Whole 8-day acquisition blocks are split before algorithm scores; validation
selects Ridge versus two histogram gradient-boosting complexities. All estimators
are fitted only on training dates, with equal total weight per date.

## core

Selected algorithm: hist31.

| Split | Cells | Dates | Blocks |
|---|---:|---:|---:|
| train | 172115 | 16 | 11 |
| validation | 90821 | 7 | 5 |
| test | 117600 | 7 | 5 |

Test MAE 2.044 °C; RMSE 2.673 °C; R² 0.740.
Equal-date test MAE 2.022 °C; block-bootstrap 95% interval [1.199651446588458, 3.459631908618554].
Validation MAE 1.810 °C; equal-date 1.963 °C.
Zero-anomaly baseline equal-date MAE 4.106 °C.
Model-minus-zero 95% block-bootstrap interval: [-3.7842242617748885, -0.4943192861562803].

Urban-polygon test MAE: 2.069 °C (13369 cells).

Post hoc observed SUHI >=5 °C diagnostic: 6242 cells, MAE 3.799 °C, bias -3.618 °C. Not used for selection.

## with_sir

Selected algorithm: ridge.

| Split | Cells | Dates | Blocks |
|---|---:|---:|---:|
| train | 135864 | 12 | 8 |
| validation | 78263 | 5 | 4 |
| test | 102449 | 6 | 4 |

Test MAE 1.569 °C; RMSE 1.977 °C; R² 0.840.
Equal-date test MAE 1.556 °C; block-bootstrap 95% interval [1.4588843948455907, 1.7013757019134068].
Validation MAE 1.530 °C; equal-date 1.551 °C.
Zero-anomaly baseline equal-date MAE 4.143 °C.
Model-minus-zero 95% block-bootstrap interval: [-4.586058633223864, -1.0311366829535666].

Urban-polygon test MAE: 1.743 °C (11636 cells).

Post hoc observed SUHI >=5 °C diagnostic: 2576 cells, MAE 3.147 °C, bias -2.278 °C. Not used for selection.

## Limits

- Validation target is derived observed Landsat SUHI, not independent in-situ surface-temperature truth.
- 100 m grid follows nominal thermal scale; it is not established optimal or spatially independent.
- Single study region and observed annual cycle; time-block holdout is not validation on future years or unseen cities.
- Study QA/coverage choices are provisional and fixed before scores; no source scientific-acceptance flags changed.
- Rural mean uncertainty contains correlated/systematic effects; no square-root-N uncertainty reduction assumed.
- SLSTR native centre is a mixed-footprint contextual predictor, not a pure-rural reference.
- All core inputs required. No imputation, no missing-input inference and no filling LST gaps.
- Urban weather uses current station coordinates and distinct source contexts; unknown height is not invented.
- QGIS WorldCover 2021 and static terrain are temporally different from the 2025–2026 observations.
- Product processing latency is not validated; this is retrospective SUHI estimation, not a live weather forecast.

## Interpretation and comparison on identical cases

The complete core dataset has **380,536 cells across 30 dates**, not 380,536
independent temporal examples. All three urban networks contribute training
observations: SkyTel 79,348 rows, AirQino 67,169 and ITIS 25,598. Availability
windows, including AirQino's limited summer coverage, were respected.

The core test covers only April, June and July 2026 (seven dates, five blocks).
No independent winter/autumn performance or future-year generalization has been
established. Its equal-date MAE uncertainty interval is wide: 1.20–3.46 °C.
The training-median baseline has equal-date MAE 4.467 °C versus 2.022 for core.

**The lower headline SIR error does not demonstrate improvement.** It excludes
4 June, the core model's worst test date, because required SIR observations are
missing. On exactly the same 102,449 cells and six dates, core MAE is **1.559 °C**
versus **1.569 °C** with SIR; equal-date MAE is **1.473 versus 1.556 °C**.
Training cohorts and selected algorithms also differ. Core remains the primary
contract; no causal benefit from adding SIR has been established.

On 4 June, core MAE is **5.319 °C** and bias **−5.316 °C**. For observed SUHI
>=5 °C, its MAE is 3.799 °C and bias −3.618 °C. These post hoc diagnostics reveal
substantial underestimation of strong positive anomalies. This is a reproducible
research baseline, not a model ready for operational heat alerts. No tuning was
performed against these inspected test results.

Whole-municipality test anomalies are negative in 65.85% of cases; within the
QGIS urban polygon 72.25% are positive. The crop-based rural reference does not
imply that all forest or other municipal surfaces must be warmer. Signed targets
are retained rather than forcing positive values. Urban test R² is 0.565, lower
than the whole-municipality 0.740; the latter must not be presented as urban-only
performance.

Of 96 evaluated acquisitions, 30 yielded complete inputs. First recorded exclusion
reasons were insufficient rural reference (35), no valid preceding SLSTR (22),
no preceding SLSTR (2), no quality Sentinel-2 (3), and no paired urban weather (4).
These are staged reasons, not independent counts of every missing source.

## Verification completed

All 70 dataset artifacts and 19 training artifacts passed hash verification.
The independent verifier checked all same-acquisition rural weighted means,
SUHI label identities, observed-value provenance, coverage/time windows,
complete predictors, date/source split separation, model selection and numeric
metrics. Reconstructing both selected models using only declared training rows
reproduced saved test predictions. Six contract tests passed.

An additional live database check compared ten 100 m labels with exact PostGIS
footprint area averages: maximum discrepancy 0.04284 °C for an EPSG:32633 scene
and 0.0000011 °C for EPSG:32632. GDAL reprojection averaging is approximate;
this spot check is not an exhaustive equivalence proof. All 38,479 static cell
centres were independently confirmed inside the municipality.

Inference was tested after removing all observed label/Landsat/rural temperature
columns: predictions still reproduced saved results. A missing Sentinel-2 band
rejected the affected row; the SIR contract rejected all tested rows without
SIR rather than imputing or falling back. Surface-temperature validation remains
against a derived satellite target, with shared rural-reference uncertainty,
not an independent physical ground-truth campaign.
