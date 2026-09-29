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
local PostGIS development service holds imported MeteoHub observations,
exposed read-only by a Python/FastAPI backend. The frontend now consumes
that backend: a **meteorological observations layer** lets a user pick a
variable, an exact measurement context and a UTC reference instant, load a
GeoJSON point layer onto the OpenLayers map, and inspect one station's
observation on click. There is still no satellite ingestion and no AI
model.

### What Sprint 1 implements

- React + TypeScript + Vite frontend, started locally with a single command.
- Map-centric layout: header, full-height map, **sidebar on the right**.
- OpenStreetMap background layer rendered with OpenLayers, initial view over
  central Italy.
- Layers panel listing the OSM background layer, with a visibility toggle.
- Area Of Interest (AOI) tool: draw a polygon, select it by clicking it on the
  map, delete it, draw a new one. One AOI at a time.
- AOI inspector in the sidebar: defined/not defined status, geometry type,
  number of vertices, **geodesic** area (m²/km², computed with `ol/sphere`,
  not as planar Web Mercator area), bounding box and centre in EPSG:4326.

### What the meteorological observations layer implements

- A dedicated sidebar panel: layer visibility, variable selection (code,
  name, unit), measurement-context selection, a UTC reference instant, a
  maximum age tolerance, and an explicit **Load/Refresh layer** action.
- Variables and measurement contexts are read from the backend
  (`/api/v1/meteo/variables`, `/api/v1/meteo/availability`); nothing is
  hardcoded or duplicated from the WMO catalog.
- A dedicated OpenLayers `VectorLayer`, reprojecting the backend's
  EPSG:4326 GeoJSON into the map view's EPSG:3857 explicitly on read.
  Reloading replaces its features without recreating the map or any other
  layer/interaction.
- Click a station to see its detail in the sidebar: name, source/network,
  variable, value and original unit, UTC timestamp, age relative to the
  requested instant, full measurement context, and reliability
  (`true`/`false`/unknown, kept distinct). The detail closes itself, or
  updates to the same station's new value, when the layer is reloaded.
- A simple linear colour scale (not a heatmap or interpolation) over the
  currently loaded values, with a legend reporting variable, unit and the
  displayed min/max.
- Distinct, explicit states for backend-unavailable, HTTP failures
  (including invalid parameters), loading, and an empty result; a failed
  reload keeps the previous layer visible and says so, rather than
  discarding it or showing a partial result as complete.
- OpenStreetMap and every AOI tool keep working exactly as before, including
  with the backend stopped.

### What is not implemented yet

Satellite layers, WMS/WMTS services, automatic data acquisition, time-series
charts, LST/UHI computation, AI models and AOI persistence.

## Backend read API

A Python + FastAPI backend under [`backend/`](backend/README.md) exposes
read-only endpoints for meteorological stations, variables and observations
already imported into PostGIS, including the GeoJSON point layer
(`/api/v1/meteo/layers/observations`) the frontend's meteorological
observations layer consumes. See [`backend/README.md`](backend/README.md)
for setup, configuration, the full endpoint list, the GeoJSON contract, the
measurement-context filter semantics, and example calls against real data.
It is a plain observed-data read API: no LST/UHI computation, no AI/model
code, no write endpoints.

## Repository structure

```text
urban-heat-ai/
├── frontend/            # React + TypeScript + Vite Web GIS client
│   ├── public/
│   ├── src/
│   │   ├── api/         # typed backend client, context (de)serialization
│   │   ├── components/  # layout, map and sidebar React components
│   │   ├── hooks/       # bridge between OpenLayers/backend state and React
│   │   ├── map/         # OpenLayers logic (map, styles, AOI + meteo layers)
│   │   ├── types/       # shared domain types (AOI, backend contracts)
│   │   └── utils/       # formatting, UTC time and value-scale helpers
│   └── package.json
├── backend/              # Python + FastAPI read API (see backend/README.md)
│   ├── app/              # routers, services/SQL, schemas, config, db pool
│   └── tests/
├── database/            # initialization SQL and database documentation
├── scripts/             # MeteoHub importer and tests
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
The `uhai` schema contains `meteo_unit`, `meteo_station`, `meteo_variable` and
`meteo_observation`, with explicit sequences and spatial/time-series indexes.

## Import MeteoHub observations

The [Python importer](scripts/README.md) loads MeteoHub v0.1 JSON Lines into
the meteorological tables, with streaming reads, atomic transactions per file
and duplicate detection. Original values, full levels and time ranges are
preserved. A small verified WMO Table B catalog supplies variable names and
normalized unit associations, without converting stored values. See the
[database upgrade instructions](database/README.md#upgrade-an-existing-database-to-normalized-wmo-units).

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
npm run test        # vitest (pure-logic unit tests, no browser/DOM needed)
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

1. Open the application: the OpenStreetMap map is centred on central Italy.
2. In the sidebar, section **Area of Interest**, click **Draw AOI**.
3. Click on the map to add the polygon vertices, double-click to close it.
4. The new AOI is selected automatically; click it again on the map to select
   it after clicking elsewhere.
5. The **Inspector** section shows status, geometry type, vertex count,
   geodesic area, centre and bounding box.
6. Click **Delete AOI** to remove it, then draw a new one if needed.
7. With the backend running, in **Meteorological observations**: pick a
   variable (defaults to air temperature, `B12101`, if available), pick a
   measurement context (skipped automatically when only one exists for that
   variable), set the UTC reference instant and the maximum age tolerance,
   then click **Load layer**. The dataset is historical, so the instant is
   not defaulted to "now" — it starts at the selected context's own latest
   available timestamp instead.
8. Click a point on the map to see that station's observation in **Station
   detail**: value and unit, actual UTC timestamp, age relative to the
   requested instant, full measurement context and reliability.
9. Change the selection and click **Refresh layer** to reload; the legend,
   status and station detail always describe what is actually displayed,
   not the in-progress selection.

## Roadmap

### Available now (Sprint 1)

- OpenStreetMap base map with OpenLayers.
- Map-centric layout with right sidebar.
- Polygon AOI: draw, select, delete.
- AOI inspector with geodesic area and EPSG:4326 bounding box.

### Available now (backend read API)

- Python + FastAPI read API over the PostGIS meteorological schema: stations,
  variables, station time series, context/availability discovery and a
  GeoJSON observations layer. See [`backend/README.md`](backend/README.md).

### Available now (meteorological observations layer)

- Frontend variable/context/instant selection backed by the API, an
  OpenLayers point layer, a station detail panel and a value-based legend.
  See "What the meteorological observations layer implements" above.

### Future (not implemented, not yet designed in detail)

- Time-series charts for a selected station (deliberately out of scope this
  sprint).
- Automatic layer refresh on map pan/zoom (this sprint loads the layer only
  on an explicit action).
- AOI persistence and GeoJSON import/export.
- Additional base maps and raster/vector overlays.
- Ingestion of Sentinel-2, Sentinel-3 and Landsat 8 products.
- Automatic acquisition and Web GIS display of climate/environmental observations.
- Land Surface Temperature processing and, only afterwards and with an explicit
  methodology, urban heat island indicators.
- Machine learning / AI models, once data and methodology are defined.

No algorithm, indicator or model is claimed or validated at this stage.

## License and data attribution

Map tiles are © [OpenStreetMap](https://www.openstreetmap.org/copyright)
contributors. Future datasets will keep their own licences and attributions,
which will be documented together with their provenance.
