# UHAI backend (read API)

Python 3.11+, FastAPI, Pydantic and Psycopg 3 (async). Reads only the
operational meteorological tables of the `uhai` schema
(`meteo_source → meteo_network → meteo_station → meteo_observation`, see
`database/init/`); it never reads `staging.*`, never writes, and
never converts units. It exposes read endpoints for stations and their
observations, temporal availability, and a GeoJSON point layer for the
frontend map. No AI/model code lives here (see "AI module boundary" below).

## Install and run locally (with reload)

From the repository root, with Python 3.11+ and Docker Desktop available:

```bash
make setup  # first run, or after changing backend dependencies
make dev    # daily startup; Docker Desktop must be running
```

`make setup` creates `.venv` if needed, installs backend development
requirements, and creates `backend/.env` only if absent. It reuses the same
virtualenv as the importers in `importers/`. Edit `backend/.env` if your local database differs.

`make dev` starts PostGIS, waits for it to be healthy, loads `backend/.env`,
and runs FastAPI with automatic reload on port 8000. It does not reinstall
dependencies. Stop FastAPI with Ctrl+C; PostGIS remains running. To stop
PostGIS without deleting its data, run `docker compose stop db`.

Interactive docs at <http://127.0.0.1:8000/docs>. The connection variables
(`PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`, and the
`UHAI_DB_PORT`/`UHAI_DB_PASSWORD` aliases) are the same ones
`importers/import_meteohub.py` uses, so one `.env` can serve both.

### Optional: containerized dev backend

A `backend/Dockerfile` and an `api` service (behind the `backend` Compose
profile) are available for parity/demo purposes. They are **not** started by
a plain `docker compose up`, to keep the existing PostGIS-only workflow
unchanged:

```bash
docker compose --profile backend up -d --wait --build
```

It bind-mounts `backend/` into the container and runs `uvicorn --reload`, so
edits are picked up the same way as the local venv workflow. It talks to the
`db` service over the Compose network (`PGHOST=db`), independent of the
`.env` used for the local venv flow.

## Configuration

See `backend/.env.example` for the full list. Beyond the shared `PG*`
variables: `UHAI_API_CORS_ORIGINS` (comma-separated exact origins, dev
only), `UHAI_API_DEFAULT_PAGE_SIZE`/`UHAI_API_MAX_PAGE_SIZE` (pagination caps
for `/stations` and `/stations/{pkid}/observations`), and
`UHAI_API_MAX_LAYER_FEATURES` (hard cap for `/layers/observations`, see
below), and `UHAI_API_MAX_AVAILABILITY_BUCKETS` (hard cap on the number of
buckets `/availability/buckets` can return in one request, see "Temporal
availability" below). No setting alters the database schema; there is no
startup migration.

## Architecture

```text
backend/
├── app/
│   ├── main.py          # FastAPI app factory, lifespan (pool open/close), CORS, error handlers
│   ├── config.py        # Settings from environment variables only
│   ├── db.py            # psycopg_pool.AsyncConnectionPool lifecycle, readiness check
│   ├── dependencies.py  # FastAPI Depends() glue (connection, settings)
│   ├── errors.py        # NotFoundError / ValidationError (no FastAPI import)
│   ├── geo.py            # geographic scope: bbox / Around Arezzo radius, SQL predicates
│   ├── pagination.py     # limit/offset clamping against configured caps
│   ├── routers/           # HTTP only: query parsing, calls into services
│   ├── schemas/           # Pydantic response models (GeoJSON + domain)
│   └── services/meteo.py  # SQL + business logic, framework-agnostic
└── tests/
```

Routers depend on FastAPI; `services`, `schemas`, `geo`,
`pagination`, `errors` and `db` do not import FastAPI/Starlette at all — they
only need a `psycopg.AsyncConnection` and plain values.

### AI module boundary

The project will eventually add an independent AI/analysis module in the
same repository. That module **must not** import from `app.routers` or from
FastAPI/Starlette. It should reuse `app.services` (business queries),
`app.db` (pool lifecycle) and `app.schemas` (plain Pydantic models, not tied
to HTTP) directly, as a library. No AI code, model, queue or worker is
implemented in this sprint; this section only records the intended seam so
the web layer doesn't end up as the only entry point into the data.

## Endpoints

All under `/api/v1/meteo`, except health checks:

| Method & path | Purpose |
| --- | --- |
| `GET /health` | Process liveness; never touches the database. |
| `GET /ready` | Database reachability and `uhai` schema compatibility (tables *and* the columns this API queries). 503 on failure, no internal details in the body. |
| `GET /api/v1/meteo/variables` | Operational variable catalog (`uhai.meteo_variable`): `code`, `display_name`, `unit`, `description`, `is_circular`. Empty until an import populates it. |
| `GET /api/v1/meteo/stations` | Stations as a GeoJSON `FeatureCollection`, with source and network. Filters: `network`, `source`, `bbox` or `radius_km`. Paginated. |
| `GET /api/v1/meteo/stations/{pkid}` | One station as a GeoJSON `Feature`. 404 if unknown. |
| `GET /api/v1/meteo/stations/{pkid}/observations` | Paginated time series `[start, end)` of one variable at one station. |
| `GET /api/v1/meteo/availability` | Count and first/last instant of a variable. Filters: `station`, `network`, `source`, `bbox` or `radius_km`. |
| `GET /api/v1/meteo/availability/buckets` | Daily or hourly `[start, end)` distribution (distinct station count + observation count per bucket) of a variable. |
| `GET /api/v1/meteo/availability/instant` | How many distinct stations have an observation exactly at `at`, and how many within `[at - max_age_seconds, at]` - same selection semantics as the layer, counted instead of returned. |
| `GET /api/v1/meteo/layers/observations` | GeoJSON layer: at most one (latest, non-future) observation per station for one variable. |

`/ready` checks table existence (`to_regclass`) for `meteo_source`,
`meteo_network`, `meteo_station`, `meteo_variable`, `meteo_context` and
`meteo_observation`, *and* that every column the backend's queries use is
present (`information_schema.columns`), e.g. `meteo_station.fk_meteo_network`
or `meteo_observation.fk_meteo_variable`/`value`. A database still on an
older model (e.g. the former wide `temperature`/`humidity` columns) reports `503` instead of a misleading
`200` followed by `500`s. This is metadata-only (system catalogs), never a
data read, and never applies a migration. An initialized but empty database
is ready: `/variables` returns an empty list and any variable code is unknown
(`422`); once the catalog exists, endpoints return empty results.

### Operational model and station identity

```text
meteo_source (provider)  →  meteo_network  →  meteo_station  →  meteo_observation
                                                   meteo_variable ┘   └ meteo_context
```

- A **source** `code` is unique (uppercase); a **network** `code` is unique
  only *within its source*; a **station** `code` is unique only *within its
  network*, never globally. Use `pkid` to identify a station.
- Every station response carries `source` and `network` as objects
  `{pkid, code, display_name}`, resolved through the foreign keys. The
  `source`/`network` *filters* take codes; a network code alone may match
  networks of different sources, so combine it with `source` to select
  exactly one network.
- `elevation` is in metres and `null` when unknown; geometry is a point in
  EPSG:4326.
- An observation is one measurement: one row per station, variable and
  instant (`observed_at`), with a non-null `value` in the variable's unit and
  a measurement context. A missing value has no row.

### Variables and measurement contexts

`/variables` returns the operational catalog `uhai.meteo_variable` in
catalog order (`AIR_TEMP`, `REL_HUMIDITY`, `ATM_PRESSURE`, `WIND_SPEED`,
`WIND_DIRECTION`, `PRECIPITATION` in the current database - see
`database/README.md` for units, bounds and source mappings). The `variable`
query parameter of every endpoint must be one of its codes; anything else -
including the former `temperature`/`humidity` codes - is a `422` listing the
known codes. The code is resolved to the catalog row with a bound parameter:
no column name or numeric pkid is ever derived from request text, and
nothing in the backend is specific to one variable.

Every query filters the selected variable **before** choosing or counting
observations - the layer (latest observation per station), the history,
`/availability`, the buckets and the instant counts alike. A station with
humidity but no temperature at an instant never counts as having
temperature, and the layer never skips to another variable's row.

Every observation has a **context** (`uhai.meteo_context`), returned as
`{code, processing, period_seconds, level_type, level_height, description}`:
`processing` is `instant`, `sum`, `mean`, `min`, `max` or `unknown`;
`period_seconds` is the processing interval, which **ends at
`observed_at`** (e.g. `PRECIPITATION` with `sum`/`900` is the amount over the
15 minutes up to `observed_at`, not an intensity and not an instantaneous
value); `level_type`/`level_height` give the measurement height in metres
when documented. Within one station a variable has a single context (enforced
by the imports); different stations in one layer may differ, and each
feature says which context it has. `is_circular` marks angular quantities
(`WIND_DIRECTION`): clients must not average them or colour them linearly.

The former BUFR selection parameters (`level_type`, `level_value`,
`level_type2`, `level_value2`, `timerange`, `reliable`) remain absent: the
reviewed source contexts are mapped at import time to the small context
catalog above.

### GeoJSON contract

Every geometry is `{"type": "Point", "coordinates": [lon, lat]}` in
**EPSG:4326** (longitude first), taken from `ST_AsGeoJSON`. OpenLayers must
reproject to the map view's **EPSG:3857** explicitly
(`ol/proj`'s `fromLonLat`/`transform`); this API never does that conversion.
Collections are RFC 7946 `FeatureCollection` objects with one extra
top-level member: `pagination` on `/stations`, `meta` on
`/layers/observations` (both valid GeoJSON foreign members).

Station feature properties:

```json
{"pkid": 278, "code": "ITIS", "display_name": "ITIS G. Galileo Arezzo", "elevation": null,
 "source": {"pkid": 9, "code": "ITIS", "display_name": "ITIS G. Galileo Arezzo"},
 "network": {"pkid": 9, "code": "ITIS", "display_name": "ITIS Arezzo"}}
```

Layer feature properties (`/layers/observations`):

```json
{"station_pkid": 1, "station_code": "SMART141", "station_display_name": "SMART141",
 "station_elevation": null,
 "source": {"pkid": 1, "code": "CNR", "display_name": "CNR"},
 "network": {"pkid": 1, "code": "AQ", "display_name": "AirQino"},
 "observation_pkid": 123, "variable_code": "AIR_TEMP", "variable_display_name": "Air temperature",
 "value": 27.6, "unit": "°C",
 "context": {"code": "INSTANT_UNKNOWN_LEVEL", "processing": "instant", "period_seconds": null,
             "level_type": "unknown", "level_height": null,
             "description": "Instantaneous value; sensor height not documented by the source"},
 "observed_at": "2026-08-07T23:00:00Z", "registered_at": null, "age_seconds": 3300.0}
```

`meta` echoes the request actually applied:
`{"variable": {"code", "display_name", "unit", "description", "is_circular"}, "at", "max_age_seconds", "scope": {"network", "source", "spatial_mode", "bbox", "circle"}}`
(see "Geographic scope" below).

### Layer selection semantics (`/layers/observations`)

Parameters: `variable`, `at`, `max_age_seconds`, and the optional scope
filters `network`, `source`, and `bbox` or `radius_km`. For each station, the layer selects the
single most recent observation of `variable` with
`observed_at` in the closed interval `[at - max_age_seconds, at]`. It never
returns a value with `observed_at > at` (no future values), and it never
substitutes an older observation from outside the window for a missing
recent one — a station with nothing in the window is simply omitted from
`features`. Since `(station, variable, observed_at)` is unique, the selection is
deterministic. For interval statistics `observed_at` is the end of the
interval, so the window also never includes an interval ending after `at`.
A valid request that matches no station returns
`{"type": "FeatureCollection", "features": []}`, not an error.

`max_age_seconds` is a plain number of seconds (not an ISO 8601 duration) to
keep the unit unambiguous. It must be finite and between `0` and
`MAX_AGE_SECONDS` (100 years, in `app/services/meteo.py`) — a `NaN`,
`Infinity` or absurdly large value is rejected with `422` rather than
overflowing PostgreSQL's `interval`/`timestamptz` arithmetic.
`age_seconds` on each returned feature is `at - observed_at`, so a client
can grey out or restyle stale points without another request.

These are **observed station measurements**, not LST, not a UHI indicator,
and not AI output; nothing here is interpolated, gridded or rasterized.

### Station history (`/stations/{pkid}/observations`)

Parameters: `variable`, `start`, `end` (half-open `[start, end)`), `limit`,
`offset`. Returns `station` (with `code`, `source`, `network`), `variable`
(`code`, `display_name`, `unit`, `description`, `is_circular`), the normalized
`start`/`end`, `pagination`, `contexts` (definitions of the contexts used in
this page) and `observations` as `{pkid, observed_at, registered_at, value,
context_code}` ordered by `observed_at`. `value` is never `NULL`: instants
without that variable are not returned. An empty range is a valid empty page.

### Availability (`/availability`)

Parameters: `variable` and the optional filters `station`, `network`,
`source`, and `bbox` or `radius_km`. Returns `{variable, filters, count, first_observed_at,
last_observed_at}` over the observations of `variable`;
both timestamps are `null` when `count` is `0`. The frontend uses
`last_observed_at` to suggest an initial reference instant.

### Temporal availability: buckets and instant summary

Two endpoints answer "when is there data?" without downloading every
observation to count it client-side. Both count only observations of the
selected variable.

**`/availability/buckets`** — `variable`, `granularity` (`day` or `hour`),
`start`/`end` (both require a UTC offset), and the same optional scope
filters as the layer (`network`, `source`, `bbox` or `radius_km`). `end - start` must be an
exact multiple of one bucket (`granularity=day` → whole days,
`granularity=hour` → whole hours); the implied bucket count is capped by
`UHAI_API_MAX_AVAILABILITY_BUCKETS` (default 400) — a request for e.g. a
full year at hourly granularity is rejected with `422` asking for a
narrower range. Each returned bucket is `{start, end, station_count,
observation_count}`:

- `[start, end)` is half-open and UTC, same convention as every other
  interval in this API; an observation exactly at a bucket's `end` belongs
  to the *next* bucket, never both.
- `station_count` is the number of **distinct** stations with at least one
  observation anywhere in the bucket - a station with several observations
  in the same hour is still counted once. This is a different question from
  `observation_count` (the total row count in the bucket), and a different
  question again from "a station with an observation exactly at the
  bucket's start" (see `/availability/instant` below for that).
- Every bucket in `[start, end)` is present in the response, including ones
  with `station_count`/`observation_count` both `0` - an empty bucket is
  never omitted.
- The frontend calls this once per displayed month (`granularity=day`) and
  once per selected day (`granularity=hour`) - never once per cell.

**`/availability/instant`** — `variable`, `at`, `max_age_seconds`, and the
same optional scope filters, mirroring `/layers/observations`'s own
parameters exactly. Returns `{exact_station_count, window_station_count}`:

- `exact_station_count` — distinct stations with an observation *exactly* at `at`.
- `window_station_count` — distinct stations with at least one value
  anywhere in `[at - max_age_seconds, at]`. This always includes every
  station counted by `exact_station_count`, and equals the number of
  features the layer returns for the same request.
- An hour bucket having data does **not** imply `exact_station_count > 0`
  for that hour's start - the two endpoints answer genuinely different
  questions and must not be conflated in the UI.

Both endpoints echo the `variable` and the `scope` (`network`, `source`,
`spatial_mode`, `bbox`, `circle`) actually applied, so a client never
attributes one request's numbers to a different,
currently-selected-but-not-yet-applied selection.

### Geographic scope: entire network, bbox, or Around Arezzo

`/stations`, `/availability`, `/availability/buckets`, `/availability/instant`
and `/layers/observations` accept at most one geographic filter
(`app/geo.py`, shared by every endpoint):

| Parameters | Scope |
| --- | --- |
| neither `bbox` nor `radius_km` | entire network |
| `bbox=minLon,minLat,maxLon,maxLat` | stations inside the box (EPSG:4326; the frontend's AOI bounding box) |
| `radius_km=N` | "Around Arezzo": stations within N km of the conventional centre of Arezzo |
| both | `422` - no implicit precedence |

- **Centre**: longitude **11.88068**, latitude **43.46276**, EPSG:4326
  (`AREZZO_CENTER_LON_LAT`). A fixed, agreed reference: not the map view,
  the browser position or a municipality centroid.
- **`radius_km`**: kilometres, decimals allowed, greater than 0 and at most
  1000 (`MAX_RADIUS_KM`: the filter is meant for one city's surroundings, and
  1000 km already covers all of Italy). `0`, negative, NaN, infinite and
  non-numeric values are a `422`. The frontend applies the same rules.
- **Computation**: `ST_DWithin(s.geom::geography, <centre>::geography,
  radius_km * 1000)` with bound parameters - a geodesic distance on the WGS84
  spheroid, in metres, border included (distance <= radius). Never degrees,
  never EPSG:3857 units, never the circle's bounding box. It is a
  straight-line distance, not a road distance.
- **Combination**: the circle combines with `network`/`source`, the variable,
  the time window and pagination exactly like `bbox` does. Station detail
  (`/stations/{pkid}`) and history (`/stations/{pkid}/observations`) ignore
  it: a station already identified is always readable.
- **Echo**: every scoped response reports the applied scope as
  `{"network", "source", "spatial_mode", "bbox", "circle"}`, with
  `spatial_mode` one of `none`, `bbox`, `circle`. For the circle:
  `"circle": {"center": [11.88068, 43.46276], "radius_km": 30.0, "crs": "EPSG:4326"}`;
  otherwise `circle` is `null`. The frontend draws its outline from this echo.
- **Performance** (real data, 2026-10-11: 419 stations, ~3.4 M
  observations): the station predicate is evaluated by a sequential scan of
  the 419 stations (about 1 ms); the cost is dominated by the observation
  scan on the existing indexes - e.g. overall AIR_TEMP availability within
  30 km about 140 ms warm, the same as an equivalent bbox (versus about
  330 ms for the entire network). The existing GiST index on `geom` cannot
  serve `geom::geography`, and a `geography` expression index is not
  justified at this size; reconsider it if the station table grows by orders
  of magnitude.

```bash
# Stations within 30 km of Arezzo (real data: 43 - SIR 29, AQ 11, STA 2, ITIS 1)
curl -s 'http://127.0.0.1:8000/api/v1/meteo/stations?radius_km=30&limit=500'
# The same circle for the layer and its instant summary (both: 35 stations)
curl -s 'http://127.0.0.1:8000/api/v1/meteo/layers/observations?variable=AIR_TEMP&at=2026-08-01T12:00:00Z&max_age_seconds=3600&radius_km=30'
curl -s 'http://127.0.0.1:8000/api/v1/meteo/availability/instant?variable=AIR_TEMP&at=2026-08-01T12:00:00Z&max_age_seconds=3600&radius_km=30'
# Decimal radius combined with a network
curl -s 'http://127.0.0.1:8000/api/v1/meteo/stations?radius_km=12.5&network=AQ'
# Rejected (422): both geographic filters
curl -s 'http://127.0.0.1:8000/api/v1/meteo/stations?radius_km=30&bbox=11,43,12,44'
```

### Units and values

Every `value` is in the `unit` of its variable (`°C`, `%`, `hPa`, `m/s`, `°`,
`mm`), as stored in `uhai.meteo_observation` after explicit normalization at
import (e.g. K − 273.15, Pa ÷ 100). The API returns values unchanged: there is
no unit conversion here, nor in the frontend. `elevation` and
`level_height` are in metres.

`observed_at` is the instant the station observed the value.
`registered_at` is the instant the *source system* registered it, returned
only when the source supplied it and otherwise `null`; it is never the
UHAI ingestion time.

### Timestamps, intervals, bounding boxes, pagination

- Every timestamp query parameter (`start`, `end`, `at`) must carry a UTC
  offset; a naive timestamp is rejected with `422`. The same instant is then
  actively normalized to UTC (`datetime.astimezone(timezone.utc)`) before use
  and before being echoed back, so `at=2026-08-01T02:10:00+02:00` is returned
  as `2026-08-01T00:10:00Z` in `meta.at`, never with the original `+02:00`
  offset. Every connection also runs `SET TIME ZONE 'UTC'` on the PostgreSQL
  session (`app/db.py`), so timestamps read back from `observed_at` etc. are
  UTC-native rather than relying on the database's or role's default session
  time zone.
- `/stations/{pkid}/observations` covers the half-open interval
  `[start, end)`: an observation exactly at `end` is excluded.
- `bbox` is `minLon,minLat,maxLon,maxLat` in EPSG:4326. A box with
  `minLon >= maxLon` is rejected rather than reinterpreted as crossing the
  antimeridian — the current dataset (Tuscany) never needs one; a caller
  who does should issue two requests, one per side of ±180°.
- `limit`/`offset` on `/stations` and `.../observations` are clamped to
  `UHAI_API_DEFAULT_PAGE_SIZE`/`UHAI_API_MAX_PAGE_SIZE` (see `.env.example`);
  exceeding the max is a `422`, not a silent truncation. Every page reports
  `{"limit", "offset", "returned", "has_more"}`; ordering is always by a
  deterministic key (`pkid`, or `observed_at, pkid` for time series) so pages
  never overlap or skip rows.
- `/layers/observations` has no pagination parameters; instead it enforces
  `UHAI_API_MAX_LAYER_FEATURES` as a hard cap and fails with `422` asking the
  caller to narrow the request (`network`/`source`/`bbox`/`radius_km`) instead of
  silently truncating the map layer. With the current 276-station dataset
  this practically never triggers.

## Example calls (verified against the real development database)

Real state after the long-model rebuild of 2026-10-10: 3 sources (`CNR`,
`MH`, `ITIS`), 3 networks (`AQ` AirQino, `SIR` SIR Toscana, `ITIS` ITIS
Arezzo), 417 stations (11 AQ, 405 SIR, 1 ITIS; 12 without elevation) and
3,005,695 observations of 6 variables: AQ 2026-06-01T00:00Z–2026-08-31T23:59Z,
SIR 2026-08-01T00:00Z–2026-08-07T23:55Z, ITIS
2013-12-31T23:10Z–2026-10-06T06:30Z (per-variable counts in
`database/README.md`). No source supplies `registered_at` yet (all `null`). Verify counts again
before relying on them; they are not guaranteed constant, and not every
source necessarily has observations imported.

```bash
curl 'http://127.0.0.1:8000/api/v1/meteo/variables'

curl 'http://127.0.0.1:8000/api/v1/meteo/stations?source=MH&network=SIR&limit=5'

curl 'http://127.0.0.1:8000/api/v1/meteo/availability?variable=REL_HUMIDITY&network=SIR'

curl 'http://127.0.0.1:8000/api/v1/meteo/layers/observations?variable=AIR_TEMP&at=2026-08-07T23:55:00Z&max_age_seconds=3600'

curl 'http://127.0.0.1:8000/api/v1/meteo/availability/buckets?variable=AIR_TEMP&granularity=day&start=2026-08-01T00:00:00Z&end=2026-09-01T00:00:00Z'

curl 'http://127.0.0.1:8000/api/v1/meteo/availability/instant?variable=REL_HUMIDITY&at=2026-08-07T23:55:00Z&max_age_seconds=3600'

curl 'http://127.0.0.1:8000/api/v1/meteo/stations/278/observations?variable=AIR_TEMP&start=2026-10-05T00:00:00Z&end=2026-10-06T00:00:00Z'
```

On 2026-10-10 the `AIR_TEMP` layer call returns 35 stations (across AQ, SIR
and ITIS) and the same request for `REL_HUMIDITY` 17, matching
`/availability/instant`'s `window_station_count`; the August day buckets sum
to 335,986 `AIR_TEMP` and 288,809 `REL_HUMIDITY` observations, identical to a
direct SQL count. Every call above completed in under 200 ms.

## Tests

Run from the **repository root**. `-t backend` sets `backend/` as the
top-level directory unittest adds to `sys.path`, so the tests' `import app...`
and `from app...` resolve without a separate `PYTHONPATH`:

```bash
.venv/bin/python -m unittest discover -s backend/tests -t backend -v
UHAI_TEST_DB=1 .venv/bin/python -m unittest discover -s backend/tests -t backend -v
```

- `tests/test_health.py` needs no database at all (the "unavailable" case
  points at a closed local port instead of a real server).
- The other tests are gated by `UHAI_TEST_DB=1`. `tests/helpers.py` creates a
  uniquely named disposable database, applies the canonical
  `database/init/*.sql` files with `psql` (a local client, or the one in the
  Compose `db` container), seeds a small synthetic fixture and drops the
  database afterwards. It requires `CREATE DATABASE` permission on the local
  development role. It never touches or asserts against real data.

The synthetic fixture has two sources, two networks, and three stations -
two of them sharing the code `S1` in different networks, one without
elevation - with `AIR_TEMP`/`REL_HUMIDITY` rows at shared and separate
instants, one `registered_at`, 15-minute `PRECIPITATION` sums (a valid zero
included) and a `WIND_DIRECTION` value; variables and contexts come from
`database/init/03-data.sql`. Coverage (`test_meteo_api.py`,
`test_meteo_availability.py`, `test_review_fixes.py`): the catalog-driven
variable list (the fixed catalog of a fresh database); contexts on observations and layer
features; valid zeros; empty series; station/network/source joins and filters; same code in different
networks; `null` elevation and `registered_at`; `32.2` returned as `32.2 °C`
unchanged; per-variable filtering in the layer, history, `/availability`,
buckets and instant counts; exact vs. tolerance selection, inclusive
boundary and no future values; half-open intervals and pagination; `bbox`
scope; the "Around Arezzo" circle (`test_meteo_radius.py`: inside/outside/centre, border within 1 mm, decimal and invalid radii, bbox + radius rejected, identical stations across stations/availability/buckets/instant/layer, combination with network/source/variable/tolerance, detail and history unaffected); rejection of legacy/unknown variable codes and invalid input; the
layer feature cap; `/ready` on an empty current schema (ready) and with a
missing table or column, or the former wide observation table (503); UTC normalization under a non-UTC session
time zone. `test_station_display_name.py` still exercises a legacy rename
migration on `fixtures/legacy_sql`, which no API test uses any more.

## What this sprint does not do

No write endpoints, no authentication, no unit conversion, no reads from
`staging.*`, no LST/UHI
computation, no AI/model code, no schema migration at API startup, no
production CORS/deployment configuration (`UHAI_API_CORS_ORIGINS` is for
local development only).

## Station display name

The station column and API field use `display_name`; observation layer
properties use `station_display_name`. Previous migration SQL is retained
only as regression-test fixtures under `tests/fixtures/legacy_sql`, outside
`database/init`.

## Municipal boundary display API

`GET /api/v1/municipalities` returns a complete GeoJSON FeatureCollection for
the imported regional table `uhai.comu_geom`, grouped by `codcom` (no pagination).
It requires `geom` (MultiPolygon, EPSG:3003), `codcom`, `nome`, `codcatasto`,
`codprov`, `sigla_prov`, `distr_asl`, and `asl`. The table is an optional external
import: a missing table returns 503 for this endpoint only. It is not created
by database initialization. Import it before using the layer on another machine.

Feature IDs are municipality codes, preserving leading zeroes. Properties are
`codcom`, `display_name`, `cadastral_code`, `province_code`, `province`,
`health_district`, `health_authority`, and `source_part_count`. Per-part import
IDs (`pkid`, `pk_uid`, `gml_id`) are not municipality identifiers and are omitted.
The source attributes must be consistent across parts sharing a municipality
code (verified for the supplied import). Geometry parts are collected, not
replaced in storage or used to modify station/AOI filters. Display simplification
uses ST_SimplifyPreserveTopology at 20 metres in EPSG:3003, followed by
ST_Transform to EPSG:4326. Independently simplified adjacent boundaries can
have small visual discrepancies; these are not authoritative analysis geometry.
Response metadata states both CRSs and simplification tolerance. The frontend
loads this small regional catalog once, then searches and filters locally.

<a id="suhi-maps-api"></a>

## API delle mappe SUHI (sola lettura, basata su file)

Endpoint che servono le mappe esportate da `models/ab/export_maps.py`. Non leggono
né scrivono il database: i risultati del modello restano fuori dalle tabelle
operative.

| Endpoint | Contenuto |
|---|---|
| `GET /api/v1/suhi/maps` | indice: date, layer (`observed`/`derived`/`model`/`explanation`), unità, scale dei colori, valori di scena (B, riferimento rurale, mediana comunale), limiti |
| `GET /api/v1/suhi/maps/grid` | griglia a 100 m in EPSG:32632: bounds, shape, `iy`/`ix` (riga 0 a nord) e `cell_row`/`cell_col` |
| `GET /api/v1/suhi/maps/{date}/{layer_id}` | un valore per cella nell'ordine della griglia, in centesimi di °C (`scale` = 0.01); `null` = nessun valore |

- **Configurazione.** `UHAI_SUHI_MAPS_DIR` indica la directory dell'export,
  assoluta o relativa alla radice del repository. Se manca, o se un file non
  corrisponde all'hash SHA-256 del manifest, la risposta è 503. Data o layer
  sconosciuti danno 404. L'API meteo non è influenzata.
- **Implementazione.** `app/services/suhi_maps.py` (nessuna dipendenza
  numerica), `app/routers/suhi.py`, `app/schemas/suhi.py`.
- **Test.** `tests/test_suhi_maps.py` usa un export sintetico e non richiede
  il database.

<a id="map-collections-api"></a>

## API delle raccolte di mappe (sola lettura, basata su file)

Più export di mappe sono serviti con un unico contratto. Ogni raccolta ha la
propria directory, il proprio manifest e la propria verifica SHA-256; nessuna
legge o scrive il database.

| Raccolta | Ruolo | Export | Variabile |
|---|---|---|---|
| `lst-sentinel3` | principale | `models/lst_fusion/export_lst_maps.py`: LST e SUHI stimate dal modello M1 dell'ipotesi 2 | `UHAI_LST_MAPS_DIR` |
| `suhi-ab` | esplorativa | `models/ab/export_maps.py`: mappe A + B delle 33 date Landsat, adattate al contratto comune | `UHAI_SUHI_MAPS_DIR` |

| Endpoint | Contenuto |
|---|---|
| `GET /api/v1/maps` | elenco delle raccolte con `role` (`main`/`exploratory`), disponibilità e motivo dell'indisponibilità |
| `GET /api/v1/maps/{collection}` | indice: descrizione, layer, note per tipo di layer, limiti; per ogni giorno `landsat_observed`, stagione, avvisi e valori del giorno con unità |
| `GET /api/v1/maps/{collection}/grid` | griglia a 100 m in EPSG:32632, come `/api/v1/suhi/maps/grid` |
| `GET /api/v1/maps/{collection}/{date}/{layer_id}` | valori per cella in centesimi di °C; `null` = nessun valore |

- **Errori.** Raccolta sconosciuta: 404. Raccolta non configurata, file
  mancante o modificato, oppure directory che contiene una raccolta diversa:
  503. L'elenco riporta comunque tutte le raccolte, con `available` e `detail`.
- **Compatibilità.** Gli endpoint `/api/v1/suhi/maps*` restano invariati e
  servono la stessa directory di `suhi-ab`.
- **Implementazione.** `app/services/map_collections.py` (registro delle
  raccolte e adattatore del formato A + B), `app/routers/maps.py`,
  `app/schemas/maps.py`.
- **Test.** `tests/test_map_collections.py` usa export sintetici dei due
  formati e non richiede il database.

