> The MeteoHub importer and the SIR audit address only the staging tables
> `staging.sir_station`, `sir_variable`, `sir_observation` and `sir_unit`
> (original values and units). Promotion to the long operational model in
> `uhai` is a separate SQL call (`staging.import_sir()` etc., see
> [database/README.md](../database/README.md)). Run imports only when
> explicitly requested; initialization loads no data. Legacy migration
> fixtures are isolated in backend/tests/fixtures/legacy_sql.

# MeteoHub JSON Lines importer

Python 3.11+; the single dependency is Psycopg 3. From the repository root:

```bash
python3 -m venv .venv
.venv/bin/pip install -r scripts/requirements.txt
# The database must match database/init/*.sql; see database/README.md.
.venv/bin/python scripts/import_meteohub.py --validate-only /path/to/export.json
.venv/bin/python scripts/import_meteohub.py /path/to/export.json
# Multiple files or shell-expanded paths are accepted:
.venv/bin/python scripts/import_meteohub.py /path/to/exports/*.json
```

A fresh Compose data volume runs the database/init/*.sql files automatically,
loading only the fixed providers/networks/variables/contexts. During modeling, no migration history is maintained.
Do not rerun initialization against an existing database or delete its volume.

Connection defaults match the development Compose service. Override with
`PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`; `UHAI_DB_PORT` and
`UHAI_DB_PASSWORD` are also supported. Passwords are not command-line arguments.

## Supported input and scientific meaning

The supplied MeteoHub export is **JSON Lines**, one version `0.1` object per
line, despite its `.json` suffix. The importer streams lines and uses PostgreSQL
COPY into temporary staging tables. It does not accept arbitrary JSON arrays.

- `network`, `ident`, B01019 and B07030 map to network, external ID, name and
  elevation in metres. Source is `meteohub`.
- Integer longitude/latitude are divided by 100000 and stored as WGS84
  EPSG:4326 points (longitude first). B05001/B06001 are checked when present.
- Offset-aware `date` is normalized to UTC. Naive timestamps are rejected.
- Only variable entries in measurement contexts are observations; station and
  calendar metadata are not measurements.
- Values are copied without unit conversion, including temperature. Variable
  codes are resolved through the verified [WMO Table B subset](catalogs/README.md).
  `staging.sir_variable.fk_sir_unit` references a shared `staging.sir_unit`;
  WMO names fill missing variable names. FXY is generated from the MeteoHub code.
  Unknown descriptors or conflicting existing units abort the file. Values
  remain in WMO units: 305.35 K stays 305.35, and Pa is not converted to hPa.
- Both level pairs and all three `timerange` elements are preserved unchanged.
  Level values are not converted to metres. The observation uniqueness index
  includes this context, so instantaneous and accumulated values stay distinct.
- Null measurements are counted and skipped, never replaced by zero. Reliability
  remains unknown (NULL): this sample contains no quality flags. Nonempty
  attributes fail explicitly until their meaning has been mapped.

Station matching uses source/network/external ID, or source/network/coordinates
when `ident` is null. Conflicting names, elevations or locations fail rather
than silently merge stations. No external ID is fabricated.

## Transactions, provenance and repeat imports

One transaction per file: any invalid record or conflicting stored value rolls
back that entire file. Earlier successful files remain committed. Exact repeated
observations are skipped, including NULL levels; different values for the same
identity fail rather than overwrite original data. Imports serialize table
writes to avoid concurrent station duplicates. Plan imports outside other writes.
PostgreSQL sequence gaps after rollback or conflicts are normal.

Raw files are read-only and must be retained. Each committed file prints a JSON
receipt with its absolute path, SHA-256, UTC import time, counts and the
exact catalog SHA-256/retrieval date. Save stdout
alongside the unchanged source, e.g. `... > data/import-receipts.jsonl`; progress
and errors go to stderr. The raw file preserves all source metadata, including
fields not represented in the relational model. Source acquisition time and
licence are not present in the sample: retain the original extraction request
and provider licence separately. Import time is not acquisition time.

`--validate-only` checks parsing and catalog coverage without connecting to the database; database
identity/conflict checks occur only during actual import. The process returns
nonzero on failure. A crash after commit but before the receipt is written can
be recovered by rerunning the file safely.

## Complete metadata for existing observations

After explicitly importing data into the current staging schema, catalog
metadata for existing variables can be synchronized with:

```bash
.venv/bin/python scripts/import_meteohub.py --sync-catalog
```

This only resolves variables already present; it does not preload the catalog
or touch observations. It is repeatable. Existing compatible units are reused,
missing units/names are filled, and existing non-null variable names are kept.
Conflicting unit associations or unsupported legacy codes fail atomically;
review those cases explicitly rather than relabeling historical measurements.
A legacy unit alias (e.g. a different spelling) is not silently assumed equivalent.

`--catalog /path/to/catalog.json` selects another verified local mapping for
validation, import or synchronization. See [catalog documentation](catalogs/README.md)
for source URLs, extension rules and future automated catalog ingestion.

## Verification

```bash
.venv/bin/python -m unittest discover -s scripts/tests -v
UHAI_TEST_DB=1 .venv/bin/python -m unittest discover -s scripts/tests -v
```

Database tests use synthetic records in a rolled-back transaction and a uniquely
named disposable database (created and removed by the test). They require the
local development database and CREATE DATABASE
permission, available to the development role. Tests cover lossless migration,
backfill, idempotency, unsupported codes, conflicting units and unchanged K/Pa values.

## Temperature comparability audit

`analyze_temperatures.py` reads B12101 in a single read-only, repeatable-read
snapshot. It creates an Italian HTML report for discussion, plus JSON and CSV
exports under `data/reports/temperature-audit/` (ignored by Git). It does not
interpolate, change the database, or classify observations as validated.

From the repository root, using the existing virtualenv and PostgreSQL variables:

```bash
.venv/bin/python scripts/analyze_temperatures.py
# Explicit UTC window and optional raw-export reconciliation:
.venv/bin/python scripts/analyze_temperatures.py \
  --start 2026-08-01T00:00:00Z --end 2026-08-08T00:00:00Z \
  --source-jsonl /absolute/path/to/meteohub.json
.venv/bin/python -m unittest discover -s scripts/tests -p 'test_temperature_audit.py' -v
```

Connection settings follow the importer's PG* environment variables and local
fallbacks; no credentials are written to the report. Default time bounds cover
whole UTC days from the first to the last temperature observation. End is
exclusive. Windows longer than 366 days must be split explicitly.

Outputs separate every full measurement context. Cadence is inferred from modal
consecutive timestamp differences, not from a declared acquisition schedule.
Coverage uses that modal cadence and phase over the entire requested window,
including leading/trailing missing slots. It is a diagnostic, not official
network completeness. Tied modes are flagged; the smaller is used deterministically.
Timestamp arrays are retained in memory for the selected temperature window;
observations are read with a server-side cursor. The importer itself is unchanged.

Exact hourly and three-hourly comparisons use UTC clock boundaries. Tolerances
of 15/60 minutes are explicitly separate, backward-looking diagnostic scenarios,
not scientifically simultaneous values. Optional JSONL reconciliation streams
the original file and compares non-null counts for every timestamp; it does not
claim station/value-level identity. Observation, script and station-metadata
fingerprints are recorded, alongside Git HEAD and source-file hash when supplied.

The interpretation of level 103 and timerange 254 follows the linked DB-All.e
documentation. Unit K follows the project's reviewed WMO catalog. Provider-side
sensor processing, quality metadata, urban/rural classification and the rural
reference still require investigation. Generated datasets must not be committed.

## Import receipts

`data/meteohub-import-receipts.jsonl` records executions, not a queue of source
files. The same file/hash may appear repeatedly: read `observations_inserted`
and `duplicates_skipped` to distinguish an initial import from an idempotent
rerun. Older entries refer to the database before its reset. The 2026-10-07
entry explicitly records the `staging` destination and the `sir_*` tables.
Do not deduplicate this execution history merely because filenames match.

In the SIR extract imported on 2026-10-07, all 735,411 records have ident=NULL.
The 405 stations therefore have external_id=NULL; the importer identifies them
using network and coordinates and checks the remaining metadata for conflicts.
Do not invent an external identifier or confuse this fallback with a verified
provider station code. Staging temperatures remain in their original Kelvin units.

## Long-model transition (one-off, 2026-10-10)

`transition_meteo_long.py` (removed on 2026-10-11; see Git history) converted the existing development database from
the wide `uhai.meteo_observation` (`temperature`/`humidity` columns) to the
long model, replaying the staging imports in one guarded transaction. It
rolls back unless `--commit` (with `--backup-file`) is given and every check
passes, and refuses a database that is not in the former wide shape. The
procedure actually used, its checks and results are in
[database/README.md](../database/README.md#transition-of-the-existing-database-2026-10-10);
reports go to ignored `data/reports/meteo-long-transition/`.

SQL import and transition tests (disposable databases, synthetic data):

```bash
UHAI_TEST_DB=1 .venv/bin/python -m unittest discover -s scripts/tests -v
```



## Direct Sentinel-2 import — 28 October 2026

`scripts/import_sentinel2.py` reads delivered CSV/gzip and adjacent JSON
directly into normalized `uhai` tables. No persistent or temporary staging
table is used. Python holds one bounded batch, a pixel-ID map and a compact duplicate bitmap
(one bit per crop cell; under 1 MB for these 10 m windows).
No real delivery was imported while developing this CLI.

```bash
.venv/bin/python scripts/import_sentinel2.py --input /path/to/delivery --provider SIGEO --check-only
.venv/bin/python scripts/import_sentinel2.py --input /path/to/delivery --provider SIGEO
```

The first command performs full offline validation without accessing PostgreSQL;
the second writes to the configured database. `--input` accepts a directory or
a single CSV/CSV.gz. Directories discover `samples_*.json` (and period
catalogs, see "Period catalog deliveries"); each JSON selects
its declared file, preferring the actual delivered gzip over a plain sibling.
When a plain CSV is selected but metadata hashes gzip, the matching gzip must
exist and is read instead. Missing delivered bytes are an error, not a bypass
of hash verification. `--metadata` overrides the sidecar path for one input.
`--resolution 10 20` selects resolutions; `--batch-size` defaults to 100000.
`--report` writes a new JSON report and never overwrites an existing file.
`--env-file` defaults to repository `.env`; existing environment values win.
Connection uses PGHOST/PGPORT/PGDATABASE/PGUSER/PGPASSWORD with existing UHAI
development defaults (including UHAI_DB_PORT/UHAI_DB_PASSWORD fallbacks).
Only psycopg from `scripts/requirements.txt` is needed for database imports;
offline checking uses the Python standard library.

`--source-collection` is the stable product namespace, defaulting to
`PROVIDER/SENTINEL2_L2A`. Delivered item IDs are preserved as product IDs;
they are not presented as independently verified complete SAFE identifiers.
The CLI currently supports only the reviewed L2A contract, 10/20 m,
EPSG:32632; arbitrary pixel ordering is supported. Duplicate detection is limited
to crops of at most 200 million cells (25 MB bitmap). Unsupported conventions fail explicitly.
Longitude/latitude are checked for finite geographic bounds but are not
reprojected for comparison: authoritative pixel centres come from the grid.

Source-grid width/height are now nullable. Crop transform, shape and source
offsets in existing sidecars suffice: derive source origin by removing the
offset. Fingerprint SHA-256 uses UTF-8 compact sorted-key JSON of srid,
resolution_x/y, origin_x/y and rotation_x/y (origins serialized as floats;
resolution and rotations as integers). Dimensions are excluded from identity.
Never infer source dimensions from the crop. Known dimensions cannot change;
unknown ones may be filled later only if they contain every persisted pixel.
The importer validates every pixel against its declared crop; the database
additionally checks full-grid bounds only when known.

Each file runs in one transaction. Acquisition/grid/pixel creation, COPY and
completion roll back together on malformed data, duplicate
pixels, hash mismatch, count mismatch or database failure. Hashing and parsing
share a single stream over delivered bytes; no pre-scan is required. Previously
committed files survive a later file failure. Retrying skips identical complete
deliveries only after verifying local content and matching metadata; incomplete
existing deliveries or conflicting metadata fail explicitly. Imports serialize
with an advisory transaction lock to avoid competing shared-pixel creation.
There is no partial-file resume: retry the failed file. No failed extraction
record survives rollback; failure details belong to CLI output/report.

Band DN, calibrated values, nulls, validity and quality flags are preserved;
calibration/formulas and declared counters are checked. No cloud filtering,
recalibration, nearest/mean resampling or meteorological alignment is performed.
The importer never scientifically accepts a delivery: 10 m is `pending`,
20 m is conservatively `flagged` until the declared 10-to-20 m nearest
sampling is independently verified. Offline success does not verify it.

Tests: `python -m unittest discover -s scripts/tests -p test_import_sentinel2.py -v`.
Set `UHAI_TEST_DB=1` for rollback-only PostgreSQL integration tests using the
configured connection. These consume sequence values but retain no fixtures.


## Direct Landsat and Sentinel-3 imports — 31 October 2026

Two CLIs use `scripts/thermal_import.py` for bounded streaming, without staging:

```bash
.venv/bin/python scripts/import_landsat.py --input /path/to/delivery --provider SIGEO --check-only
.venv/bin/python scripts/import_sentinel3.py --input /path/to/delivery --provider SIGEO --check-only
```

Remove `--check-only` to import. It otherwise never connects to PostgreSQL.
Input is a CSV or directory of CSVs, paired with `<stem>_metadati.json`.
Optional `--metadata` applies to one input; `--checksum-file` overrides
`impronte_sha256.txt` next to the CSV. Missing provider checksums are reported,
not invented: local SHA-256 is an integrity baseline, not proof of delivery.
Integrity preflight reads bytes once; CSV parsing/COPY reads them once more
and rehashes to detect changes. There is no second decode/process/promotion.
`--batch-size` defaults to 50000. `--env-file`, PG* variables and UHAI defaults
match the Sentinel-2 CLI. `--report` writes a new JSON file, never overwriting.
Only standard Python and the existing psycopg dependency are required.

Shared acquisition/product/grid/pixel catalogs are reused. The extraction
registry now permits one file to describe multiple acquisitions: identity is
`(provider, file_sha256, acquisition, grid)` with NULLS NOT DISTINCT. Original
full JSON is retained on each extraction. NULL grid means a geolocated swath;
Sentinel-2/Landsat observations still require matching non-null grid FKs.
The fixed platform catalog additionally seeds LANDSAT_8/9 and S3A/B.

`uhai.landsat_observation` stores raw ST_B10/ST_QA, float8 Celsius LST and
kelvin uncertainty, raw QA_PIXEL and generated decoded QA fields. Centres use
the existing source-grid pixel catalog. Source 30 m delivery sampling and
100 m thermal resolution are distinct and retained in metadata. ST_B10 zero
or -9999 is missing; ST_QA -9999 is missing but zero uncertainty is valid.
Kelvin/Celsius conversion, declared affine coordinates and every QA field
are verified against the delivered JSON; values are not calibrated twice.

`uhai.sentinel3_observation` stores acquisition-local row/col, native WGS84
centre (EPSG:4326), row_reference_at, raw LST/uncertainty, float8 Celsius LST,
kelvin uncertainty, confidence_in and generated boolean flags. No artificial
regular grid, fixed footprint or unique-coordinate constraint is introduced.
Repeated coordinates, cosmetic fill, duplicate flags, unfilled pixels,
clouds and night observations are retained. DN -32768 maps to NULL calibrated
values. Confidence 32 is both the declared missing code and unfilled bit;
raw codes including 40 (land + unfilled) are preserved, not zero-filled.
Row times refer to the producer sub-satellite reference, not exact pixel
sensing time; they may extend beyond granule start/end and are not clamped.

Every file, including all of its granules, is atomic. Counts and decoded
quality bits must agree with metadata. Duplicate acquisition/row/col is an
error; coincident swath centres are not. Compact per-acquisition bitmaps
detect duplicates; the supported shape limit is 200 million cells each.
Prior complete deliveries are skipped only after content/metadata validation;
conflicts and late errors roll back every write in the file. A global thermal
import advisory lock serializes these two CLIs; earlier committed files remain
committed when a later input fails. No partial-file resume is implemented.

`landsat_observation_completed` / `sentinel3_observation_completed` expose only
completed extractions. Corresponding `_accepted` views also require manual
scientific acceptance. Importers leave validation pending; they do not filter
clouds/copies or build a target/model. Product compatibility is checked by
database triggers and matching-grid foreign keys. No Landsat or SLSTR real
delivery was imported during development; rollback-only synthetic tests leave
no fixtures (sequences can advance).

Tests: `python -m unittest discover -s scripts/tests -p test_thermal_import.py -v`;
set `UHAI_TEST_DB=1` for rollback-only database coverage. Run the existing
`test_import_sentinel2.py` suite after changes to shared schema.


## Period catalog deliveries — 7 November 2026

The October 2025 – October 2026 delivery describes each product with one
period catalog JSON. The earlier per-file sidecar layout is still accepted;
CSV columns are the same in both.

```bash
D="/path/to/BigData/Satellite"   # the delivery folder
.venv/bin/python scripts/import_sentinel2.py --input "$D" --provider SIGEO --check-only
.venv/bin/python scripts/import_landsat.py --input "$D" --provider SIGEO --check-only
.venv/bin/python scripts/import_sentinel3.py --input "$D" --provider SIGEO --check-only
```

Sentinel-2 (`import_sentinel2.py` 1.1.0):

- Directories also discover `*_metadati.json` catalogs: one JSON describing
  every file of the period. Catalogs from other products in the same tree
  (Landsat, SLSTR) are skipped. Declared files are found by basename anywhere
  below the catalog directory (the declared folder may be renamed, e.g.
  `sentinel 2/`); duplicate basenames are an error. A single file needs
  `--metadata <catalog>`.
- Catalog-declared files that are absent locally are listed with status
  `missing`, and the run fails unless `--allow-missing` is passed.
- Catalogs declare no per-file SHA-256, byte count, request hash or
  `observation_id`. The importer hashes the gzip in a preflight pass (a local
  integrity baseline, noted in `validation_notes`), rehashes while streaming,
  stores `request_sha256` as NULL and takes `observation_id` from the CSV
  (constant within a file). It is filled on the acquisition if absent, and
  verified if already stored.
- Per-resolution `native_resolution_m`/`resampling` maps, `resampling_source =
  native` and `nearest_tie = right-below` are required. Calibration is per
  acquisition; SCL must be unscaled. Acquisitions listed as superseded fail.
- Element84 item IDs (`S2C_32TQP_20260407_0_L2A`) are accepted: tile code from
  the name, relative orbit NULL. Their calibration offset is 0 (the DN is
  already harmonized), whereas Planetary Computer items declare -0.1. Calibrated
  reflectances are comparable across providers; raw `*_dn` values are not.
- The full catalog JSON is stored on each extraction, as for thermal files.
  20 m stays `flagged`: the declared right-below nearest sampling has not been
  independently verified.

Landsat and SLSTR (`thermal_import.py` 1.1.0):

- `.csv.gz` inputs are read directly (the hash covers the gzip bytes). The
  sidecar is `<stem>_metadati.json` for both `x.csv` and `x.csv.gz`. In a
  directory, gzip wins over a plain sibling, and a delivery whose sidecar
  declares the other product is skipped.
- Landsat path 191 scenes arrive in EPSG:32633. Grids keep their native CRS
  (`satellite_grid.srid` 32632 or 32633), and the pixel trigger transforms
  centres to EPSG:32632. Other CRSs fail. Scene origins differ between
  acquisitions, so most scenes get their own grid and pixel catalog.
- SLSTR encodings may be keyed by `processing_baseline` (004/005). Baseline
  004 declares no confidence nodata; raw codes are preserved either way.
  `swath_shape` is per granule (1200–1203 rows). Platforms are compared case
  insensitively (`Sentinel-3A`/`sentinel-3a`). SLSTR duplicate detection uses a
  sparse per-granule set rather than bitmaps (>1,300 granules per file).
- Acquisitions listed under `sources[].superseded_processing` fail.

Offline checks run against the delivery on 7 November 2026 (nothing was
imported): SLSTR, the whole file (453,343 rows, 1,305 granules, every counter
matching); Sentinel-2, discovery of all 448 catalog entries (437 present, 11
declared files missing locally) plus full streaming of five representative
files (Planetary 10/20 m, Element84 10/20 m, `20251210_S2B_parte2_20m`);
Landsat, the whole file (41,046,240 rows, 96 scenes in EPSG:32632 and 32633,
every counter matching).

## QGIS territorial reference import

`import_qgis_reference.py` persists the reviewed original Arezzo QGIS references
as exact native-CRS polygons, with source hashes and separate 0/1/NoData states.
`verify_qgis_reference.py` reconstructs the source mask and checks every pixel.
Both use the existing QGIS GDAL/Python environment; see
[database/QGIS_REFERENCE.md](../database/QGIS_REFERENCE.md). No SUHI target or
model is generated by these commands.

## SUHI thermal availability audit

`audit_suhi_thermal_coverage.py --output data/reports/NEW_AUDIT` reads the database
without mutations and reports observed Landsat rural/urban coverage and SLSTR
rural-centre counts. `verify_suhi_thermal_coverage.py RUN` independently checks
artifact hashes and summaries with the Python standard library. No target
construction or model training is included. See
[coverage audit](../database/SUHI_THERMAL_COVERAGE.md).
