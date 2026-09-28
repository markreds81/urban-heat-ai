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
| Backend | Python + FastAPI | planned |
| Database | PostgreSQL + PostGIS | local development service |

## Current status

The project is at the end of **Sprint 1**: a first working prototype of the
Web GIS interface. A local PostGIS development service is available. There is no backend,
no satellite ingestion and no AI model yet.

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

### What is not implemented yet

Satellite layers, WMS/WMTS services, backend API, automatic data acquisition,
LST/UHI computation, AI models and AOI persistence.

## Repository structure

```text
urban-heat-ai/
├── frontend/            # React + TypeScript + Vite Web GIS client
│   ├── public/
│   ├── src/
│   │   ├── components/  # layout, map and sidebar React components
│   │   ├── hooks/       # bridge between OpenLayers and React state
│   │   ├── map/         # OpenLayers logic (map, styles, AOI measures)
│   │   ├── types/       # shared domain types
│   │   └── utils/       # formatting helpers
│   └── package.json
├── database/            # initialization SQL and database documentation
├── scripts/             # MeteoHub importer and tests
├── docker-compose.yaml  # persistent development PostGIS service
├── AGENTS.md            # guidelines for AI agents working on this repository
├── README.md
└── .gitignore
```

A `backend/` directory will be added when the backend work actually starts.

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
npm run dev
```

The development server prints the local URL (by default
<http://localhost:5173>).

Other available commands:

```bash
npm run typecheck   # TypeScript checking (tsc -b)
npm run lint        # oxlint
npm run build       # type check + Vite production build into frontend/dist
npm run preview     # serve the production build locally
```

## Using the prototype

1. Open the application: the OpenStreetMap map is centred on central Italy.
2. In the sidebar, section **Area of Interest**, click **Draw AOI**.
3. Click on the map to add the polygon vertices, double-click to close it.
4. The new AOI is selected automatically; click it again on the map to select
   it after clicking elsewhere.
5. The **Inspector** section shows status, geometry type, vertex count,
   geodesic area, centre and bounding box.
6. Click **Delete AOI** to remove it, then draw a new one if needed.

## Roadmap

### Available now (Sprint 1)

- OpenStreetMap base map with OpenLayers.
- Map-centric layout with right sidebar.
- Polygon AOI: draw, select, delete.
- AOI inspector with geodesic area and EPSG:4326 bounding box.

### Future (not implemented, not yet designed in detail)

- AOI persistence and GeoJSON import/export.
- Additional base maps and raster/vector overlays.
- Python + FastAPI backend and application integration with PostGIS storage.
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
