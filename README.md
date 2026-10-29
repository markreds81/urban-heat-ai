> **Database transition (2026-10-07):** fresh PostgreSQL 18/PostGIS on native
> ARM64, SIR data imported into `staging` (405 stations, 735,411 observations),
> and the Celsius model in `uhai`, with provider/network catalogs, 11 AirQino stations and 7,730 observations. The meteo API still needs adaptation to
> this model; the feature descriptions below describe the preceding application
> version. See [database setup](database/README.md) before starting the API.

# Urban Heat AI (UHAI)

**UHAI** (*Urban Heat AI*) is an experimental project about the identification
and analysis of **Urban Heat Islands (UHI)** starting from geospatial,
satellite, climate and environmental data.

The long-term goal is a map-centric **Web GIS platform** where geospatial layers
and analysis tools can be combined, and where machine learning / AI models can
later support the study of urban heat phenomena.

The project is developed as part of a university internship for a Master's
programme in AI Engineering. It is **experimental and academic**: it does not
produce validated scientific results and is not an operational service.

## Data sources

MeteoHub v0.1 JSON Lines exports can be imported locally, including the tested
SIR Toscana export. Automatic download and Web GIS integration are not implemented.

The following additional sources are *planned* and still to be studied:

- **Sentinel-2** (Copernicus) — multispectral optical imagery.
- **Sentinel-3** (Copernicus) — SLSTR thermal observations.
- **Landsat 8** (USGS/NASA) — thermal infrared bands.
- **Climate and environmental data** from public bodies such as ARPA.

## Technology stack

| Area | Technology | Status |
| --- | --- | --- |
| Frontend | React + TypeScript + Vite | in use |
| GIS frontend | OpenLayers | in use |
| Backend | Python + FastAPI | read API implemented |
| Database | PostgreSQL + PostGIS | local development service |

## Current status

Sprint 1 delivered a first working prototype of the Web GIS interface. A
local PostGIS development service holds imported station observations
(source → network → station → observation), exposed read-only by a
Python/FastAPI backend. The frontend now consumes that backend: a
**meteorological observations layer** lets a user pick a variable of the
operational catalog (air temperature, relative humidity, station pressure,
wind speed/direction, 15-minute precipitation) and a UTC reference instant, load a
GeoJSON point layer onto the OpenLayers map, and inspect one station's
observation on click. The sidebar is organized as two tabs, **Explore**
(layer management) and **Details** (whatever is currently selected on the
map), prepared to grow into a general Web GIS shell for future layer and
detail types. There is no automatic satellite acquisition. An offline single-scene SUHI ML
prototype is implemented in `ml/suhi_ml.py`; the 7 August 2026 scene has been
acquired with QA and a first model has been fitted with spatial holdout. See [method and run instructions](ml/README.md).

### Sidebar organization: Explore and Details tabs

- **Explore**: one section per layer (currently OpenStreetMap, municipal
  boundaries, the meteorological observations layer and the SUHI
  spatial-test experiment), each with an independent visibility
  toggle and, where there is anything to configure, an expand/collapse
  toggle for its controls — collapsing the controls never hides the layer
  on the map, and hiding the layer never collapses its controls.
- **Details**: shows exactly one thing at a time for whatever is selected
  on the map — a station, an Area Of Interest, or (if a single click hits
  more than one of them) a compact chooser to disambiguate which one to
  inspect, never guessing based on the order two separate map interactions
  happened to fire in. A short prompt is shown when nothing is selected.
  Selecting something on the map (or finishing an AOI drawing) switches to
  this tab automatically.
- Both tabs stay mounted at all times (only hidden via the standard HTML
  `hidden` attribute, following the WAI-ARIA tabs pattern, with keyboard
  arrow-key navigation between them): switching tabs, or expanding/
  collapsing a layer's controls, never recreates the map, never reloads
  data, and never loses an in-progress filter, the loaded layer or the AOI.
- The Area Of Interest draw/cancel/delete actions, plus a "My location"
  button that centers the map on the current position from the browser's
  Geolocation API, live in a small toolbar overlaid on the map itself (top
  right, clear of OpenLayers' own zoom and attribution controls), not in
  the sidebar.

### What Sprint 1 implements

- React + TypeScript + Vite frontend, started locally with a single command.
- Map-centric layout: header, full-height map, **sidebar on the right**
  (Explore/Details tabs, see above).
- OpenStreetMap background layer rendered with OpenLayers, initial view over
  central Italy, managed in Explore's "Base map" section.
- Area Of Interest (AOI) tool, in a small toolbar overlaid on the map: draw a
  polygon, select it by clicking it on the map, delete it, draw a new one.
  One AOI at a time.
- AOI detail in the Details tab: geometry type, number of vertices,
  **geodesic** area (m²/km², computed with `ol/sphere`, not as planar Web
  Mercator area), bounding box and centre in EPSG:4326.

### What the meteorological observations layer implements

- In Explore's "Meteorological observations" section (expandable/
  collapsible independently of the layer's own visibility toggle): variable
  selection from the operational catalog (air temperature by default),
  with the selected variable's overall data extent (observation count and
  first/last UTC instant), a UTC reference instant (initially suggested from
  the latest observation of that variable, never overriding a manual
  choice), a maximum age tolerance (presets **Exact**, **15 min**,
  **30 min**, **1 h**, or **Custom** for a free-form value, with the same
  validation regardless of how it was set; **15 min** by default), and an
  explicit **Load/Refresh
  layer** action.
- A **"Changes not applied"** notice appears the moment the controls above
  differ from what is actually loaded on the map, and disappears again once
  a load applies them - it is never possible to mistake an in-progress
  filter change for what is displayed.
- The variable list (code, display name, unit) comes from the backend's operational
  catalog (`uhai.meteo_variable`, via `/api/v1/meteo/variables`); the
  frontend does not hardcode it. Every query - layer, availability,
  calendar, instant counts, history - considers only observations of the
  selected variable (the long model stores no row for a missing value).
- Every observation carries its **measurement context** (temporal
  processing and level, e.g. "Instantaneous, 2 m above ground" or
  "Accumulated over 15 min ending at the observed time"). The legend lists
  the contexts of the loaded stations and warns when they differ; the
  station detail shows its own. An accumulation is never presented as an
  instantaneous value, and an undocumented height is said to be undocumented.
  Switching variable cancels a layer load still in flight and discards late
  responses for the previous variable.
- A dedicated OpenLayers `VectorLayer`, reprojecting the backend's
  EPSG:4326 GeoJSON into the map view's EPSG:3857 explicitly on read.
  Reloading replaces its features without recreating the map or any other
  layer/interaction.
- Click a station to see its detail in the **Details** tab: name and code
  (unique within its network), source and network (readable name and code),
  elevation in metres, EPSG:4326 coordinates, the displayed variable with
  value, unit and measurement context, the observation instant, the instant the source system
  registered it (when the source supplies it), and the age relative to the
  requested instant. All times are UTC and labelled so; an absent value
  (e.g. unknown elevation or registration time) reads "Not available",
  never zero or an invented value. Closing it and
  clicking the very same station again reopens it immediately. The detail
  closes itself, or updates to the same station's new value, when the layer
  is reloaded and that station is no longer (or still) present.
- Values are shown exactly as the backend returns them, in the unit of
  their variable (°C, %, hPa, m/s, °, mm) - with numeric formatting only
  (`frontend/src/utils/unitDisplay.ts`). There is no unit conversion
  anywhere in the frontend.
- A simple linear colour scale (not a heatmap or interpolation) over the
  currently loaded values, with a legend reporting variable, unit and the
  loaded min/max. Circular quantities (wind direction) get no colour scale,
  since a linear one would place 359° and 1° at opposite ends.
- Distinct, explicit states for backend-unavailable, HTTP failures
  (including invalid parameters), loading, and an empty result; a failed
  reload keeps the previous layer visible and says so, rather than
  discarding it or showing a partial result as complete.
- OpenStreetMap and every AOI tool keep working exactly as before, including
  with the backend stopped.
- **Geographic scope**: "Entire network", "Area of interest" (only
  selectable once an AOI is drawn) or "Around Arezzo", applied consistently
  to the layer *and* to the data-availability calendar/summary below - never
  to only one of them. The AOI option always uses its **bounding box**,
  labelled as such (not an exact filter on the drawn polygon). Redrawing or
  deleting the AOI while it is the active scope is never silent: it surfaces
  as "Changes not applied" (and blocks reloading if there is no longer an
  AOI to scope to) until the user explicitly reloads.
- **Around Arezzo**: stations within **Radius (km)** (default 30, decimals
  allowed, greater than 0 and at most 1000) of the conventional centre of
  Arezzo - longitude 11.88068, latitude 43.46276, EPSG:4326 - border
  included. The filter is computed by the backend with PostGIS
  `ST_DWithin` on `geography` (geodesic distance on the WGS84 spheroid, not
  a road distance; see `backend/README.md`, "Geographic scope"). An invalid
  radius is reported next to the field and blocks every request using it.
  Changing the radius or the mode only marks "Changes not applied": the
  points, the summary ("Within 30 km of Arezzo") and a dashed outline of the
  circle keep describing the last successful load until Load/Refresh. The
  outline is drawn from the scope echoed by the backend, as a geodesic
  circle reprojected explicitly to EPSG:3857; it is indicative (the
  backend filter is authoritative), cannot be selected or edited, does not
  intercept clicks, and never moves or zooms the map. Switching between the
  three modes keeps both the drawn AOI and the typed radius.
- **Data availability**: a navigable UTC calendar for the displayed month
  (day cells) and, once a day is picked, its 24 UTC hours - both coloured by
  *distinct station count* (never observation count alone), with the same
  numbers also given as text/title/aria-label so nothing depends on colour
  alone. Clicking an hour sets the reference instant to its start *without*
  loading the layer. Below it, an instant summary distinguishes "exactly at
  this instant" from "anywhere within the current tolerance, including
  exact matches" - two different questions that are never merged into one
  count. All of this reacts to the in-preparation selection (variable,
  instant, tolerance, scope), independently of whatever is actually
  loaded on the map. See `backend/README.md`, "Temporal availability", for
  the exact semantics and the endpoints behind it.
- **Observation history** (Details, for the inspected station): an explicit
  UTC "From"/"To" range and a Load action over
  `/stations/{pkid}/observations`, using the variable of the layer that
  opened the detail (not Explore's in-preparation filters). Handles pagination without
  truncating silently - it keeps fetching pages until complete or until a
  client-side display cap is hit, in which case it says so and asks for a
  narrower range rather than showing a partial series as complete. Plotted
  as unconnected points (no line, no interpolation across gaps) in a small
  hand-rolled SVG chart, plus the same data as a plain table (with the
  source registration time, when available).

### What is not implemented yet

WMS/WMTS services, automatic data acquisition, LST/UHI computation in the
Web GIS (the only satellite-derived layer is the offline single-scene SUHI
experiment below), validated AI models, AOI persistence, and any spatial or
temporal interpolation/sampling (the calendar and station chart show
exactly what was observed, never a filled-in or resampled series).

## Backend read API

A Python + FastAPI backend under [`backend/`](backend/README.md) exposes
read-only endpoints over the operational meteorological tables
(source → network → station → observation) already imported into PostGIS, including the GeoJSON point layer
(`/api/v1/meteo/layers/observations`) the frontend's meteorological
observations layer consumes. See [`backend/README.md`](backend/README.md)
for setup, configuration, the full endpoint list, the GeoJSON contract, the
per-variable selection rules, and example calls against real data.
It is a plain observed-data read API: no LST/UHI computation, no AI/model
code, no write endpoints.

## Repository structure

```text
urban-heat-ai/
├── frontend/            # React + TypeScript + Vite Web GIS client
│   ├── public/
│   ├── src/
│   │   ├── api/         # typed backend client
│   │   ├── components/  # layout, map and sidebar React components
│   │   ├── hooks/       # bridge between OpenLayers/backend state and React
│   │   ├── map/         # OpenLayers logic (map, styles, AOI + meteo layers)
│   │   ├── testSupport/ # test-only helpers (fake OpenLayers map context)
│   │   ├── types/       # shared domain types (AOI, backend contracts)
│   │   └── utils/       # formatting, UTC time and value-scale helpers
│   └── package.json
├── backend/              # Python + FastAPI read API (see backend/README.md)
│   ├── app/              # routers, services/SQL, schemas, config, db pool
│   └── tests/
├── database/            # initialization SQL and database documentation
├── scripts/             # MeteoHub importer and tests
├── ml/                  # Offline ML pipeline, configuration and tests
├── notebooks/           # Interactive analyses with independent Python dependencies
├── docker-compose.yaml  # persistent development PostGIS service (+ optional backend profile)
├── AGENTS.md            # guidelines for AI agents working on this repository
├── README.md
└── .gitignore
```

## Requirements

- **Node.js >= 20.19** (developed with Node 22) and **npm 10+**.
- A modern browser.
- Internet access: OpenStreetMap tiles are loaded from the public tile servers.

## Development database

Run `docker compose up -d --wait` from the repository root to initialize the
`uhai` database with PostGIS and a persistent data volume. Docker is required.
See [database/README.md](database/README.md) for credentials and lifecycle details.
The `uhai` schema contains `meteo_source`, `meteo_network`, `meteo_station`,
the `meteo_variable` and `meteo_context` catalogs and the long
`meteo_observation` table (one row per station, variable and instant), with
explicit sequences and spatial/time-series indexes; raw imported data live
separately in `staging` and are never read by the API. See
[database/README.md](database/README.md) for the model, the import functions
and the verified source mappings.

## Import MeteoHub observations

The [Python importer](scripts/README.md) loads MeteoHub v0.1 JSON Lines into
the staging tables (`staging.sir_*`), with streaming reads, atomic
transactions per file and duplicate detection. Original values, full levels
and time ranges are preserved. A small verified WMO Table B catalog supplies
variable names and normalized unit associations, without converting stored
values. See the [importer documentation](scripts/README.md).

The importer does not touch the operational `uhai` tables read by the API.
New staging rows are promoted separately, with unit conversion and the
verified variable/context mappings, by `SELECT * FROM staging.import_sir();`
(see [database/README.md](database/README.md)).

## Install and run the frontend

```bash
cd frontend
npm install
cp .env.example .env.local   # only needed if the backend is not at the default URL below
npm run dev
```

The development server prints the local URL (by default
<http://localhost:5173>).

Other available commands:

```bash
npm run typecheck   # TypeScript checking (tsc -b)
npm run lint        # oxlint
npm run test        # vitest: pure-logic tests, plus jsdom-rendered *.integration.test.tsx ones
npm run build       # type check + Vite production build into frontend/dist
npm run preview     # serve the production build locally
```

### Running the frontend against the backend

The meteorological observations layer needs the backend running (see
[`backend/README.md`](backend/README.md)):

```bash
docker compose up -d --wait                                    # PostGIS
.venv/bin/uvicorn app.main:app --app-dir backend --reload --port 8000   # backend, in one terminal
cd frontend && npm run dev                                      # frontend, in another terminal
```

The frontend reads the backend's base URL from `VITE_UHAI_API_BASE_URL`
(see `frontend/.env.example`), defaulting to `http://127.0.0.1:8000` — the
same default port `backend/README.md` uses — so no configuration is needed
when both run locally with their documented defaults. Every other part of
the app (OpenStreetMap, AOI tools) keeps working even with the backend
stopped; only the meteo panel reports it as unavailable.

## Using the prototype

1. Open the application: the OpenStreetMap map is centred on central Italy,
   the sidebar opens on the **Explore** tab. Click **My location** in the
   map toolbar at any time to recentre the map on your current position, if
   the browser grants permission.
2. In the map's own toolbar (top right), click **Draw AOI**.
3. Click on the map to add the polygon vertices, double-click to close it.
   Clicking a meteo station marker while drawing does nothing - it never
   interrupts the drawing or changes what is inspected.
4. The new AOI is selected automatically and the sidebar switches to
   **Details**, showing its geometry type, vertex count, geodesic area,
   centre and bounding box. Click **Close** there, or click the AOI again on
   the map to reopen it (also from Explore, without losing the AOI). Click
   **Delete AOI** in the map toolbar to remove it, then draw a new one if
   needed.
5. Back in **Explore**, in "Meteorological observations": pick a variable
   (air temperature in °C by default, or relative humidity in %), and
   choose a **geographic scope** ("Entire network", "Area of interest" -
   only selectable once you have drawn one; it uses the AOI's bounding box,
   not an exact filter on the polygon - or "Around Arezzo", with a radius in
   kilometres, 30 by default).
6. Use **Data availability** to pick a good instant: browse the calendar
   (day cells show distinct station count for that day), click a day to see
   its 24 UTC hours, and click an hour to set the reference instant to its
   start - this never loads the layer by itself. The summary below it shows
   how many stations have an observation *exactly* at that instant versus
   *anywhere within* the current tolerance (a preset, or "Custom" for a
   specific number of seconds) - two different counts, kept distinct.
7. Click **Load layer** to actually load it. Changing any of the above
   afterwards (including the scope, or redrawing/deleting the AOI while it
   is the active scope) shows a **"Changes not applied"** notice next to the
   button until the next load succeeds; the legend and summary below keep
   describing what is actually on the map throughout.
8. Click a point on the map to see that station's observation in
   **Details**: station name and code, source and network, elevation,
   coordinates, value and unit, observation and source-registration times
   (UTC), and age relative to the requested instant. If the click
   also hits the AOI, a compact chooser lets you pick which one to inspect.
   Below it, set a UTC **From**/**To** range and click **Load series** to
   see that station's own observation history as a small scatter chart
   (unconnected points - see "What the meteorological observations layer
   implements" above) plus a plain table.
9. Change the selection and click **Refresh layer** to reload; if it fails,
   the map keeps showing the previous load and the panel says so explicitly,
   while still offering to retry.

## Roadmap

### Available now (Sprint 1)

- OpenStreetMap base map with OpenLayers.
- Map-centric layout with right sidebar (Explore/Details tabs) and a map-
  overlaid AOI toolbar.
- Polygon AOI: draw, select, delete.
- AOI detail (Details tab) with geodesic area and EPSG:4326 bounding box.

### Available now (backend read API)

- Python + FastAPI read API over the operational meteorological tables:
  stations with source/network, the operational variable catalog,
  station time series, temporal availability and a GeoJSON observations
  layer. See [`backend/README.md`](backend/README.md).

### Available now (meteorological observations layer)

- Frontend variable/instant selection backed by the API (Explore
  tab, tolerance presets, "changes not applied" notice), an OpenLayers point
  layer, a station detail view (Details tab) and a value-based legend.
  See "What the meteorological observations layer implements" above.
- A single click resolving against more than one selectable element (a
  station and the AOI) offers an explicit chooser instead of guessing.
- Geographic scope (entire network / AOI bounding box / Around Arezzo radius), a data-availability
  calendar and hour grid with an exact-vs-tolerance instant summary, and a
  per-station observation history chart - see "What the meteorological
  observations layer implements" above and `backend/README.md`'s "Temporal
  availability" section for the exact semantics.

### Future (not implemented, not yet designed in detail)

- A richer station time-series chart (connected lines over a verified
  nominal acquisition calendar, zoom/pan, multi-variable overlay) - this
  sprint's chart deliberately stays to unconnected points over a
  user-chosen range, see "What the meteorological observations layer
  implements" above.
- Automatic layer refresh on map pan/zoom (this sprint loads the layer only
  on an explicit action).
- AOI persistence and GeoJSON import/export.
- Additional base maps and raster/vector overlays.
- Ingestion of Sentinel-2, Sentinel-3 and Landsat 8 products.
- Automatic acquisition and Web GIS display of climate/environmental observations.
- Land Surface Temperature processing and, only afterwards and with an explicit
  methodology, urban heat island indicators.
- Validated multi-date AI models and temporal evaluation; the initial offline
  single-scene pipeline is implemented with a first real-scene spatial evaluation.

No validated operational model is claimed. The offline exploratory single-scene
model and its limitations are documented in ml/README.md.

## License and data attribution

Map tiles are © [OpenStreetMap](https://www.openstreetmap.org/copyright)
contributors. Future datasets will keep their own licences and attributions,
which will be documented together with their provenance.

## Temperature comparability report

A reproducible, read-only audit is available in `scripts/analyze_temperatures.py`.
It reports temperature contexts, observed cadence, diagnostic missing slots,
exact temporal overlap and explicitly separate backward-tolerance scenarios.
An optional original JSONL file can be reconciled by timestamp counts.
See [audit instructions](scripts/README.md#temperature-comparability-audit).
Generated HTML/JSON/CSV artifacts live under ignored `data/reports/`; no
interpolation, urban/rural classification or quality certification is implied.

## Tuscany municipal boundaries

Explore → Municipal boundaries toggles the imported boundary layer and offers
case-insensitive name search. Click a result or the **Arezzo** shortcut to show
only that municipality, fit the map and open its attributes in Details.
**Show all municipalities** restores the regional layer. These controls do not
filter weather observations or change the drawn AOI. Clicking a municipality
also opens Details; overlapping stations/AOI/municipalities use the existing
explicit chooser. Boundary controls can be collapsed independently of visibility.

The read API groups the parts of `uhai.comu_geom` by `codcom`. Source data stay
in EPSG:3003; display geometry is simplified by 20 source metres and transformed
to EPSG:4326, then explicitly to EPSG:3857 in OpenLayers. The display geometry
is not intended for cadastral measurements or analysis. No migration modifies
the imported table. Dates/licensing of the imported shapefile are not recorded
by this feature; the layer reflects the supplied dataset, not a claim of current
administrative coverage. Missing boundary data produce a retryable layer error
without preventing use of weather observations.

## Measurement variables and units

Operational observations are long: one `value` per station, variable and
instant, in the unit of its `uhai.meteo_variable` entry, e.g. `AIR_TEMP`
(air temperature, degrees Celsius), `REL_HUMIDITY` (relative humidity,
percent 0–100), `ATM_PRESSURE` (station pressure, hPa), `WIND_SPEED` (m/s),
`WIND_DIRECTION` (degrees from true north), `PRECIPITATION` (mm accumulated
over the observation's context period). `elevation` is station elevation in
metres, in both staging and uhai. Original SIR observations in staging keep
their original catalog units (e.g. K, Pa); conversion belongs to the
operational import, never to staging ingestion.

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

Fresh initialization (`database/init/01-schema.sql` tables,
`02-functions.sql` functions, `03-data.sql` fixed data) seeds only the
providers, networks, variables and contexts, as plain `INSERT INTO`
statements. The import functions (`staging.import_sir`, `staging.import_itis`,
`staging.import_airqino2`, `staging.import_skytel`) look them up by code - never by hardcoded PKs - and
fail if one is missing. The former aggregated AirQino import (`staging.import_airqino`) is
decommissioned; its raw table is kept only as original data.

A network's provider represents the current supplier. Changing it must not
be interpreted as rewriting historical import provenance; record that provenance
separately. An automated historical import log is not yet implemented.

The operational observations were rebuilt in the long model on 2026-10-10
from the staging tables (SIR, ITIS, AirQino instantaneous). AirQino
observations use context INSTANT_4M since 2026-10-13 (sensors about 4 m above
ground). SkyTel Arezzo (2 stations, instantaneous readings every 5 minutes) was
imported with `staging.import_skytel` on 2026-10-13, replacing the hourly
extract of 2026-10-11. See `database/README.md` for the source mappings, the measurement contexts, the
`loaded`/replay policy, the transition procedure and its verified counts.

## Offline single-scene SUHI prototype

The reproducible Python pipeline for QA-filtered rural LST, SUHI, Parquet
export and spatially held-out Random Forest/baseline comparison is described
in [ml/README.md](ml/README.md). Synthetic integration checks pass.
The Vault provides territorial rasters; the requested 7 August scene and QA/MTL
were acquired separately from public storage. The first spatial holdout RMSE
is 2.5710 °C (training-median baseline 5.1171 °C); see the method and report. One scene cannot establish temporal generalization.

## SUHI spatial-test layers (single-scene experiment)

Explore → **SUHI experiment (Landsat)** overlays one of three rasters of the
7 August 2026 experiment, **restricted to the spatial-test pixels**:

- **Observed SUHI (Landsat-derived)**: LST minus the median LST of the rural
  reference pixels - a land surface temperature anomaly, not air temperature;
- **Predicted SUHI (Random Forest)**: model output from the run's saved
  predictions;
- **Model error (predicted − observed)**: positive where the model overestimates.

The section has a visibility toggle, a layer choice, an opacity slider,
**Zoom to extent**, the scene product ID and acquisition time, a "Spatial test
pixels only" badge and a legend with explicit units (°C differences).
Observed and predicted share one sequential colour scale; the error uses a
symmetric diverging scale centred on zero. Colour limits are percentiles
(2nd–98th, and ± the 98th of |error|): values beyond them saturate to the end
colour and are counted in the legend, never removed. Pixels outside the test
are transparent, never zero. It is one scene with a spatial holdout and no
temporal validation. The layer does not intercept map clicks and changes no
other layer, selection or AOI.

The browser shows display PNGs already resampled to EPSG:3857 (nearest
neighbour) by the exporter; the analytic float64 GeoTIFFs (EPSG:32632, NaN
NoData) stay in the export directory for analysis. The exported files are
generated under ignored `data/reports/`. To produce them and run the app:

```bash
.venv-ml/bin/python ml/export_suhi_test_layers.py data/reports/suhi-20260807-run01 \
  --output data/reports/suhi-20260807-test-layers
make dev                          # backend (and PostGIS, for the meteo layers)
cd frontend && npm run dev        # in another terminal
```

Without the export, the section shows a retryable error saying how to create
it; every other layer keeps working. See [ml/README.md](ml/README.md) for the
checks and colour criteria and [backend/README.md](backend/README.md) for the
endpoints.

## Interactive analysis notebooks

Exploration and experiment diagnostics live in [notebooks/](notebooks/README.md),
separate from the ML pipeline. They have their own `requirements.txt` and use
an optional `.venv-notebooks` environment. Existing data and report locations
remain unchanged.

### Satellite database schema

The six satellite persistence tables, direct-import contract and quality-filtered
views are documented in [database/README.md](database/README.md#satellite-persistence--28-october-2026).
Only the Sentinel-2 platform catalog is populated; direct satellite CSV/gzip ingestion is implemented in `scripts/import_sentinel2.py`.
No satellite observations have been imported.
