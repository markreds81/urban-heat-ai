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

## Current state (keep updated)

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
- Air temperature (`B12101`) is converted Kelvin→Celsius for display only,
  in `frontend/src/utils/unitDisplay.ts`; API responses, application state
  and map feature properties stay in the original WMO units untouched. No
  other variable is converted.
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

## Meteorological unit conventions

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
