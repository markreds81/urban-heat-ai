# Quality-filtered model dataset — policy v1

Implemented on 8 November 2026. Database inputs remain authoritative. This is a
retrospective LST estimation dataset, not air temperature, SUHI, a future forecast,
or a trained model. All objects are ordinary views or a read-only SQL function;
no materialized view, observation copy, new index or persisted dataset is created.

## Objects and acceptance

- `uhai.model_extraction_v1`: completed SIGEO importer 1.1.0 deliveries. Rejected
  records are excluded. Multiple non-rejected completed deliveries for one
  acquisition/grid exclude that acquisition/grid rather than silently choosing a
  correction. Other versions/providers require an explicit policy review.
- `uhai.landsat_quality_v1`: non-null LST, uncertainty <=3 K; no fill, dilated
  cloud, cirrus, cloud, cloud shadow, snow or water.
- `uhai.sentinel2_quality_v1`: 20 m, EPSG:32632, five valid calibrated bands,
  qa_clear, SCL 4/5 (vegetation/bare land).
- `uhai.sentinel3_quality_v1`: valid daytime land LST, uncertainty <=3 K; no
  ocean/inland water, unfilled, cosmetic, duplicate, twilight, snow, cloud or
  pointing flags.
- `uhai.model_dataset_v1(landsat_extraction, sentinel2_extraction,
  cell_size DEFAULT 120, cell_row DEFAULT NULL, cell_col DEFAULT NULL)`:
  one row per qualifying cell in the explicitly selected Landsat source grid.

**Quality-filtered does not mean globally scientifically accepted.** Pending and
flagged deliveries are explicitly admitted by this policy, including S2 20 m
resampling not independently certified. Existing accepted views and validation
statuses are untouched. The maintainer confirmed delivery checksum validity and
the Arezzo municipal perimeter (also used in QGIS) on 8 November 2026. The stored
hash provenance and original JSON are not rewritten to invent an independent
provider checksum verification.

## Spatial and temporal rules

The cell size is any multiple of 30 from 30 to 600 metres. 120 m is provisional,
not a native resolution or a guarantee of independent observations. Cells align
to each Landsat native grid origin; row/column identifiers are **not comparable
across acquisitions**. Use the extraction ID plus size/row/column as identity.
EPSG:32632 and 32633 Landsat grids are supported by explicit transformation.

The target is mean valid Landsat LST with >=75% of the complete cell's expected
30 m samples (12/16 at 120 m). Municipality-edge cells may fail this conservative
full-cell coverage requirement. Maximum contributing uncertainty is retained;
no division by sqrt(N) is applied to correlated/resampled thermal samples.

Select an explicit preceding Sentinel-2 acquisition no more than 72 hours old.
Its valid 20 m pixel rectangles are intersected with the transformed target cell;
reflectances and vegetation fraction are weighted by actual overlap area. At
least 80% of the full cell area must be covered. NDVI and NDMI are computed from
these aggregated reflectances; zero denominators remain NULL. NDBI is omitted
because it is the negative of NDMI. No future S2 acquisition or automatic
cloud-based alternative is silently chosen. If several preceding scenes exist,
evaluate their coverage separately and record the chosen ID before modelling.

For each target cell, meteorology contains at most one station per provider/
network: the nearest **available** station within 5 km for CNR/AQ, ITIS/ITIS or
SKYTEL/STA, or within 30 km for MH/SIR. Temperature is the latest preceding reading
within 30 minutes. Relative humidity is included only at the **same instant and
context at the same station**, otherwise NULL. There is no temporal interpolation
or imputation. Height/context and station elevation remain separate. Meteorology
uses the current station position; station relocation history is not modelled.
The 5/30 km distances and 30-minute tolerance are explicit provisional choices.

SLSTR is optional: latest valid preceding acquisition within 60 minutes, then
nearest centre within 1,500 m, with observation ID breaking ties. Its approximate
row-reference time must also lie within the previous 60 minutes and at least
60 seconds before Landsat. This guard does not certify exact pixel sensing time.
No square 1 km footprint is assumed and no real-time product availability is
claimed. Reuse of a coarse SLSTR observation across cells must be accounted for
when constructing independent validation splits.

Weather and SLSTR never eliminate an otherwise valid S2/Landsat row. Empty weather
is `[]`; absent SLSTR is NULL. This preserves annual coverage and makes source
availability explicit. For the **urban-weather primary cohort**, require at least
one urban station; do not substitute SIR for an urban source or require AirQino
year-round. Missing humidity/indices still require explicit feature selection
or training-only imputation later. This function does not claim independent
meteorological instrument QC or choose training/validation/test membership.

## Usage

Inspect extraction IDs and status (small catalog query):

```sql
SELECT pkid, mission, product_id, observed_at, resolution_x, validation_status
FROM uhai.model_extraction_v1
WHERE mission IN ('LANDSAT','SENTINEL_2')
ORDER BY observed_at, resolution_x;
```

Example for the current delivery: Landsat 1505 on 7 August 2026 and S2 1870 on
5 August 2026. IDs are database-specific, never portable product identifiers.
Execute one scene at a time in a read-only, repeatable-read transaction. Limits
protect disk usage; a view avoids persistent copies but queries can still spill.
Do not issue an unbounded all-period cross join.

```sql
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'UTC';
SET LOCAL statement_timeout = '120s';
SET LOCAL temp_file_limit = '512MB';
-- Main urban-weather cohort; AirQino not mandatory, SIR supplementary.
SELECT d.*
FROM uhai.model_dataset_v1(1505, 1870, 120) d
WHERE jsonb_path_exists(d.meteorology, '$[*] ? (@.provider != "MH")');
COMMIT;
```

For satellite-only comparisons remove the WHERE condition; use the exact same
chosen cohort when measuring weather's incremental contribution. For a single
cell, use `model_dataset_v1(1505,1870,120,810,1500)`. Row/column arguments permit
bounded extraction when a complete scene exceeds the local resource limit.

Numeric band/LST features are top-level columns. Meteorology and SLSTR are JSONB
structures so sources with different heights never get silently averaged. Before
training, flatten each provider/network into separate numeric feature columns;
keep IDs, timestamps, age, distance, coverage and contexts as audit fields.
Temperature is Celsius; uncertainty kelvin; distances/cell size metres; age
seconds; geom is the cell centre in EPSG:32632. Coverage fractions are [0,1].
`target_valid_count` is a count, not an independent sample size. Raw membership
can be reconstructed from extraction IDs, cell size/row/col, source grids and
policy v1. Snapshot transaction, function definition, IDs/hashes, selected
features and split membership must be recorded by the subsequent training run.
These are live views, not immutable snapshots across separate transactions.

## Validation and remaining decisions

No model is trained by this change. Reassess analysis scale on development dates
and reserve unseen dates for the final test. Data-dependent feature imputation
and preprocessing must be fitted on training data only. Compare urban and
satellite-only models on identical examples; do not interpret source availability
as evidence of meteorological causation.

Canonical DDL is in `database/init/02-functions.sql` between the policy v1 markers.
Use only that section to install these objects into an existing database; do not
rerun unrelated initialization/import functions. Rollback-only contract checks
are in `database/tests/model_dataset.sql`.

Verified on the loaded delivery: `model_dataset_v1(1505,1870)` returned 26,339
cells, of which 14,124 had at least one urban weather source. Minimum target
coverage was 0.75; minimum S2 area coverage 0.8003472222. The query completed
within the 120-second / 512 MB temporary-file limits. These counts describe one
scene, not feasibility across the full period. A single-cell cross-check
(810,1500) returned mean LST 49.88254719875 Celsius from 16 target samples,
maximum uncertainty 2.12 K, S2 coverage 1, and preceding meteorology/SLSTR.
