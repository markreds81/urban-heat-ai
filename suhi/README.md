# Direct SUHI prediction

> Dal 10 novembre 2026 questa pipeline è la baseline documentata. Il lavoro
> corrente è il modello in due componenti A + B: vedi
> [MODELLO_SPAZIALE.md](MODELLO_SPAZIALE.md) (ambiente dedicato `suhi/.venv`,
> non il Python di QGIS).

The implemented target is **SUHII(x,t) = LST(x,t) − mean_rural_LST(t)**, in °C.
The reference is the original QGIS rural mask intersected with the Arezzo
municipal boundary (`uhai.suhi_rural_reference`, 2.7664946777 km²). Exterior
rural areas are never used. Signed anomalies, including negative values, are
retained. This predicts a surface-temperature anomaly, not air-temperature UHI.

## Dataset contract

All 96 imported Landsat acquisitions were evaluated. The label uses clear,
non-water, non-snow pixels with reported uncertainty <=3 K. The same-acquisition
rural mean is weighted by exact footprint overlap with the municipal rural mask;
each contributing delivered 30 m pixel must be >=80% rural and valid pixels must
cover >=80% of the reference. Labels are area-averaged to a fixed 100 m grid in
EPSG:32632 with >=80% valid support. Source grids EPSG:32632/32633 are transformed
explicitly. The 100 m choice follows nominal Landsat thermal resolution; 30 m
is delivery spacing. Neither 100 m nor the quality thresholds are established
optimal. These provisional study choices were fixed before model scoring.
No source scientific-acceptance flags were changed.

Required core predictors are:

- Sentinel-2 B03/B04/B08/B11/B12, NDVI/NDMI and vegetation fraction: latest whole
  acquisition preceding Landsat by <=72 hours; SCL 4/5 and >=80% support. Indices
  are calculated from reflectance means on the common grid, not averaged indices.
- A valid daytime Sentinel-3 SLSTR temperature preceding the target by 60 seconds
  to one hour, within 1,500 m of the cell. This native centre represents a mixed
  footprint; it is an auxiliary predictor, never rural ground truth.
- Paired temperature/humidity at the same station, instant and context from
  AirQino, ITIS or SkyTel: most recent preceding pair per station within 30 minutes,
  then nearest available station within 5 km. Network, age and distance are
  predictors. AirQino's 4 m context and unknown ITIS/SkyTel heights remain distinct.
- Static QGIS elevation, distance to built-up area, WorldCover class fractions,
  and known annual sine/cosine phase. Source hashes and transforms are recorded.

`common.py` defines the exact ordered feature list and policy. Landsat LST,
rural temperature and the SUHI label are never predictors. No missing value is
imputed: a required missing input means no prediction. The separate `with_sir`
contract additionally requires paired SIR 2 m temperature/humidity within 30 km
and 30 minutes; it is not an automatic fallback or replacement for urban networks.

Static covariates are registered once as 38,479 cells in existing territorial
layer `AREZZO_STATIC_COVARIATES_100M`. Original rasters are untouched. Derived
GeoPackage and feature-table hashes are recorded. Every static cell centre lies
inside the municipality; edge-cell footprints may cross the boundary. The grid
is not an exact polygon clipping of every edge cell.

## Training and evaluation

Whole eight-day blocks, anchored at 2025-10-07, are deterministically assigned
using seed 20261108 with a 24-hour embargo. Dates and source observations are
disjoint between splits. Each training date has equal total weight. Validation
alone chooses between scaled Ridge and histogram gradient boosting with 15 or
31 leaves; estimators are fitted only on training rows. There is no random
pixel split. The inspected test cannot be reused as an untouched test for future
tuning. Spatial independence or transfer to other cities is not established.
See [results and limitations](RESULTS.md).

## Reproduction

Use the existing QGIS Python installation via `sh suhi/python.sh`; no dedicated
ML environment or retired experiment is required. PostgreSQL connection settings
follow the repository environment. Run from the repository root, using new output
directories (completed runs are not overwritten):

```sh
# Only when the derived static layer does not already exist:
sh suhi/python.sh suhi/prepare_static.py --output data/reports/suhi-static-NEW
sh suhi/python.sh suhi/build_dataset.py --output data/reports/suhi-inputs-NEW
sh suhi/python.sh suhi/train.py --inputs data/reports/suhi-inputs-NEW --output data/reports/suhi-model-NEW
sh suhi/python.sh suhi/verify.py data/reports/suhi-model-NEW --retrain
sh suhi/python.sh -m unittest discover -s suhi/tests
```

Completed current runs are `data/reports/suhi-static-100m-20261108`,
`suhi-training-inputs-20261108`, and `suhi-model-20261108`. Environment versions,
source copies, policies, memberships, predictions and artifact hashes are saved.
Model artifacts and compact reproducibility datasets are local ignored files;
raw satellite observations are not duplicated in new database tables.

Apply an explicit model to a verified Parquet feature table:

```sh
sh suhi/python.sh suhi/predict.py --model data/reports/suhi-model-20261108/suhi_core.joblib --input data/reports/suhi-training-inputs-20261108/scenes/1489.parquet --provenance data/reports/suhi-training-inputs-20261108/extraction.json --output /private/tmp/suhi-predictions.parquet
```

The provenance manifest must match the input hash and model policy. The CLI
returns `predicted` or `missing_or_invalid_required_inputs` with a null estimate.
It does not require observed Landsat/rural labels at inference. It currently
consumes prepared feature tables; it does not automatically produce continuous
13-month maps, acquire products or expose a Web GIS inference service. Acquisition
time precedence is checked; product availability latency is not established.
