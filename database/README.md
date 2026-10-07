# Development database

The development service uses `imresamu/postgis:18-3.6-bookworm`, with native
ARM64 support on Apple Silicon and AMD64 on Intel. Compose does not force an
architecture. PostgreSQL 18 stores data in the named volume
`uhai-dev_postgis_data`, mounted at `/var/lib/postgresql`.

```bash
docker compose up -d --wait db
docker compose exec db psql -U uhai -d uhai
```

Local connection: localhost:5432, database/user `uhai`, development password
`uhai_dev_only` (overridable with UHAI_DB_PASSWORD). The port is loopback-only.
`docker compose down` keeps data; deleting the volume permanently removes all
contents, including externally imported layers such as `uhai.comu_geom`.

## Fresh initialization

Compose mounts only these SQL files, in order:

1. `init/10-extensions.sql`: PostGIS and UTC database time zone.
2. `init/20-sir-staging.sql`: original SIR/MeteoHub staging model.
3. `init/30-operational-meteo.sql`: operational two-table model.

Every application table starts empty, including the unit and variable catalogs.
Initialization does not import files or promote staging data. This directory
contains only the three current initialization scripts. Legacy SQL needed by
regression tests is isolated under `backend/tests/fixtures/legacy_sql`; never
apply those fixtures to the current database.

## Staging model

- `staging.sir_station`: source, network, external ID, display name, elevation,
  and geometry in EPSG:4326.
- `staging.sir_unit`: original unit code, name, WMO URI.
- `staging.sir_variable`: BUFR code, WMO FXY and `fk_sir_unit`.
- `staging.sir_observation`: `fk_sir_station`, `fk_sir_variable`, UTC timestamp,
  original value, both level pairs, time range and reliability.

SIR staging preserves the original WMO units (including Kelvin). The existing
MeteoHub importer and temperature audit now use these tables. Import remains
an explicit command; neither database startup nor this reset runs it.

## Operational model

- `uhai.meteo_station`: source/network/external ID identity, `display_name`,
  elevation and geometry in EPSG:4326.
- `uhai.meteo_observation`: `fk_meteo_station`, `observed_at`, `temperature`
  and `humidity`. One row per station and UTC instant. Either value may be
  NULL, but at least one must be present. Humidity is relative humidity, 0–100%.

All operational temperatures are Celsius. A future source-specific importer
must explicitly normalize declared units (Kelvin minus 273.15) before writing.
No automatic promotion/conversion from SIR staging is installed. Incompatible
measurement levels or time aggregations must not be silently merged.

PKs are `pkid`, int4 for stations/catalogs and int8 for observations. Every
application table owns an explicit `<table>_seq`; FKs follow `fk_<table>`.
There are no application tables in public.

## Application transition

The current meteo API still expects the previous variable-based operational
schema and needs adaptation before it can serve the new model. Its readiness
check therefore reports unavailable against this fresh database. The optional
municipal layer also requires reimporting `uhai.comu_geom`. No backend/frontend
services were started by the reset.

## Field names and units

Use `temperature` (degrees Celsius), `humidity` (relative humidity, percent)
and `elevation` (metres). Unit suffixes are not part of these field names.
Fresh initialization already uses the agreed names. For a database created
before this naming change, apply the separate migration (not an init script):

```bash
docker compose exec -T db psql -U uhai -d uhai -v ON_ERROR_STOP=1 < database/migrations/20261007-measurement-field-names.sql
```

This changes column names and comments only; no values are converted or imported.

## Observation timestamps

- `observed_at`: the instant when the station observed the event.
- `registered_at`: the instant when the system to which the station belongs
  registered that event. This is **not** the UHAI ingestion timestamp.

Both fields use `timestamptz`. `registered_at` is nullable and has no default.
Copy it only when explicitly supplied by the source, preserving the instant
and normalizing its presentation to UTC. If unavailable, leave it NULL: do
not substitute the current time, the observation time or a file timestamp.
It does not change the station/observed_at uniqueness key.

For a database initialized before this field was added:

```bash
docker compose exec -T db psql -U uhai -d uhai -v ON_ERROR_STOP=1 < database/migrations/20261007-observation-registered-at.sql
```

The migration adds the nullable field without filling historical timestamps.
