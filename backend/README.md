# UHAI backend (read API)

Python 3.11+, FastAPI, Pydantic and Psycopg 3 (async). Reads the `uhai`
PostGIS schema populated by the [MeteoHub importer](../scripts/README.md);
it never writes to it and never converts units. This sprint only exposes
read endpoints for stations, variables and observations, plus a GeoJSON
point layer for the future frontend map. No AI/model code lives here (see
"AI module boundary" below).

## Install and run locally (with reload)

From the repository root, with Python 3.11+ and Docker Desktop available:

```bash
make setup  # first run, or after changing backend dependencies
make dev    # daily startup; Docker Desktop must be running
```

`make setup` creates `.venv` if needed, installs backend development
requirements, and creates `backend/.env` only if absent. It reuses the same
virtualenv as `scripts/`. Edit `backend/.env` if your local database differs.

`make dev` starts PostGIS, waits for it to be healthy, loads `backend/.env`,
and runs FastAPI with automatic reload on port 8000. It does not reinstall
dependencies. Stop FastAPI with Ctrl+C; PostGIS remains running. To stop
PostGIS without deleting its data, run `docker compose stop db`.

Interactive docs at <http://127.0.0.1:8000/docs>. The connection variables
(`PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`, and the
`UHAI_DB_PORT`/`UHAI_DB_PASSWORD` aliases) are the same ones
`scripts/import_meteohub.py` uses, so one `.env` can serve both.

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
│   ├── filters.py        # tri-state query filter parsing + SQL predicate building
│   ├── geo.py            # bbox parsing/validation
│   ├── pagination.py     # limit/offset clamping against configured caps
│   ├── routers/           # HTTP only: query parsing, calls into services
│   ├── schemas/           # Pydantic response models (GeoJSON + domain)
│   └── services/meteo.py  # SQL + business logic, framework-agnostic
└── tests/
```

Routers depend on FastAPI; `services`, `schemas`, `filters`, `geo`,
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
| `GET /api/v1/meteo/variables` | List variables with unit. |
| `GET /api/v1/meteo/stations` | Stations as a GeoJSON `FeatureCollection`. Filters: `network`, `source`, `bbox`. Paginated. |
| `GET /api/v1/meteo/stations/{pkid}` | One station as a GeoJSON `Feature`. 404 if unknown. |
| `GET /api/v1/meteo/stations/{pkid}/observations` | Paginated time series `[start, end)` for one variable at one station. |
| `GET /api/v1/meteo/availability` | Distinct measurement contexts and their time range for a variable. Filters: `station`, `network`, `bbox`. |
| `GET /api/v1/meteo/availability/buckets` | Daily or hourly `[start, end)` distribution (distinct station count + observation count per bucket) for an exact context. |
| `GET /api/v1/meteo/availability/instant` | How many distinct stations have an observation exactly at `at`, and how many within `[at - max_age_seconds, at]` - same selection semantics as the layer, counted instead of returned. |
| `GET /api/v1/meteo/layers/observations` | GeoJSON layer: at most one (latest, non-future) observation per station for an exact context. |

`/ready` checks table existence (`to_regclass`) *and* that every column the
backend's queries select is present (`information_schema.columns`), e.g.
`meteo_variable.wmo_fxy` or `meteo_observation.level_type2` — both added by
migrations after the base schema. A database missing a later migration
(such as `40-meteo-units.sql`) now reports `503` instead of a misleading
`200` followed by `500`s from every endpoint that needs the missing column.
This is metadata-only (system catalogs), never a data read, and never
applies a migration.

### GeoJSON contract

Every geometry is `{"type": "Point", "coordinates": [lon, lat]}` in
**EPSG:4326** (longitude first), taken from `ST_AsGeoJSON`. OpenLayers must
reproject to the map view's **EPSG:3857** explicitly
(`ol/proj`'s `fromLonLat`/`transform`); this API never does that conversion.
Collections are RFC 7946 `FeatureCollection` objects with one extra
top-level member: `pagination` on `/stations`, `meta` on
`/layers/observations` (both valid GeoJSON foreign members).

### Measurement context: omitted vs. explicit `null` vs. a value

A measurement's full context is five fields:
`level_type, level_value, level_type2, level_value2, timerange` (see
`database/init/30-meteo-context.sql`). Any may legitimately be absent in the
data. Query parameters therefore have **three** distinct states, not two:

- **absent from the query string** → no predicate on that field (matches
  any value, including NULL);
- **the literal value `null`** (case-insensitive) → an explicit `IS NULL`
  match;
- **any other value** → an exact match.

`timerange` takes three comma-separated integers, e.g. `254,0,0`, or `null`
for the whole column. Each of the three elements may *also* individually be
`null` — the database and importer allow e.g. `[254, null, 0]` — so
`timerange=254,null,0` is a fourth, more granular state: an exact match
against an array with a NULL in the middle position, which is different
again from the whole `timerange` column being NULL. `reliable` is the same
omitted/`null`/value idea with two concrete value states: `true`, `false`, or
`null` for "reliability unknown"; omit it for no filter. This lets a client
express "no filter", "explicitly unknown", and "explicitly this value" without
ambiguity — important since `reliable` and every context field are
nullable columns with real, distinct meaning per value.

Every numeric filter is validated before it reaches SQL, not caught
generically after a database error: `level_type`/`level_type2` and each
`timerange` element must fit PostgreSQL's `int4` range (`meteo_variable`'s
and `meteo_observation`'s columns are `int4`/`int4[]`); `level_value`/
`level_value2` must be finite (`NaN`/`Infinity` are rejected — PostgreSQL's
`double precision` accepts them with non-standard comparison semantics,
which would otherwise silently accept a meaningless filter instead of
rejecting it). All of these fail with `422`.

`/stations/{pkid}/observations` and `/availability` treat all of these as
optional filters. **`/layers/observations` requires every one of the five
context fields to be given explicitly** (value or `null`); a request that
omits any of them is rejected with `422`, because averaging or picking
"latest" across two different heights, accumulation periods or instant/sum
measurements would silently mix incompatible physical quantities.

### Layer selection semantics (`/layers/observations`)

For each station, the layer selects the single most recent observation with
`observed_at` in the closed interval `[at - max_age_seconds, at]`, for the
exact requested context. It never returns a value with `observed_at > at`
(no future values), and it never substitutes an older observation from
outside the window for a missing recent one — a station with nothing in the
window is simply omitted from `features`. A valid request that matches no
station returns `{"type": "FeatureCollection", "features": []}`, not an
error.

`max_age_seconds` is a plain number of seconds (not an ISO 8601 duration) to
keep the unit unambiguous. It must be finite and between `0` and
`MAX_AGE_SECONDS` (100 years, in `app/services/meteo.py`) — a `NaN`,
`Infinity` or absurdly large value is rejected with `422` rather than
overflowing PostgreSQL's `interval`/`timestamptz` arithmetic (which raises
"interval out of range", previously surfaced as an uncaught `500`).
`age_seconds` on each returned feature is `at - observed_at`, so a client
can grey out or restyle stale points without another request.

These are **observed station measurements**, not LST, not a UHI indicator,
and not AI output; nothing here is interpolated, gridded or rasterized.

### Temporal availability: buckets and instant summary

Two endpoints answer "when is there data?" without downloading every
observation to count it client-side; both require a fully specified context,
exactly like the layer, so they never mix two different heights,
accumulation periods or instant/sum measurements in one number.

**`/availability/buckets`** — `variable`, `granularity` (`day` or `hour`),
`start`/`end` (both require a UTC offset), the five context fields, and the
same optional station-scope filters as the layer (`network`, `source`,
`bbox`). `end - start` must be an exact multiple of one bucket
(`granularity=day` → whole days, `granularity=hour` → whole hours); the
implied bucket count is capped by `UHAI_API_MAX_AVAILABILITY_BUCKETS`
(default 400) — a request for e.g. a full year at hourly granularity is
rejected with `422` asking for a narrower range, rather than computing an
unbounded number of aggregates. Each returned bucket is `{start, end,
station_count, observation_count}`:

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
  never omitted, so a client can render a full calendar/hour grid directly
  from the array's length without gap-filling itself.
- The frontend calls this once per displayed month (`granularity=day`) and
  once per selected day (`granularity=hour`) - never once per cell.

**`/availability/instant`** — `variable`, `at`, `max_age_seconds`, the five
context fields, and the same optional scope filters, mirroring
`/layers/observations`'s own parameters exactly (same station selection
semantics, just counted instead of fetched: no future values, one station
counted once even with several observations in the window). Returns
`{exact_station_count, window_station_count}`:

- `exact_station_count` — distinct stations with an observation at *exactly*
  `at`.
- `window_station_count` — distinct stations with at least one observation
  anywhere in `[at - max_age_seconds, at]`. This always includes every
  station counted by `exact_station_count`, since `at` itself is always
  inside that interval.
- An hour bucket from `/availability/buckets` having data does **not** imply
  `exact_station_count > 0` for that hour's start - a station can report at
  14:03 and 14:47 without reporting at exactly 14:00; the two endpoints
  answer genuinely different questions and must not be conflated in the UI.

Both endpoints echo the request's `context` and `scope` (`network`,
`source`, `bbox`) actually applied, same reasoning as `LayerQueryMeta` on
the layer response: a client must never attribute one request's numbers to
a different, currently-selected-but-not-yet-applied scope or context.

### Units, values and reliability

Values keep their original WMO unit exactly as imported — `305.35` stays
`305.35 K`, a pressure in `Pa` is not turned into `hPa`. `unit_code`/
`unit_name` come from `uhai.meteo_unit` via `meteo_variable.fk_meteo_unit`;
nothing here duplicates the WMO catalog in `scripts/catalogs/`.
`reliable` is returned as `true`, `false`, or `null` (unknown) — never
coerced to a boolean default.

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
  caller to narrow the request (`network`/`source`/`bbox`) instead of
  silently truncating the map layer. With the current ~400-station dataset
  this practically never triggers.

## Example calls (verified against the real development database)

Real state observed while writing this sprint: 405 stations, 7 variables,
735,411 observations, `network='sir-toscana'`, dates
`2026-08-01T00:00:00Z`–`2026-08-07T23:55:00Z`, and (for `B12101`, air
temperature) exactly one context in the data:
`level_type=103, level_value=2000, level_type2=NULL, level_value2=NULL,
timerange=[254,0,0]`. Verify counts again before relying on them; they are
not guaranteed constant.

```bash
curl 'http://127.0.0.1:8000/api/v1/meteo/variables'

curl 'http://127.0.0.1:8000/api/v1/meteo/stations?network=sir-toscana&limit=5'

curl 'http://127.0.0.1:8000/api/v1/meteo/stations/2'

curl 'http://127.0.0.1:8000/api/v1/meteo/stations/38/observations?variable=B12101&start=2026-08-07T00:00:00Z&end=2026-08-07T01:00:00Z'

curl 'http://127.0.0.1:8000/api/v1/meteo/availability?variable=B12101'

curl 'http://127.0.0.1:8000/api/v1/meteo/layers/observations?variable=B12101&at=2026-08-07T23:55:00Z&max_age_seconds=3600&level_type=103&level_value=2000&level_type2=null&level_value2=null&timerange=254,0,0'

curl 'http://127.0.0.1:8000/api/v1/meteo/availability/buckets?variable=B12101&granularity=day&start=2026-08-01T00:00:00Z&end=2026-08-08T00:00:00Z&level_type=103&level_value=2000&level_type2=null&level_value2=null&timerange=254,0,0'

curl 'http://127.0.0.1:8000/api/v1/meteo/availability/buckets?variable=B12101&granularity=hour&start=2026-08-07T00:00:00Z&end=2026-08-08T00:00:00Z&level_type=103&level_value=2000&level_type2=null&level_value2=null&timerange=254,0,0'

curl 'http://127.0.0.1:8000/api/v1/meteo/availability/instant?variable=B12101&at=2026-08-07T23:55:00Z&max_age_seconds=3600&level_type=103&level_value=2000&level_type2=null&level_value2=null&timerange=254,0,0'
```

The layer call above returns 23 features (one per station that reported
`B12101` in that context within the last hour of the observed data) out of
405 stations — most stations did not report air temperature in that window;
this is a real gap in the sample data, not a bug.

## Tests

Run from the **repository root**. `-t backend` sets `backend/` as the
top-level directory unittest adds to `sys.path`, so the tests' `import app...`
and `from app...` resolve without a separate `PYTHONPATH` (`-s` alone would
add `backend/tests` instead, and imports of the `app` package would fail):

```bash
.venv/bin/python -m unittest discover -s backend/tests -t backend -v
UHAI_TEST_DB=1 .venv/bin/python -m unittest discover -s backend/tests -t backend -v
```

- `tests/test_health.py` needs no database at all (the "unavailable" case
  points at a closed local port instead of a real server).
- `tests/test_meteo_api.py` is gated by `UHAI_TEST_DB=1`, exactly like
  `scripts/tests`: it creates a uniquely named disposable PostgreSQL
  database (`tests/helpers.py`), applies the same `database/init/*.sql`
  files Compose uses, seeds a small synthetic fixture (3 stations across two
  networks, 2 variables, two distinct measurement contexts for temperature),
  and drops the database afterwards. It requires `CREATE DATABASE`
  permission on the local development role, same as `scripts/tests`.
  It never touches or asserts against real meteorological data.

Coverage: GeoJSON/coordinate contract, network/source/bbox filters
(including antimeridian rejection), half-open time interval, context
separation (a context-1 filter never returns a context-2 row and vice
versa), the omitted/`null`/value distinction for context fields and for
`reliable`, pagination metadata and clamping, 404 on unknown station,
422 on unknown variable/invalid input/ambiguous layer context, "no future
values" and window-boundary selection for the layer endpoint, an empty
`FeatureCollection` for a valid request with no matches, and the
`UHAI_API_MAX_LAYER_FEATURES` guard.

- `tests/test_meteo_availability.py` (same disposable-database gate) covers
  `/availability/buckets` and `/availability/instant`: distinct station
  count vs. total observation count, empty buckets included explicitly,
  half-open buckets at day/hour boundaries, UTC normalization, context
  separation (including a NULL-bearing `timerange` element), `bbox` scope
  matching the layer's own filter, the exact-vs-window distinction (an hour
  with data does not imply an exact match at its start), inclusive tolerance
  boundaries, "no future values", the summary's `window_station_count`
  matching the layer's own returned feature count for the same request, and
  the `granularity`/range/bucket-count/full-context validation errors.

Read-only verification against the real development database (EXPLAIN
ANALYZE of the layer, time-series and new bucket/instant queries, and live
HTTP calls) was done manually during this sprint; see the example calls
above. All four query shapes use existing indexes
(`idx_meteo_observation_variable_time`, `uq_meteo_observation`,
`idx_meteo_station_geom`) and run in double-digit milliseconds at most on
the current ~735k-row table — no new index was added.

## What this sprint does not do

No write endpoints, no authentication, no unit conversion, no LST/UHI
computation, no AI/model code, no schema migration at API startup, no
production CORS/deployment configuration (`UHAI_API_CORS_ORIGINS` is for
local development only).

## Station display name upgrade

The station column and API field are now `display_name`; observation layer
properties use `station_display_name`. Variable and unit names are unchanged.
Deploy backend and frontend together after upgrading an existing database:

```bash
docker compose exec -T db psql -U uhai -d uhai -v ON_ERROR_STOP=1 < database/init/50-station-display-name.sql
```

This transaction renames the column without changing IDs, values or references.
It can be rerun and also works with the updated fresh-install schema.
Do not delete the database volume. Existing API clients must adopt the new fields.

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
