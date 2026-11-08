# Official UHAI model v1

This directory contains the official database-first pipeline authorized on
8 November 2026. Earlier single-scene pilots, scripts and result documents were
removed from the working tree; they remain in Git history. Do not use their
accuracy figures as evidence for this model.

## Scientific contract

The target is daytime land surface temperature (LST), Celsius, reconstructed
against quality-filtered Landsat on the Arezzo municipality. This is retrospective
estimation on unseen dates in the same geographic domain. It is not a future
weather forecast, air temperature, SUHI or out-of-area validation.

`train.py` reads only `uhai.model_dataset_v1` and its extraction catalog. See
[dataset policy](../database/MODEL_DATASET.md). It selects the latest preceding
S2 within 72 hours before any modelling, with ambiguous source choices failing
explicitly. All quality/coverage rules come from the SQL policy. No scientific
acceptance flags, raw observations or database tables are modified.

120 m is the fixed **provisional** v1 scale. It has not been established as
optimal. Use development-only comparisons for a future scale study and reserve
new final test dates after this v1 evaluation. Native Landsat thermal resolution,
30 m delivery sampling and 120 m analysis cells are distinct. Cells from different
native grids are not spatially independent simply because their IDs differ.

Primary cohort: at least one local urban temperature reading (AirQino, ITIS or
SkyTel). Sources remain separate by height/context. SIR is supplementary;
AirQino is not required outside its availability period. No cross-network average
or invented missing weather value is used. Histogram gradient boosting handles
NaN features directly. All comparisons use exactly the same cohort.

## Validation fixed before fitting

Whole fixed eight-day calendar blocks are assigned by seeded SHA-256 to
training (approximately 60%), validation (20%) and test (20%). A 24-hour embargo
separates the retained groups. Every scene/cell from a date shares a split.
The previously inspected 7 August 2026 block is assigned to training (subject to
the embargo); it cannot enter validation/test. Source observation IDs must not
cross retained splits. Splitting is recorded before inspecting model scores.

This blocked interleaved design samples seasons within the observed period;
it does **not** measure forecasting into a future year or generalization to
unseen locations/stations. Weather events can remain correlated beyond the
embargo; the number of independent observations is much smaller than pixel count.

The declared primary estimator is `urban_primary`: calibrated S2 reflectances,
NDVI, NDMI, vegetation fraction, annual sine/cosine and separate urban temperature/
humidity fields. Target/quality fields, geometry, coordinates, IDs, distances,
ages and timestamps are audit fields, not model inputs. Seasonal features are
known calendar quantities. SIR and SLSTR are separate sensitivity comparisons.

Two model complexities (15 and 31 leaves, otherwise fixed parameters) are compared
using equal-date validation MAE. Test data do not choose the complexity or the
primary scientific configuration. The final saved estimators are fitted only on
training rows, preserving the reported validation/test separation. Training gives
each acquisition date equal total weight. No random within-scene holdout or
random early stopping is used.

Report both cell-weighted MAE/RMSE/R² and equal-date MAE. Annual R² may be dominated
by seasonal temperature variation; inspect per-date errors too. Confidence
intervals resample whole eight-day test blocks, not individual pixels. Comparisons
with the satellite-only model are paired on identical cells/dates. Improvement
cannot establish a causal meteorological contribution, especially with source
availability varying seasonally.

## Run

```sh
python3.11 -m venv .venv-ml
.venv-ml/bin/python -m pip install -r ml/requirements.lock.txt
MPLCONFIGDIR=/private/tmp/uhai-ml-matplotlib .venv-ml/bin/python ml/train.py \
  --output data/reports/NEW_RUN
```

Uses existing PG*/UHAI connection settings and repository `.env`. Never supply
credentials on the command line. The output must be new. Database reads use a
single repeatable-read read-only snapshot, UTC, a 120-second statement timeout
and 512 MB temporary-file limit. One scene is processed at a time. A failed scene
aborts extraction; it is never silently excluded. The manifest is updated after
each successful scene. `status=complete` is required before using a model.

The `--phase extract` / `--phase train` options separate the two stages without
requerying the database: training verifies each existing snapshot hash. Reusing
an incomplete extraction is deliberately unsupported. Do not modify the source
policy or split plan mid-run.

No observation table or materialized view is created. Compressed per-scene
Parquet files contain only aggregated modelling rows with provenance; they are
small reproducibility artifacts, not copies of the raw billion-row archive.
Training outputs and environments are ignored by Git. Data/model files should
be retained with the manifest; do not publish station data without checking rights.

## Outputs and verification

- `manifest.json`: status, configuration, environment, source inventory and hashes.
- `scene_plan.json`, `source_inventory.json`, `dataset_policy.sql`: frozen sources,
  temporal membership and exact SQL policy.
- `scenes/*.parquet`: processed feature rows and source observation provenance.
- `membership.parquet`: exact train/validation/test cells and dates.
- `development.json`: validation-only complexity choice.
- `urban_primary.joblib`: primary model bundle, ordered features and policy hash.
- Other `.joblib` bundles: median, satellite-only and supplementary-source models.
- `validation_predictions.parquet`, `test_predictions.parquet`: reproducible scores.
- `report.json`, `MODEL_CARD.md`, `summary.html`, two PNG plots: results and limits.

```sh
.venv-ml/bin/python -m unittest discover -s ml/tests -v
.venv-ml/bin/python ml/verify.py data/reports/RUN
.venv-ml/bin/python ml/predict.py \
  --model data/reports/RUN/urban_primary.joblib \
  --input data/reports/RUN/scenes/SCENE.parquet \
  --output /path/to/new_predictions.parquet
```

Only load locally trusted joblib bundles. `verify.py` independently checks hashes,
source joins, split/embargo integrity, membership, feature allowlists, reloaded
predictions and NumPy-computed metrics. `predict.py` requires the feature contract
and analysis scale, selects the trained urban-weather cohort, and never uses the
target as an input.

## Completed official v1 run

See [RESULTS.md](RESULTS.md) for verified results, seasonal coverage, validation
errors and the post hoc extreme-temperature diagnostic. Run artifacts are under
`data/reports/official-v1-20261108`; test dates are now inspected and cannot serve
as untouched test dates for further tuning.
