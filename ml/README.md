# Database-first LST pilot

This is the new normalized-database workflow explicitly requested on
1 November 2026. It does not restore the retired file/raster-based SUHI
pipeline. The operational PostgreSQL database is the sole scientific input;
Parquet files in a run are reproducibility snapshots and derived datasets.

## Run

Use Python 3.11+ and an independent environment:

```bash
python3.11 -m venv .venv-pilot
.venv-pilot/bin/python -m pip install -r ml/requirements.lock.txt
.venv-pilot/bin/python ml/db_pilot.py --output data/reports/NEW_RUN_DIRECTORY
.venv-pilot/bin/python ml/verify_run.py data/reports/NEW_RUN_DIRECTORY
.venv-pilot/bin/python -m unittest discover -s ml/tests -p test_db_pilot.py -v
```

Output directories must be new; partial failed runs are preserved and lack a
completed `report.json`. The default target is
`LC08_L2SP_192030_20260807_02_T1`; `--scene` can select another single product.
Other scientific parameters live in the frozen `Config` class and are recorded
in every report. Connection uses repository `.env` and the existing PG*/UHAI
environment conventions. All queries share one `REPEATABLE READ, READ ONLY`
transaction with UTC sessions and a 180-second per-query timeout. No tables,
acceptance flags, imports, index definitions or station metadata are changed.
Do not load model artifacts from untrusted sources.

## Target and support

The target is mean Landsat surface temperature in degrees Celsius, not air
temperature and not a rural-referenced SUHI. There is no verified normalized
rural definition in these inputs. Do not invent a baseline from SCL class 5
(which is not a built-up class). A future rural definition requires explicit
land-cover/topographic methodology and provenance.

Delivered 30 m Landsat cells are grouped into 4-by-4 cells on the source-grid
origin, producing 120 m analysis cells. This reduces oversampling of the
100 m thermal sensor but cannot reconstruct independent native measurements.
At least 12 of 16 pixels must have finite LST and uncertainty <=3 K, and no
fill, dilated cloud, cirrus, cloud, shadow, snow or water QA bits. Missing and
zero are distinct. Cell uncertainty is retained as the maximum available
reference uncertainty, not divided by sqrt(n). QA_RADSAT is unavailable and
is not fabricated. Scores measure agreement with this Landsat reference,
which has its own uncertainty; they are not absolute physical accuracy.

### Why 120 m is provisional

The 120 m cell size is a methodological choice for this pilot, not an
instrument-native resolution, an automatically determined value, or an
empirically established optimum. Landsat temperature is delivered on a 30 m
grid while its thermal sensor samples at approximately 100 m. Grouping 4 x 4
delivered pixels gives exactly 4 x 30 = 120 m: an integer grid aggregation
close to the thermal scale. The 12-of-16 valid-pixel threshold described above
applies to this specific aggregation. This reduces oversampling but does not
make neighbouring cells independent; the separate spatial validation buffer
addresses part of that dependence.

After the complete satellite time series has been loaded, we will evaluate
whether 120 m remains an appropriate analysis scale. That assessment will
compare candidate scales with explicit aggregation and coverage rules,
preservation of urban detail, cross-sensor spatial support, missing-data
coverage and performance across acquisition dates. Scale selection must use
training/development dates, preserving independent dates for final validation;
do not optimize the cell size on the already inspected pilot holdout.
Document the comparison and decision before retaining or replacing 120 m.
The existing pilot results remain results at 120 m and are not retroactively
relabelled as evidence that this is the optimal resolution.

Analysis scale and source archival resolution are separate decisions. The
120 m ML dataset does not require storing or requesting all original satellite
observations at 120 m; source detail and provenance must be preserved under
an explicitly chosen archival policy.

## Predictors and temporal rules

- Select the latest preceding completed 20 m Sentinel-2 extraction within
  72 hours. Ambiguous versions fail rather than silently winning. For this
  scene it is 5 August, about 47.81 hours earlier. Both 7 August Sentinel-2
  acquisitions are after Landsat and are excluded. All five reflectances must
  be valid, qa_clear true and SCL 4 or 5. Compute exact rectangle-overlap
  weighted means on the 120 m grid and vegetation area fraction (SCL 4).
  Recompute NDVI/NDMI from these mean reflectances. NDBI duplicates the sign-
  reversed NDMI and is excluded. Require >=80% valid land coverage.
- Include preceding SLSTR granules within 60 minutes and valid row references
  at least 60 seconds before Landsat. This guard is approximate: reference
  time is not exact pixel sensing time. Exclude unfilled/cosmetic/duplicate,
  cloud/snow/pointing/twilight/ocean/inland-water flags, require land/day and
  uncertainty <=3 K, and use the nearest native centre within 1500 metres.
  The nominal 1 km scale is not an assumed square footprint. Original source
  IDs, distance, uncertainty, row reference and age remain in the dataset.
- Select latest preceding AIR_TEMP and REL_HUMIDITY observations per station,
  variable and context within 30 minutes, among stations within 50 km of the
  fixed Arezzo centre (11.88068,43.46276). Pair variables at the same station;
  their timestamps may differ, so each age is retained. Use nearest paired
  station within 50 km of the target. Model predictors use only SIR instant
  readings at 2 m. AQ at 4 m and unknown-height ITIS/SkyTel readings are
  exported as separate audit columns; no mixed-height pooling/interpolation.

Pending and flagged source extractions are explicitly recorded as a
pilot-specific source override. The maintainer accepted the provider's S2
overview explanation; its effective interpolation kernel remains unknown.
The database's global scientific acceptance state is not changed.

Observation time is not publication time. The supplied SLSTR NTC product was
processed on 8 August, after the target date. Therefore this experiment is a
retrospective spatial reconstruction; real-time forecasting would need an
explicitly available product stream and historical delivery timestamps.

## Spatial validation and models

All comparisons use the same complete-case cohort. Keep every candidate cell
with eligibility/exclusion reason, full source lineage and split. Select 20%
of 3 km spatial blocks using GroupShuffleSplit, seed 42. Remove candidate
training cells within 1000 m of any validation centre, and remove any training
cell sharing a nearest SLSTR observation with validation. Buffer rows are used
neither for training nor scoring. This reduces dependence without guaranteeing
independent physical supports when exact SLSTR footprints are unknown.

Prespecified models: training-median DummyRegressor; training-calibrated linear
SLSTR baseline; Random Forest with S2 only, S2+SIR, and S2+SIR+SLSTR. Forests
use 200 trees, minimum leaf 10, maximum depth 20, all input features and seed
42; no tuning or model selection based on validation scores. The declared
full model is saved fitted only on training cells. Coordinates, observation
IDs, target uncertainty, ages, contexts and station distances are audit fields,
not predictors. MDI feature importance is a training diagnostic, not a causal
or unbiased attribution among correlated bands.

Report MAE, RMSE, R2 and signed bias on held-out cells. Approximate full-model
MAE intervals use 500 resamples of whole validation blocks. They describe
conditional spatial variation, not confidence on future dates. Many pixel
rows remain only one weather/scene event. Extra dates are required to estimate
weather effects and temporal generalization.

## Deliverables and verification

Runs contain database snapshots/provenance, `dataset.parquet` (all candidate
cells with `split` and exclusions), `target_membership.parquet` linking raw
Landsat observations, validation predictions, a model bundle with ordered
feature schema, dataset dictionary, exact source snapshot, plots and a
standalone HTML report. `report.json` is written last with artifact SHA-256,
software versions, parameters, selected extraction hashes and database snapshot.
The verifier independently recomputes metrics, validates artifact hashes,
reloads the trusted model to reproduce predictions, and checks spatial/source
separation and temporal direction.

Reference implementation of grouped splitting:
[scikit-learn GroupShuffleSplit](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.GroupShuffleSplit.html).
Grouped splits alone do not impose distance buffers; the pilot adds them.

See [verified milestone results](RESULTS_20260807.md).


## Urban meteorological network follow-up

The maintainer clarified that AirQino, ITIS and SkyTel cover the urban study
area, whereas SIR supplies regional/hill context. The exploratory follow-up
uses urban networks as primary features and tests SIR as an addition, preserving
the first pilot and frozen validation. See [network results and instructions](URBAN_NETWORK_RESULTS.md).
The historical SIR-only choice above describes the original pilot, not a
preferred general design for the study.
