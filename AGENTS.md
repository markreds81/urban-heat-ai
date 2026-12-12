# AGENTS.md — guidelines for AI agents working on UHAI

This file is addressed to AI agents (and to humans working with them) that
contribute to the **Urban Heat AI (UHAI)** repository. Read it before changing
anything, and keep it up to date when the project's rules change.

## Project principles

- UHAI is an **incremental GIS and AI project**: it grows sprint by sprint.
- **Do not assume a data source is available** before having verified it
  (endpoint, credentials, licence, coverage, revisit time, resolution).
- **Do not confuse Land Surface Temperature (LST) with air temperature.** They
  are different physical quantities, measured by different instruments.
- **Do not automatically treat an LST map as a UHI map.** An urban heat island
  is a relative phenomenon and requires an explicit definition, a reference
  (rural/urban baseline) and a documented methodology.
- Clearly distinguish **observed data**, **derived data** and **model output**,
  in the code, in the UI and in the documentation.
- When the data pipeline is implemented, **preserve dataset provenance and
  metadata** (source, product ID, acquisition date, processing level, CRS,
  units, licence).
- Favour **reproducibility** of scientific processing: deterministic steps,
  recorded parameters, versioned inputs.
- **Do not introduce premature architecture or infrastructure.** No service,
  queue, container orchestration or cloud dependency without a concrete need.

## Development principles

- Frontend: **React + TypeScript + Vite**.
- GIS frontend: **OpenLayers**.
- Planned backend: **Python + FastAPI**.
- Planned database: **PostgreSQL + PostGIS**.
- Prefer **TypeScript strict** mode and explicit types on public boundaries.
- Avoid `any` unless genuinely justified; prefer `unknown` plus narrowing.
- Small components with a clear responsibility; no giant `App.tsx`.
- **Separate GIS logic from presentation** when reasonable: OpenLayers code
  lives in `src/map`, the React bridge in `src/hooks`, presentation in
  `src/components`.
- **Do not add dependencies without a concrete reason.** Prefer plain CSS and
  standard browser APIs over heavy UI frameworks.
- **Do not implement features that are not part of the current sprint**, even
  if they look easy; propose them instead.

## GIS principles

- **Always state the CRS** when it is relevant (code comments, types, docs, UI).
- **Do not assume every dataset uses EPSG:3857.** The map view uses Web
  Mercator; data may arrive in EPSG:4326, UTM zones or product-specific grids.
- Handle **coordinate transformations explicitly**; never rely on an implicit
  default projection.
- Pay attention to **units** in spatial operations (metres, degrees, pixels).
  Never compute an area in Web Mercator and present it as a real-world area:
  use geodesic functions (`ol/sphere` on the frontend, PostGIS `geography` on
  the backend).
- **Document the transformations** applied to data (reprojection, resampling,
  rescaling, cloud masking, unit conversion).
- **Do not alter original scientific data** without preserving provenance and
  the list of applied transformations. Keep raw and processed data separated.

## Working conventions

- Read the repository before writing: check what already exists and do not
  delete or overwrite existing material without a reason.
- Keep the change **scoped to the requested sprint**; report anything you left
  out and why.
- Verify before declaring work done: `npm install`, `npm run typecheck`,
  `npm run lint`, `npm run build` in `frontend/`.
- Do not change the Git remote configuration; **do not commit or push** unless
  explicitly asked.
- Keep `README.md` truthful: describe only what is implemented, keep future
  work in the Roadmap section.
- Do not invent scientific results, algorithms, accuracy figures or model
  performance.
- **Tutti i documenti del progetto devono essere prodotti e aggiornati in italiano**,
  inclusi README, documentazione tecnica, report e nuovi contenuti documentali
  in `AGENTS.md`. Questa regola sostituisce la precedente indicazione di
  scrivere la documentazione in inglese.
- Nella documentazione mantenere invariati dati, valori numerici, soglie,
  unità di misura, formule, comandi, blocchi di codice, identificatori, percorsi,
  nomi dei file, URL e riferimenti tecnici. Comandi e riferimenti tecnici
  rimangono in inglese; non tradurre i nomi definiti da codice, database,
  API o prodotti esterni.
- UI text, code identifiers and code comments remain in **English**;
  conversation with the maintainer is in Italian.
- Prefer clarity over cleverness: this repository is also a teaching artefact
  for an academic internship.

## Database decision — 2026-10-07 (supersedes older model descriptions)

- Fresh native ARM64 PostgreSQL 18/PostGIS with `imresamu/postgis:18-3.6-bookworm`.
- `staging.sir_station`, `sir_variable`, `sir_observation`, `sir_unit` preserve
  the original SIR values, units and complete contexts; scripts now target staging.
- `uhai` has `meteo_source`, `meteo_network`, `meteo_station`, the
  `meteo_variable`/`meteo_context` catalogs and the long `meteo_observation`
  (one row per station, variable and instant; see "Meteo long model" below).
- Every value is stored in its variable's unit (e.g. AIR_TEMP °C,
  REL_HUMIDITY %, ATM_PRESSURE hPa); normalize explicitly declared source
  units at import, never infer them from values.
- The old database volume was explicitly deleted. SIR was subsequently imported
  into staging on user request: 405 stations, 7 variables, 7 units, 735,411 observations.
  Source ident is NULL in every record, so all sir_station.external_id values are NULL.
  SIR operational promotion (`staging.import_sir()`) has been run: see "SIR operational
  import" below for the verified state. AirQino import populated 11 operational stations and 7,730 observations;
  454 invalid raw rows remain pending. Do not promote data or import additional sources
  until the user explicitly requests it.
- The meteo API and frontend read only the operational tables
  (`meteo_source`/`meteo_network`/`meteo_station`/`meteo_variable`/
  `meteo_context`/`meteo_observation`), never `staging.*`. Selectable
  variables come from `uhai.meteo_variable`, resolved by code with bound
  parameters; every query filters the variable first. Each observation
  exposes its context. BUFR context/`reliable` parameters are not API
  parameters. See backend/README.md.
- During schema modeling, keep the canonical initialization in
  `database/init/`: `01-schema.sql` (tables, sequences, indexes),
  `02-functions.sql` (functions, triggers, views, procedures) and
  `03-data.sql` (fixed source/network/variable/context rows as plain
  `INSERT INTO`, no populating functions). Compose mounts the directory. Do not maintain migrations until the model stabilizes.
  Legacy SQL under backend/tests/fixtures/legacy_sql is test-only reference material,
  not a supported upgrade path.

## Previous application state (before the database transition)

- Sprint 1 delivered: OpenStreetMap map, right sidebar, single polygonal AOI
  (draw / select / delete) and an AOI inspector with geodesic area.
- Local development PostGIS service with a persistent volume and the `uhai` database.
- Meteorological tables: `uhai.meteo_unit`, `uhai.meteo_station`, `uhai.meteo_variable`, `uhai.meteo_observation`.
- Database conventions: application tables in `uhai`; PK `pkid` (`int4`, or `int8`
  for observations); FK `fk_<referenced_table>`; explicit `<table>_seq` sequences
  with `DEFAULT nextval(...)` and column ownership.
- MeteoHub v0.1 JSON Lines importer in `importers/`, with atomic per-file loading.
- Observation identity includes both level pairs and the full time range.
- Python + FastAPI read API in `backend/` over stations/variables/observations,
  including a GeoJSON observations layer; see `backend/README.md`. It is
  read-only and has no AI/model code.
- Frontend meteorological observations layer (variable/context/instant
  selection, OpenLayers point layer, station detail, value-based legend)
  consuming that API; see README.md, "What the meteorological observations
  layer implements". No auto-refresh on pan/zoom.
- Temporal availability: `GET /api/v1/meteo/availability/buckets` (daily/
  hourly distinct-station/observation-count buckets) and `GET
  /api/v1/meteo/availability/instant` (exact-at vs. within-tolerance station
  counts), both requiring a full context like the layer; `/availability`
  also takes an optional `bbox`. See backend/README.md, "Temporal
  availability: buckets and instant summary". Frontend: Explore's "Data
  availability" calendar/hour grid/instant summary
  (`hooks/useAvailabilityCalendar.ts`), reacting to the in-preparation
  selection, never the applied layer.
- Geographic scope (`hooks/meteoReducer.ts`'s `ScopeMode`/`resolveScope`):
  "Entire network", "Area of interest" (AOI bounding box, only selectable
  once one exists) or "Around Arezzo" (`radius_km`, default 30, geodesic
  `ST_DWithin` from the fixed centre lon 11.88068 / lat 43.46276 EPSG:4326 in
  `backend/app/geo.py`, mirrored in `frontend/src/map/config.ts`; never
  replace that centre), applied identically to the layer and to
  availability. `bbox` and `radius_km` together are a 422. Responses echo
  the applied scope (`spatial_mode`, `bbox`, `circle`); the map outline of the
  circle follows the applied layer, not the typed radius.
  Redrawing/deleting the AOI while scoped to it surfaces as "Changes not
  applied" (or blocks loading if the scope becomes unusable), never silently.
- Station observation history in Details (`hooks/useStationObservations.ts`,
  `components/sidebar/StationObservationSection.tsx`): an explicit UTC
  From/To range and Load action over `/stations/{pkid}/observations`, using
  the *inspected* station's own variable/context. Paginates until complete
  or a client-side display cap, never truncating silently; plotted as
  unconnected points (`components/sidebar/StationObservationChart.tsx`, a
  small hand-rolled SVG, no charting library) - no line, no gap
  interpolation, since there is no verified nominal acquisition calendar to
  tell a real gap from irregular reporting.
- (Superseded) The former display-only Kelvin→Celsius conversion for
  `B12101` was removed with the operational model: values arrive in °C/%
  and are only formatted, never converted, in the frontend.
- Sidebar reorganized into Explore (per-layer visibility + collapsible
  controls) and Details (whatever is selected on the map) tabs; AOI actions
  moved to a map-overlaid toolbar. Selection (station/AOI) is unified in
  `hooks/useMapSelection.ts` - a single click hit-test across layers, not
  independent OpenLayers `Select` interactions - so a click hitting more
  than one element offers an explicit chooser. See README.md, "Sidebar
  organization: Explore and Details tabs".
- The map toolbar also has a "My location" button (`hooks/useGeolocation.ts`,
  `map/mapView.ts`) that recentres the view on the position from the
  browser's Geolocation API - client-side only, never sent to the backend.
- Read-only temperature comparability audit in `audits/analyze_temperatures.py`;
  generated HTML/JSON/CSV reports in ignored `data/reports/`. Cadence/coverage
  are diagnostic estimates, not nominal schedules or quality certification.
- Municipal boundaries from the optional imported `uhai.comu_geom` table: read-only
  `/api/v1/municipalities`, multipart grouping by municipality code, display-only
  simplification/reprojection, name search, Arezzo shortcut and shared map selection.
- No satellite data, no AI model, no AOI persistence.

## Meteo long model — 2026-10-10 (supersedes the wide model)

- `uhai.meteo_observation`: `fk_meteo_station`, `fk_meteo_variable`,
  `fk_meteo_context`, `observed_at`, `value` (NOT NULL, finite, within the
  variable's bounds via trigger), `registered_at` (nullable). Identity
  `(station, variable, observed_at)`; no row for missing values; zeros are
  valid. One context per station/variable series (enforced by the imports).
- `uhai.meteo_variable` (code, display_name, unit, description, valid_min/max,
  is_circular) and `uhai.meteo_context` (processing, period_seconds ending at
  observed_at, level_type, level_height in metres) are populated only by
  `database/init/03-data.sql`; imports look them up by code and never
  create or relabel them. Init seeds no stations or observations.
- Supported mappings (details and suspended fields in database/README.md):
  SIR B12101/B13003 at 2 m, B10004 at surface (Pa/100), B11001/B11002 at 10 m,
  B13011 [1,0,900] (15-min sum, kg m-2 = mm); AirQino2 temperature/humidity
  (instant, about 4 m above ground per the maintainer: INSTANT_4M, since
  2026-10-13); SkyTel temperature/humidity (instant, height unknown); ITIS outtemp/outhumidity (instant per the data
  owner - dataora is the measurement instant -, height unknown:
  INSTANT_UNKNOWN_LEVEL). B13012 fresh snow and all other ITIS columns stay in
  staging until their meaning, unit and interval are documented. Do not map a
  field from its name alone.
- Imports are set-based; `loaded` is incremented only when every available
  supported measurement of a row was inserted or identical; `p_replay => true`
  rereads all rows and never modifies staging. Source rows that disagree on
  one identity are conflicts: no row wins.
- `staging.import_airqino` (aggregated AirQino) is decommissioned and
  dropped; never reimport `staging.meteo_airqino`.
- The development database was rebuilt from staging on 2026-10-10 with
  `scripts/transition_meteo_long.py` (removed on 2026-10-11, in Git history; backup in ignored `data/backups/`):
  3,005,695 observations; all wide temperature/humidity values reproduced
  except 4 at two SMART270 instants where source rows disagree. Do not rerun
  promotions unless the user explicitly requests it.

## SIR staging unit conventions (operational values use Celsius)

- Resolve measurement units from WMO Codes Registry, BUFR Edition 4 Table B;
  never infer units from observed values.
- Keep the small reviewed catalog in `importers/catalogs/` separate from importer
  logic; store only units/variables actually needed, not the whole Table B.
- Staging units are normalized in `staging.sir_unit`; `staging.sir_variable`
  references them through `fk_sir_unit`. `wmo_fxy` is generated from the
  preserved `Bxxxxx` code. Operational units are the `unit` text column of
  `uhai.meteo_variable` (see "Meteo long model").
- Preserve decoded MeteoHub values in their original WMO units. Do not apply
  BUFR binary scale/reference transforms or display-unit conversions on import.
- Unsupported descriptors or conflicting existing units must fail explicitly;
  never silently relabel historical measurements.

## Measurement field naming

- Never use `name` as a column or field name in the project's models and
  application contracts (SQL tables, Pydantic models, API payloads,
  TypeScript types). Use `display_name` for a human-readable label; for any
  other meaning choose a specific descriptive name. This applies to fields the
  project defines, not to properties required by external formats or
  libraries (e.g. `package.json` `name`, HTML attributes, accessible-name
  queries) nor to raw source fields preserved in staging.

- Operational variables are catalog codes (`AIR_TEMP` °C, `REL_HUMIDITY` %,
  ...), not column names; their unit is `uhai.meteo_variable.unit`.
- `elevation` (station) and `level_height` (context): metres.

Do not append unit suffixes to field names. State units in SQL column
comments, the catalog, API descriptions and documentation. Original SIR observations
in staging retain their original catalog units; conversion to Celsius belongs
to the subsequent operational import, not to staging ingestion.

## Observation timestamps

- `observed_at`: the instant when the station observed the event.
- `registered_at`: the instant when the system to which the station belongs
  registered that event. This is **not** the UHAI ingestion timestamp.

Both fields use `timestamptz`. `registered_at` is nullable and has no default.
Copy it only when explicitly supplied by the source, preserving the instant
and normalizing its presentation to UTC. If unavailable, leave it NULL: do
not substitute the current time, the observation time or a file timestamp.
It is not part of the station/variable/observed_at uniqueness key.

Operational station naming: `uhai.meteo_station.code` is the source station
identifier, unique within fk_meteo_network. `display_name` is the readable
label. SIR staging keeps its original `external_id` field; do not rename it
implicitly when adapting the operational model.

## Operational provider and network hierarchy

`uhai.meteo_source` stores uppercase provider `code` (unique, enforced by a CHECK constraint) and `display_name`.
`uhai.meteo_network` references it through `fk_meteo_source`; network codes
are unique within a provider. `uhai.meteo_station` now references only
`fk_meteo_network`, with uniqueness on `(fk_meteo_network, code)`. The former
station `source` and `network` text columns no longer exist. All catalog PKs
are int4 with explicit owned sequences. Foreign keys prevent deleting referenced
providers/networks. SIR staging fields remain unchanged.

Fresh initialization seeds only the fixed providers/networks (MH/SIR, SKYTEL/STA,
ITIS/ITIS, CNR/AQ) and the variable/context catalog (`03-data.sql`). The
imports resolve them by code, never by hardcoded numeric PKs, and fail if
they are missing.
Unexpected database failures abort the transaction.

A network's provider represents the current supplier. Changing it must not
be interpreted as rewriting historical import provenance; record that provenance
separately. An automated historical import log is not yet implemented.

SIR operational import: `staging.import_sir()`; provider/network `MH` /
MeteoHub and `SIR` / SIR Toscana. Internal station codes derive from
coordinates (`SIR-` + MD5 of XDR EWKB), not absent external IDs. Staging
markers (verified 2026-10-08, unchanged by the 2026-10-10 replay): 280,775
rows `loaded = 1` (B12101, B13003) and 454,636 `loaded = 0` (B13011, B11001,
B11002, B10004, B13012); the long rebuild nevertheless imported every mapped
variable by replay, so a normal `import_sir()` would now mark those rows as
duplicates. See `database/README.md` for identity limits and regression tests.

ITIS: `staging.import_itis` is installed; raw data are in `staging.meteo_itis`
with loaded already present. outtemp is Celsius. Source ITIS / ITIS G. Galileo
Arezzo and network ITIS / ITIS Arezzo are created. Confirmed on 2026-10-08: Plus Code FV7F+W8 Arezzo (full 8FMHFV7F+W8),
cell center longitude 11.8733125 / latitude 43.4648125, timezone Europe/Rome,
relative humidity percent, dataora is observation time. ITIS import completed on 2026-10-08
(wide) and replayed into the long model on 2026-10-10: 640,221 AIR_TEMP and
640,245 REL_HUMIDITY observations, context INSTANT_UNKNOWN_LEVEL (corrected from
UNSPECIFIED on 2026-10-10 by a targeted update); 7,807 raw rows remain
at loaded=0 (no temperature/humidity, or ambiguous/nonexistent local times). Do not substitute a fixed UTC offset for Italian civil time.
See database/README.md and importers/tests/test_import_itis_sql.py.

AirQino correction (2026-10-09): the maintainer identified the previous dataset
as aggregated and manually deleted those operational observations. The new raw
table staging.meteo_airqino2 holds instantaneous Celsius/% readings in UTC.
Use staging.import_airqino2(); it was run by the maintainer (504,039 rows
loaded) and replayed into the long model on 2026-10-10 (499,010 AIR_TEMP and
499,010 REL_HUMIDITY, context INSTANT_UNKNOWN_LEVEL, moved to INSTANT_4M on
2026-10-13: sensors about 4 m above ground). It creates missing CNR/AQ
stations from smart_id and source coordinates; invalid input cannot leave an
orphan station. Per explicit maintainer instruction, station coordinates follow
the most recent non-ambiguous admissible reading of the whole staging table
(never ctid order or batch boundaries, so imports and replays converge);
discordant coordinates at the latest instant are counted as
coordinate_conflicts, and without a resolvable position an existing station
keeps its geometry while a new one is not created. Two SMART270 instants with disagreeing source rows stay conflicts. Do
not reimport the old aggregates. See database/README.md.

SkyTel (2026-10-11, reimported 2026-10-13): staging.meteo_skytel holds instantaneous readings of the
Weather Underground stations IARAREZZ2 and ITOSCANA327 (UTC, °C, %; maintainer).
staging.import_skytel() promotes them to SKYTEL / STA with context
INSTANT_UNKNOWN_LEVEL, maintainer-supplied station labels and the AirQino
coordinate rule. Rows with temperature and humidity both 0 are missing-value
placeholders and are rejected; every other value, anomalies included, is
imported as delivered. The hourly extract imported on 2026-10-11 was replaced
by a 5-minute extract, imported on 2026-10-13 with the single-statement
import_skytel: 2,121,779 rows loaded, 944 rejected, 4,243,552 observations,
2 stations (17,302,567 observations in total). Replacing it again requires an
explicit maintainer request (procedure in database/README.md).

## Scientific restart — 29 October 2026

- The previous file-based Landsat/SUHI experimental pipeline, trained models,
  generated datasets, diagnostic notebooks and SUHI API/frontend integration
  have been retired. Do not reinstate them as the basis for future work.
- The current priority is importing and normalizing satellite data in
  PostgreSQL/PostGIS. Resume ML only after the required normalized data are
  available, using the operational database as the authoritative input.
- Preserve existing importers, satellite schema, database contents and raw
  scientific originals. No database changes or new training are part of the
  retirement. Existing QGIS projects and territorial rasters remain in the Vault.
- Do not introduce intermediate ML experiments before the maintainer requests
  them within the new database-based workflow.

## Satellite persistence — 28 October 2026

The canonical initialization now defines six satellite tables in `uhai`:
`satellite_platform`, `satellite_acquisition`, `satellite_grid`,
`satellite_pixel`, `satellite_extraction`, and `sentinel2_observation`.
Only the S2A/S2B/S2C platform catalog is seeded. No satellite files have
been imported, and the direct Python importer is implemented (see below).

Acquisitions identify versioned source products; extractions identify
delivered files by provider and SHA-256. Preserve original CSV/gzip and JSON
outside PostgreSQL; retain the complete JSON in extraction metadata.
Corrected products/deliveries create new records, never silently overwrite
observations. The same delivery cannot be registered twice for one provider.

Grids describe full source tiles, not cropped extraction windows. Coordinates
use zero-based source row/column. Reconstruct the full-grid origin from crop
transform and source offsets, and leave unknown full dimensions NULL;
do not mistake the crop `shape` for full-tile dimensions. Initially only
north-up, unrotated projected grids in metres are supported. Grid fingerprints
use the documented canonical spatial definition, excluding source dimensions.
Pixel centres are constructed by a trigger and explicitly transformed into
EPSG:32632; supplied geometry must agree within 1 mm. Referenced grid
definitions are immutable. Pixel identity is `(grid, row, col)`.

Observations use one wide row per extraction/pixel. Composite foreign keys
enforce matching grids. DN uses int4, calibrated reflectance/indices use real;
non-finite values are rejected. Validity false requires NULL reflectance but
preserves the original DN. Validity NULL denotes an absent band (including
DN and reflectance); B03/B04/B08 validity is required. Missing is never zero.
Calibration and QA policy remain versioned in the extraction metadata.

Import completion and scientific acceptance are independent. The future
streaming importer must verify file hash, actual written counts, metadata,
sensor and grid consistency before marking completion. Completion constraints
check declared counters, not a full COUNT of observation rows. Partial loads
are excluded by `sentinel2_observation_completed`; the `..._accepted` view also
requires validation acceptance. These views do not choose among corrected
versions, remove water/clouds or construct an ML dataset. Explicit version and
feature-quality selection remains necessary. The provider-declared 10-to-20 m
nearest sampling must be verified before accepting 20 m deliveries.

No station FK is stored on satellite observations. Join meteorological
stations and readings using explicit spatial and temporal rules, preserving
measurement contexts. LST and air temperature are distinct quantities.
No ML experiment tables, Landsat observations, import automation or API
changes are included in this schema-only increment.


## Direct Sentinel-2 import — 28 October 2026

`importers/import_sentinel2.py` reads delivered CSV/gzip and adjacent JSON
directly into normalized `uhai` tables. No persistent or temporary staging
table is used. Python holds one bounded batch, a pixel-ID map and a compact duplicate bitmap
(one bit per crop cell; under 1 MB for these 10 m windows).
No real delivery was imported while developing this CLI.

```bash
.venv/bin/python importers/import_sentinel2.py --input /path/to/delivery --provider SIGEO --check-only
.venv/bin/python importers/import_sentinel2.py --input /path/to/delivery --provider SIGEO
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
Only psycopg from `importers/requirements.txt` is needed for database imports;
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

Tests: `python -m unittest discover -s importers/tests -p test_import_sentinel2.py -v`.
Set `UHAI_TEST_DB=1` for rollback-only PostgreSQL integration tests using the
configured connection. These consume sequence values but retain no fixtures.


## Direct Landsat and Sentinel-3 imports — 31 October 2026

Two CLIs use `importers/thermal_import.py` for bounded streaming, without staging:

```bash
.venv/bin/python importers/import_landsat.py --input /path/to/delivery --provider SIGEO --check-only
.venv/bin/python importers/import_sentinel3.py --input /path/to/delivery --provider SIGEO --check-only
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

Tests: `python -m unittest discover -s importers/tests -p test_thermal_import.py -v`;
set `UHAI_TEST_DB=1` for rollback-only database coverage. Run the existing
`test_import_sentinel2.py` suite after changes to shared schema.


## Period catalog deliveries — 7 November 2026

The October 2025 – October 2026 delivery describes each product with one
period catalog JSON. The earlier per-file sidecar layout is still accepted;
CSV columns are the same in both.

```bash
D="/path/to/BigData/Satellite"   # the delivery folder
.venv/bin/python importers/import_sentinel2.py --input "$D" --provider SIGEO --check-only
.venv/bin/python importers/import_landsat.py --input "$D" --provider SIGEO --check-only
.venv/bin/python importers/import_sentinel3.py --input "$D" --provider SIGEO --check-only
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


## Satellite data restart — 7 November 2026

- The 1 November database pilot reports and the August sample satellite data
  in the database (and its backup) were a test and have been deleted.
  The restored pilot code was subsequently removed. Do not restore or reuse
  retired ML programs or their results from Git history.
- `SIGEO` is the provider label of every satellite delivery (formerly recorded
  as `ALESSANDRO`, the same provider). Default collections are
  `SIGEO/SENTINEL2_L2A`, `SIGEO/LANDSAT_C2_L2SP`, `SIGEO/SENTINEL3_SLSTR_L2_LST`.
- The satellite tables were emptied on 7 November 2026 (platform catalog kept),
  to be reloaded from the October 2025 – October 2026 delivery.
- Maintainer clarification still valid for future modelling: AirQino, ITIS and
  SkyTel cover the urban study area and are the primary meteorological
  sources; SIR is additional regional context. Keep sensor contexts and
  heights separate. Constant ITIS and sparse SkyTel readings can encode
  spatial coverage rather than time-varying weather response.
- Any new ML work needs an explicit maintainer request (see "Scientific restart").


## Binding scientific correction and model deletion — 8 November 2026

The maintainer rejected and explicitly requested complete deletion of the LST
estimation v1. Its code, trained models, processed datasets, reports, dedicated
SQL views/function, tests and isolated environment have been removed. Do not
restore it from Git history, retain it as an experiment, reuse its predictions,
quote its metrics as project results or infer methodological decisions from it.

The modelling target is SUHI according to the previously agreed equation and
the rural-reference mask developed in QGIS. Recover and verify those exact
artifacts and definitions with the maintainer before preparing a new target or
training anything. Do not invent a rural baseline, reuse the municipality
boundary as a rural mask, or substitute LST estimation for SUHI prediction.
A prediction requires every input declared mandatory by the agreed model;
missing required inputs mean no prediction. Any separate missing-input method
requires explicit scientific agreement and independent validation.

Preserve original satellite/meteorological observations, importers, provenance
and QGIS scientific originals. The maintainer confirmed delivery checksums and
the Arezzo municipal boundary; these confirmations do not establish a rural
reference. Do not duplicate observation tables or materialize large datasets.
No replacement ML experiment is authorized by the deletion request.


## Original rural reference imported — 8 November 2026

The maintainer provided the original Arezzo QGIS project. The complete source
mask is preserved as provenance, but the maintainer subsequently clarified that
the operational rural reference is **only inside the municipality of Arezzo**.
The original exterior was a preparation margin, not part of the study domain.
Do not request additional exterior satellite coverage or use exterior rural cells.
`uhai.territorial_layer` / `territorial_feature` preserve four versioned source
layers in EPSG:3003. The mask source is
`worldcover_rural_elevation_filtered_arezzo.tif`: 55,325 rural 10 m cells,
with 27,667 centres inside and 27,658 outside the QGIS municipality.
Zero/excluded and NoData states are distinct and fully preserved. Its 12,528,376
pixel round trip matches exactly. See database/QGIS_REFERENCE.md for hashes,
source criteria, intermediate raster defects and replay/verification commands.
The 230–270 m elevation predicate is verified pixel-equivalent, not a recovered
processing log. The accompanying WorldCover document states
SUHII(x,t)=LST(x,t)-LST_rural(t); no time-dependent rural temperature or SUHI
series was computed by this import. Use the ordinary view
`uhai.suhi_rural_reference`, which intersects the original class-1 rural mask
with the municipal boundary: currently 82 features and 2.7664946777 square km.
It contains no positive-area portion outside the municipality. Original source
cells/NoData remain unchanged; no duplicate observation table is created.
The QGIS regional boundary and provider ISTAT 2026 boundary are not certified
geometrically identical, but this does not authorize expanding the study area.
Assess valid satellite coverage within the municipal rural reference. Earlier
exterior-request GeoJSON files and instructions are obsolete and were removed.


## Municipal rural thermal coverage audit — 8 November 2026

Read-only audit results are in database/SUHI_THERMAL_COVERAGE.md and ignored
data/reports/suhi-thermal-coverage-20261108-run02. All 96 Landsat scenes
geometrically cover ~99.91% of the adopted municipal rural mask. With source QA,
52 scenes cover >=80% of rural area and 49 cover >=80% of both rural and the
QGIS urban polygon. Adding uncertainty <=3 K gives 42/30 scenes; <=2 K gives 6/3.
These are sensitivity scenarios, NOT agreed final acceptance thresholds.
The pointwise SUHII equation does not automatically require 80% of the urban
polygon; that is an additional diagnostic. No rural temperature mean, SUHI
target, replacement LST model or scientific acceptance mutation was produced.
SLSTR gives QA-valid rural centres on 238 daytime / 221 nighttime UTC dates
(<=3 K), but without footprints this does not establish areal coverage or
pure-rural sensing. Do not equate these counts with validated SUHI dates.
The audit is repeatable using audits/audit_suhi_thermal_coverage.py and its
independent verifier. Source flags and input availability still need an explicit
operational rule before constructing SUHI or a complete model feature vector.


## Direct SUHI model authorization and implementation — 8 November 2026

The maintainer subsequently explicitly authorized creating and training SUHI
with all available complete inputs. `models/direct/` (formerly `suhi/`) is a fresh direct-SUHI pipeline,
not a restoration of the deleted LST experiment. The binding prohibition on
reusing that experiment remains. Target is same-acquisition Landsat LST minus
the area-weighted municipal rural mean; negative anomalies remain valid.
Protocol and results: models/direct/README.md. Core requires S2,
preceding daytime SLSTR, paired urban weather and static covariates; missing
inputs reject prediction. SIR is an explicit extended contract, never fallback.
Layer 5 AREZZO_STATIC_COVARIATES_100M registers 38,479 derived cells with hashes;
original four QGIS layers and raw observations are unchanged. Adopted uncertainty
<=3 K, >=80% rural purity/reference coverage and 100 m resolution are provisional
study decisions fixed before scores, not universally validated thresholds.
380,536 complete cells/30 dates; core test MAE 2.044 °C, RMSE 2.673 °C on seven
dates (April/June/July only). Strong positive SUHI is substantially underestimated.
The SIR headline 1.569 °C uses a different cohort; matched core is 1.559 °C, so
do not claim SIR improvement. Test results are now inspected: any further tuning
requires acknowledging reuse or obtaining a new independent holdout. No LST or
rural mean as predictor, no imputation, no continuous annual availability claim.


## Modello SUHI in due componenti (A + B) — 10 novembre 2026

Su richiesta del maintainer, il target concordato viene scomposto in modo
esatto: `SUHI(x,t) = A(x,t) + B(t)`, con `A = LST − mediana comunale LST` e
`B = mediana comunale − LST_rurale`. La pipeline diretta (oggi `models/direct/`) resta
invariata come baseline. Il riferimento rurale adottato non cambia; va
rivalutato solo dopo i risultati e su richiesta del maintainer.

- Codice: `models/ab/spatial_*.py` (componente A) e `models/ab/intensity_*.py`
  (componente B e ricomposizione); test in `models/tests/test_spatial.py` e
  `test_intensity.py`. Documentazione e risultati: `models/ab/README.md`.
- Ambiente unico `models/.venv` (Python 3.11, `models/requirements.txt`,
  XGBoost/SHAP, rasterio/pyogrio/shapely); vedere «Riorganizzazione dei
  modelli — 12 dicembre 2026».
- Regole fissate prima dei punteggi: scene con ≥80% delle celle comunali
  valide (33 su 96), composito Sentinel-2 ±15 giorni (B03/B04/B08 a 10 m,
  B11/B12 a 20 m nativi), CV spazio-temporale diagonale per A (blocchi di
  8 giorni e di 3 km, buffer 500 m, embargo 24 h), leave-one-block-out per B,
  iperparametri fissi. Nessuna imputazione.
- Predittori di A solo di superficie e terreno; predittori di B solo di
  scena (Sentinel-2 rurale/comunale, fase solare e annuale; meteo urbano
  solo come ablazione). Nessuna LST o riferimento rurale come predittore.
- Il primo run (senza suffisso `-run02`) aveva righe e colonne Sentinel-2
  scambiate ed è marcato `INVALIDATO.md`: non usarlo. Il builder ora si ferma
  se il supporto Sentinel-2 copre meno del 95% delle celle comunali.
- Risultati `-run02`: A, MAE per data fuori fold 1,15 °C (Random Forest),
  contro 3,70 dell'anomalia zero; B, MAE 1,31 °C (Ridge S2, 33 scene);
  SUHI ricomposto 1,60 °C. Sulle stesse 20.027 celle e 6 date del test del
  modello diretto: 1,62 contro 2,09 °C (MAE per data). Quel test era già
  stato ispezionato e A + B usa Sentinel-2 successivo alla scena: non
  presentarlo come prova su dati mai visti.
- B è dominato dallo stato dei campi del riferimento rurale (correlazione
  0,85 con il loro NDVI); il database operativo non contiene precipitazioni.
  Sigeo non dispone di dati su edifici o impermeabilizzazione.
- Sensibilità del riferimento rurale (`models/ab/reference_sensitivity.py`, run
  `suhi-reference-sensitivity-20261110`), solo varianti interne al comune:
  d'estate la SUHII urbana è −0,8 °C con il riferimento adottato e +7,1 °C con
  il riferimento "non urbano e non d'acqua"; in primavera le due concordano
  (+4/+5 °C). Il filtro di quota 230–270 m è quasi ininfluente; la variante
  "tutti i campi" non raggiunge la copertura dell'80% per frammentazione
  (massimo 76,8%). La variante intermedia richiesta dal maintainer (non
  urbano e non d'acqua, ≥500 m dall'edificato, 230–270 m; run
  `suhi-reference-sensitivity-20261110-run02`) è per il 76% agricola e dà
  +0,15 °C in estate (mediana −0,67), +4,2 °C in primavera.
- **Decisione del maintainer (10 novembre 2026): resta il riferimento rurale
  adottato** (`uhai.suhi_rural_reference`, media pesata per area). Le altre
  varianti sono solo analisi di sensibilità da riportare nella tesi, non
  alternative operative.
- Web GIS (10 novembre 2026): sezione «Surface urban heat island» in Explore
  con mappe per data di LST, A e SUHI osservati, A e SUHI del modello e SHAP
  per gruppo. Le mappe sono file prodotti da `models/ab/export_maps.py` (XGBoost
  in cross-fitting temporale; MAE medio di A 1,18 °C) e serviti in sola
  lettura da `/api/v1/suhi/maps*` tramite `UHAI_SUHI_MAPS_DIR`, con verifica
  SHA-256; non vanno caricate nel database. La griglia EPSG:32632 è
  riproiettata da OpenLayers tramite proj4 (`frontend/src/map/suhiLayer.ts`).
  Ogni layer dichiara se è osservato, derivato, modello o spiegazione.
- Covariate urbane ISPRA (10 novembre 2026): carta del consumo di suolo 2025
  (`SC_2025_RDN_v8.tif`, EPSG:7794, CC BY 4.0 IT), scaricata con
  autorizzazione del maintainer nel Vault (`data/ispra/raw/`), con classi
  della legenda ufficiale. `spatial_static.py --ispra` aggiunge suolo
  consumato, edifici, superfici pavimentate e il loro contesto
  (`suhi-a-static-20261110-run02`); `spatial_ablation.py` confronta i
  feature set sulle stesse righe. Risultato: nessun miglioramento (differenze
  ≤0,005 °C su tutte le celle, IC 95% che contengono lo zero): il modello
  di riferimento resta `base`. Copernicus HRL Imperviousness 2024 richiede
  il download da parte del maintainer (account); non è ancora integrato.
- Altezze (11 novembre 2026): il LiDAR regionale 2019–2021 è "solo per enti
  pubblici" e non va usato. Si usa il DSM 2021 fotogrammetrico della Regione
  Toscana (1 m, CC BY 4.0): 74 fogli scaricati con autorizzazione dal link
  della scheda ufficiale (`data/dsm2021/raw/`, manifesto SHA-256 in
  `data/dsm2021/download_manifest.json`; 299024 non disponibile).
  `models/ab/heights.py` calcola altezza media, volume edificato (ISPRA 111) e
  volume arboreo (WorldCover 10) da DSM − DTM 10 m (`suhi-a-static-20261111`).
  Ablazione `suhi-a-ablation-heights-20261111`: Random Forest invariato
  (−0,002 °C), XGBoost −0,018 °C; il guadagno viene dal volume arboreo,
  che sostituisce la copertura arborea. Il modello di riferimento resta `base`.


## Revoca del rifiuto della stima LST e adozione dell'ipotesi 2 — 12 novembre 2026

- Il maintainer revoca il rifiuto dell'8 novembre 2026 sulla stima della LST:
  stimare la LST a scala fine è di nuovo un obiettivo ammesso. La regola "non
  sostituire la stima della LST alla previsione della SUHI" non è più
  vincolante; la SUHI resta un prodotto derivato dalla LST con il riferimento
  rurale adottato (`uhai.suhi_rural_reference`, media pesata per area).
- Il codice, i modelli e le previsioni della LST v1 cancellati non vanno
  ripristinati dalla cronologia Git: il nuovo lavoro riparte da un protocollo
  scritto e approvato prima dell'esecuzione.
- Si adotta la proposta del documento `Analisi ipotesi modello.md` del Vault,
  concordata con i responsabili Sigeo: **ipotesi 2** (stima ML della LST a
  100 m da LST Sentinel-3 e covariate fini) come modello principale,
  **ipotesi 1** (calibrazione lineare Sentinel-3 → Landsat aggregato) come
  baseline. Domanda di ricerca: in quale misura covariate territoriali e un
  modello ML migliorano, rispetto alla calibrazione intersensore, la stima
  della LST a scala fine su date non usate in addestramento.
- La prima parte di quel documento è una conversazione con un chatbot: i
  valori di accuratezza e i parametri fisici che contiene non sono verificati
  e non vanno citati come risultati o riferimenti.
- I modelli diretto e A + B restano analisi esplorative già eseguite sulle
  stesse 33 date: vanno dichiarati come tali, non presentati come ipotesi
  iniziali. Le date sono già state esaminate.
- Le stazioni restano un riscontro qualitativo, mai una verità a terra della
  LST. Modello LST → temperatura dell'aria, kriging, multi-city e reti
  neurali restano fuori dallo studio.
- Contesto: Sigeo sostiene il percorso di studi del maintainer per acquisire
  competenze di AI e Machine Learning riutilizzabili nei propri progetti; la
  tesi va valutata come lavoro di data science applicato alle isole di calore.


## Esito dell'esperimento dell'ipotesi 2 — 12 novembre 2026

- Protocollo `models/lst_fusion/PROTOCOLLO_IPOTESI_2.md` (commit 19c1538, chiarimenti
  14c4b64, codice 7092404, tutti precedenti all'esecuzione). Run:
  `lst-fusion-phase0-20261112`, `lst-fusion-dataset-20261112`,
  `lst-fusion-model-20261112`. Fold verificati identici al modello A
  (237.144 righe di test, nessuna differenza).
- Fase 0: tutte le 33 date con Sentinel-3 su ≥91% delle celle comunali; la
  consegna SLSTR è ritagliata sul comune.
- MAE per data della LST: M0 calibrazione 3,32 °C, M1 Ridge 2,78, M2 Random
  Forest 4,47, M3 XGBoost 5,38, M4 4,58. Verdetti a regola fissata (Holm
  0,05): M1 contro M0 **conferma** (Δ 0,54 °C); M2 contro M1 e M3 contro M1
  **smentita** (Δ −1,69 e −2,60 °C).
- Diagnosi a posteriori, non parte delle regole: gli alberi descrivono meglio
  la distribuzione entro la scena (correlazione mediana entro data 0,95
  contro 0,86 del Ridge) ma sbagliano il livello della scena (errore medio
  assoluto del livello per data 4,3–5,2 °C contro 1,9). Predittori costanti
  entro la data (`solar_elevation`, `s3_offset_s`) identificano la data e
  permettono agli alberi di memorizzare il livello delle date di
  addestramento. Qualsiasi variante che ne derivi è esplorativa e richiede
  un nuovo protocollo.
- SUHI ricavata (secondaria): M2 1,97 °C, M3 2,19, M1 2,71 per data; non
  confrontabile direttamente con A + B (righe e stimatore del riferimento
  diversi).
- Test esterno (paragrafo 13 del protocollo, commit e20e25e e 5b9ad58,
  precedenti all'esecuzione; run `lst-fusion-external-dataset-20261112` e
  `lst-fusion-external-test-20261112`): 16 scene Landsat parzialmente
  nuvolose mai usate da alcun modello, 200.800 celle. Modelli addestrati una
  sola volta sulle 33 date. MAE per data: M0 3,84 °C, M1 2,45, M2 4,31,
  M3 4,93, M4 3,75. Verdetti identici alla validazione incrociata: M1 contro
  M0 conferma (Δ 1,38 °C), M2 e M3 contro M1 smentita (Δ −1,86 e −2,48).
  Descrittivo: M1 non peggiora vicino alle nubi (2,50 entro 300 m contro
  2,48 oltre) e ha un bias medio di +1,17 °C; gli alberi peggiorano
  soprattutto in inverno e primavera (M3 fino a 10,5 °C il 11 gennaio 2026),
  mentre in estate e autunno sono vicini o migliori di M1. Modello di
  riferimento per la LST: M1.


## Mappe dell'ipotesi 2 nel Web GIS — 13 novembre 2026

- `models/lst_fusion/export_lst_maps.py` (run `lst-maps-20261113`, file non nel database)
  esporta la raccolta `lst-sentinel3` con il modello M1, senza modifiche al
  modello: 205 giorni, cioè le 33 date Landsat (stime con la data esclusa
  dall'addestramento, non i luoghi; LST e SUHI osservate accanto) e 172 giorni
  senza Landsat utilizzabile (M1 addestrato una volta sulle 33 date, come nel
  test esterno). 191 giorni con Sentinel-3 sono esclusi per copertura < 80%.
- Ora di riferimento delle mappe: 09:53:18 UTC, mediana delle acquisizioni
  della coorte; elevazione solare e scarto Sentinel-3 sono calcolati rispetto
  a quell'ora e si usano solo granuli entro ±60 minuti, come in addestramento.
  Il conteggio di 179 giorni mappabili era senza questo vincolo.
- SUHI stimata = LST stimata meno riferimento rurale stimato (media pesata per
  area di cella), solo se le stime coprono ≥80% del riferimento (non in 11
  giorni). Avvisi per i giorni invernali e per quelli senza Landsat.
- Backend: `/api/v1/maps*` serve le raccolte `lst-sentinel3` (principale,
  `UHAI_LST_MAPS_DIR`) e `suhi-ab` (esplorativa, `UHAI_SUHI_MAPS_DIR`,
  formato originale adattato); `/api/v1/suhi/maps*` resta invariato.
  Frontend: selettore della raccolta nella sezione «Surface temperature and
  SUHI». Le mappe di M1 mostrano in parte i blocchi dei pixel Sentinel-3.


## Riorganizzazione di `scripts/` — 12 dicembre 2026

- `scripts/` è stata rinominata `importers/`: contiene solo il codice che
  carica dati nel database (MeteoHub, Sentinel-2, Landsat, Sentinel-3,
  riferimenti QGIS), il catalogo WMO e i test degli importer e delle funzioni
  SQL di promozione da staging. Non si usa `import/` perché `import` è una
  parola riservata di Python.
- Gli audit in sola lettura (`analyze_temperatures.py`,
  `audit_suhi_thermal_coverage.py`, `verify_suhi_thermal_coverage.py`) e il
  loro test sono in `audits/`. `audits/audit_suhi_thermal_coverage.py` importa
  `load_env` da `importers/`; `models/shared/common.py` aggiunge entrambe le
  cartelle a `sys.path`.
- I riferimenti storici a `scripts/` (rapporti già generati, protocolli
  datati come `models/lst_fusion/PROTOCOLLO_IPOTESI_2.md`, cronologia Git) restano
  invariati.
- Gli importer QGIS usano rasterio/pyogrio/shapely (versioni in
  `importers/requirements.txt`, uguali a `models/requirements.txt`). La
  documentazione non deve indicare percorsi o applicazioni specifici di un
  sistema operativo.
- Il test di sincronizzazione del catalogo (`test_meteo_units.py`) usa il
  database usa e getta dello schema canonico, non più le fixture
  `backend/tests/fixtures/legacy_sql`.


## Riorganizzazione dei modelli — 12 dicembre 2026

- **La tesi è il riferimento principale** (`Tesi finale.odt`): numeri, nomi e
  verdetti del repository vanno allineati a essa. Numerazione delle ipotesi
  come nella tesi: ipotesi 1 = calibrazione intersensore M0 (baseline),
  ipotesi 2 = M1–M4 con covariate (M1 Ridge = modello operativo).
- `suhi/` è stata rinominata `models/`, organizzata in sottocartelle per
  pipeline: `lst_fusion/` (modello principale, capitoli 4–6 e 8), `ab/`
  (scomposizione A + B, sensibilità, ablazioni; paragrafi 7.2–7.4), `direct/`
  (modello diretto, paragrafo 7.1, e griglia statica a 100 m), `shared/`,
  `thesis/` (pacchetti di figure e tabelle), `tests/`. Gli script si eseguono
  come moduli dalla radice: `models/.venv/bin/python -m models.<cartella>.<script>`.
  `models/run_all.sh <tag>` riesegue l'intera catena; i pacchetti per la tesi
  leggono i run con `--tag`. Mappa completa in `models/README.md`.
- **Ambiente unico** `models/.venv` (Python 3.11, `models/requirements.txt`
  con versioni fissate). Non si usa più il Python di un'applicazione GIS:
  `suhi/python.sh` è stato rimosso e ogni uso di `osgeo` è stato sostituito da
  rasterio, pyogrio e shapely (le loro wheel includono GDAL/GEOS/PROJ). La
  media per area (`warp_mean`) è risultata identica bit per bit alla versione
  `osgeo`; la griglia statica registrata e i layer QGIS importati si
  ricostruiscono identici (`--check-only`, replay dell'importer).
- `PROTOCOLLO_IPOTESI_2.md` è stato spostato senza modifiche; i percorsi
  `suhi/...` al suo interno sono storici. Non modificarlo.
- Tutti i run della tesi sono stati rieseguiti con tag `20261212` nel nuovo
  ambiente; il confronto con i run precedenti è in
  `models/RICALCOLO_20261212.md`. Se un ricalcolo cambia un verdetto della
  tesi, fermarsi e discuterne con il maintainer.
