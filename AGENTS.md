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
- UI text, code identifiers, comments and documentation are written in
  **English**; conversation with the maintainer may be in Italian.
- Prefer clarity over cleverness: this repository is also a teaching artefact
  for an academic internship.

## Database decision — 2026-10-07 (supersedes older model descriptions)

- Fresh native ARM64 PostgreSQL 18/PostGIS with `imresamu/postgis:18-3.6-bookworm`.
- `staging.sir_station`, `sir_variable`, `sir_observation`, `sir_unit` preserve
  the original SIR values, units and complete contexts; scripts now target staging.
- `uhai` has `meteo_source`, `meteo_network`, `meteo_station` and `meteo_observation`.
  Observations contain temperature and humidity, one row per station/time.
- Operational temperature is always Celsius; normalize explicitly declared
  source units at import. Relative humidity is stored as percent.
- The old database volume was explicitly deleted. SIR was subsequently imported
  into staging on user request: 405 stations, 7 variables, 7 units, 735,411 observations.
  Source ident is NULL in every record, so all sir_station.external_id values are NULL.
  SIR operational promotion (`staging.import_sir()`) has been run: see "SIR operational
  import" below for the verified state. AirQino import populated 11 operational stations and 7,730 observations;
  454 invalid raw rows remain pending. Do not promote data or import additional sources
  until the user explicitly requests it.
- The meteo API and frontend read only the operational tables
  (`meteo_source`/`meteo_network`/`meteo_station`/`meteo_observation`), never
  `staging.*`. Selectable variables are a static backend catalog
  (`temperature` °C, `humidity` %) with an explicit column whitelist; every
  query considers only rows where the selected variable is not NULL. BUFR
  context/`reliable` parameters were removed. See backend/README.md.
- During schema modeling, keep one canonical, data-free initialization file:
  `database/init/01-schema.sql`, including import function definitions. Compose
  mounts only this file. Do not maintain migrations until the model stabilizes.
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
- MeteoHub v0.1 JSON Lines importer in `scripts/`, with atomic per-file loading.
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
  "Entire network" or "Area of interest" (AOI bounding box, only selectable
  once one exists), applied identically to the layer and to availability.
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
- Read-only temperature comparability audit in `scripts/analyze_temperatures.py`;
  generated HTML/JSON/CSV reports in ignored `data/reports/`. Cadence/coverage
  are diagnostic estimates, not nominal schedules or quality certification.
- Municipal boundaries from the optional imported `uhai.comu_geom` table: read-only
  `/api/v1/municipalities`, multipart grouping by municipality code, display-only
  simplification/reprojection, name search, Arezzo shortcut and shared map selection.
- No satellite data, no AI model, no AOI persistence.

## SIR staging unit conventions (operational values use Celsius)

- Resolve measurement units from WMO Codes Registry, BUFR Edition 4 Table B;
  never infer units from observed values.
- Keep the small reviewed catalog in `scripts/catalogs/` separate from importer
  logic; store only units/variables actually needed, not the whole Table B.
- Units are normalized in `uhai.meteo_unit`; variables reference them through
  `fk_meteo_unit`. `wmo_fxy` is generated from the preserved `Bxxxxx` code.
- Preserve decoded MeteoHub values in their original WMO units. Do not apply
  BUFR binary scale/reference transforms or display-unit conversions on import.
- Unsupported descriptors or conflicting existing units must fail explicitly;
  never silently relabel historical measurements.

## Measurement field naming

- `temperature`: operational air temperature, always in degrees Celsius.
- `humidity`: relative humidity, always in percent (0–100).
- `elevation`: station elevation, always in metres, in both staging and uhai.

Do not append unit suffixes to these field names. State their units in SQL
column comments, API descriptions and documentation. Original SIR observations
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
It does not change the station/observed_at uniqueness key.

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

Fresh initialization seeds no application data, including catalogs.
`staging.import_airqino` uses provider `CNR` / CNR and network `AQ` / AirQino. It looks up these
codes (creating absent catalog entries), never hardcodes numeric PKs, and uses
the resolved network FK for station lookup/insertion. The import has been run with confirmed Celsius, relative humidity percent and
observation-time semantics. It reads only `staging.meteo_airqino.loaded = 0`; successful
rows (including identical existing observations) increment `loaded`. Missing
timezones, NaN values and other invalid/conflicting input rows remain pending.
Unexpected database failures still abort the transaction.

A network's provider represents the current supplier. Changing it must not
be interpreted as rewriting historical import provenance; record that provenance
separately. An automated historical import log is not yet implemented.

SIR operational import: `staging.import_sir()` reads only pending `loaded = 0`
rows, promotes 2 m instantaneous temperature (K to Celsius) and relative humidity,
and merges missing fields per station/time without overwriting conflicts.
Provider/network are `MH` / MeteoHub and `SIR` / SIR Toscana. Internal station codes derive from coordinates, not absent
external IDs. Other variables/contexts remain pending.

SIR promotion has been run. State verified read-only on 2026-10-08:
- `staging.sir_observation`: 280,775 rows `loaded = 1` (all B12101 163,976 and
  B13003 116,799) and 454,636 rows `loaded = 0` (B13011 266,473, B11001 81,310,
  B11002 81,310, B10004 17,341, B13012 8,202), i.e. unsupported variables.
- `uhai`: 264 SIR stations (of 405 staging stations) and 163,977 observations,
  163,976 with temperature, 116,799 with humidity, 116,798 with both;
  observed 2026-08-01T00:00Z–2026-08-07T23:55Z; `registered_at` is NULL everywhere.
Do not re-run or extend the promotion unless the user explicitly requests it.
See `database/README.md` for identity limits and regression tests.

ITIS: `staging.import_itis` is installed; raw data are in `staging.meteo_itis`
with loaded already present. outtemp is Celsius. Source ITIS / ITIS G. Galileo
Arezzo and network ITIS / ITIS Arezzo are created. Confirmed on 2026-10-08: Plus Code FV7F+W8 Arezzo (full 8FMHFV7F+W8),
cell center longitude 11.8733125 / latitude 43.4648125, timezone Europe/Rome,
relative humidity percent, dataora is observation time. ITIS import completed on 2026-10-08: 1 station, 640,245 observations;
7,807 raw rows remain at loaded=0 (7,735 invalid measurements, 72 ambiguous/nonexistent
local timestamps). Do not substitute a fixed UTC offset for Italian civil time.
See database/README.md and scripts/tests/test_import_itis_sql.py.

AirQino correction (2026-10-09): the maintainer identified the previous dataset
as aggregated and manually deleted those operational observations. The new raw
table staging.meteo_airqino2 holds instantaneous Celsius/% readings in UTC.
Use staging.import_airqino2(), installed but not executed on real data. It reads
loaded=0 and creates missing CNR/AQ stations using smart_id and source coordinates.
New stations and observations are committed atomically; invalid input cannot
leave an orphan station.
Per explicit maintainer instruction, successful rows update station coordinates;
invalid/conflicting rows preserve both station and observation state. Do not
reimport the old aggregates. See database/README.md for counters and order policy.
