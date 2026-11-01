# Urban meteorological network comparison — 7 August 2026

Exploratory follow-up requested by the maintainer on 1 November 2026. The
urban networks AirQino (CNR/AQ), ITIS and SkyTel are the primary meteorological
configuration; SIR is tested as additional regional context. This corrects the
original pilot's emphasis on matching sensor height rather than geographic
representativeness. All networks retain their own contexts and variables.

## Frozen comparison

Final output: `data/reports/db-pilot-urban-networks-20260807-run02/`.
Source: `data/reports/db-pilot-20260807-run02/`. The new experiment reads its
verified database-derived dataset, preserving all original columns, cells,
target, training/validation/buffer assignment, source selections and model
parameters. It does not restore a retired raster pipeline or write to the DB.

The first attempt stopped on a pandas index-versus-cell-ID validation check
after fitting; it has no completed report and is preserved. The final attempt
fixes that bookkeeping check, without changing any scientific parameter.

There are 14371 training cells, 5368 validation cells, 6600 buffer cells and
846 excluded candidates. The original 1 km separation, disjoint 3 km blocks
and disjoint SLSTR observations remain. The previous SIR model's validation
predictions are reproduced within 1e-12, verifying a fair frozen comparison.

## Local meteorological support

Each urban network's paired temperature/humidity values are used only within
5000 m of the corresponding nearest station, with non-future measurements
no older than 30 minutes. This radius is fixed before model scoring and is
exploratory, not a verified footprint or an urban land-cover definition.
Original values/distances/IDs remain unchanged; new `_local_` columns contain
NaN beyond the radius. No meteorological values are spatially interpolated or
filled. The installed Random Forest supports native missing-value routing.

| Network | Training cells within 5 km | Validation cells within 5 km | Training / validation stations |
|---|---:|---:|---:|
| AirQino | 7995 | 1961 | 11 / 5 |
| ITIS | 4670 | 165 | 1 / 1 |
| SkyTel | 4445 | 1117 | 2 / 2 |

Zones overlap: counts must not be summed. The union contains 2550 validation
cells. It includes nearby non-urban terrain; no built-up boundary is inferred.
AirQino uses the documented approximately 4 m context; ITIS/SkyTel heights are
unknown; SIR uses 2 m. Values are never pooled across these contexts.

ITIS has a single constant temperature/humidity pair in this scene. SkyTel
has two pairs. Their effects cannot be interpreted as learned temporal weather
responses. Native NaN patterns can reveal geographic availability, so a
coverage-mask-only control is included. Same weather stations can supply
training and validation, as in the first pilot; this is not station holdout.

## Validation results

Satellite predictors always include the same S2 features and SLSTR temperature.
All forests use 200 trees, leaf minimum 10, depth maximum 20 and seed 42.

| Configuration | Full validation MAE °C | Full RMSE °C | Full R2 | Proximity-zone MAE °C |
|---|---:|---:|---:|---:|
| Satellites only | 1.062 | 1.420 | 0.930 | 1.187 |
| Satellites + SIR | 1.065 | 1.412 | 0.931 | 1.157 |
| Satellites + urban networks | **1.035** | 1.381 | 0.934 | 1.150 |
| Satellites + urban networks + SIR | 1.037 | **1.370** | **0.935** | **1.132** |
| Satellites + coverage masks only (control) | 1.039 | 1.390 | 0.933 | 1.159 |

The primary urban configuration slightly reduces full-area MAE. Adding SIR
slightly improves RMSE and proximity-zone MAE, while full-area MAE is nearly
unchanged. This does not justify declaring a winner across dates.

Whole-block paired bootstrap 95% intervals for full-area MAE differences all
include zero:

- Urban minus satellites: -0.087 to +0.028 °C.
- Urban minus SIR: -0.093 to +0.010 °C.
- Urban+SIR minus urban: -0.023 to +0.040 °C.
- Urban minus coverage-only control: -0.046 to +0.029 °C.

The coverage-only control performs almost as well as the urban-value model.
Thus part of the small gain may reflect geographic availability rather than
additional numeric weather information. With one date and an already examined
holdout, neither significance nor temporal superiority is established.

## Provisional 120 m scale

This comparison deliberately keeps the original pilot's provisional 120 m
cells to isolate the network configuration change. They are 4 x 4 delivered
30 m Landsat pixels, chosen near the approximately 100 m thermal sampling;
they have not been established as the optimal scale. Once the complete
satellite time series is loaded, the analysis scale will be reassessed across
dates and candidate resolutions as described in [the pilot method](README.md#why-120-m-is-provisional).
The current network comparison does not settle that decision or dictate the
resolution at which original observations should be archived.

## Decision and next data

Retain the urban networks as the primary study data because they represent
the area of interest, and retain SIR as separate additional context. This is
a study-design decision supported by coverage, not a test-score optimization.
The experiment verifies integration and preserves all sources for the longer
series. Unseen acquisition dates/seasons are required to assess time-varying
weather effects and generalization. Do not delay the extended satellite request
to optimize this already inspected spatial validation set.

## Reproduce and verify

```bash
.venv-pilot/bin/python ml/urban_network_comparison.py \
  --base-run data/reports/db-pilot-20260807-run02 \
  --output data/reports/NEW_URBAN_COMPARISON
.venv-pilot/bin/python ml/verify_urban_comparison.py data/reports/NEW_URBAN_COMPARISON
.venv-pilot/bin/python -m unittest discover -s ml/tests -p 'test_*.py' -v
```

The result directory contains the masked dataset, five saved models with
ordered feature lists, validation predictions, coverage and comparison plots,
standalone HTML report, full metrics/provenance and artifact fingerprints.
`satellites_urban.joblib` is the declared primary configuration;
`satellites_urban_sir.joblib` is the additional-context configuration. No new
dependencies are required beyond the pilot lock file.

The independent verifier checks artifact fingerprints, unchanged frozen input
columns and split, geographic masks, all five restored models, metrics in all
reported regions and exact reproduction of the original SIR predictions.
Three synthetic contract tests cover missingness, context separation and
index-independent frozen cell identity. The holdout remains exploratory.

Missing-value behavior is documented by
[scikit-learn RandomForestRegressor](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.RandomForestRegressor).
