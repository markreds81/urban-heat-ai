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

Compose mounts only `init/01-schema.sql`. This is the canonical definition of
PostGIS, schemas, tables, sequences, constraints, indexes, comments and the
AirQuino import function. All application tables start empty, including catalogs.
No files are imported and the function is never invoked by initialization.

During schema modeling, update this file directly; migration history is deferred
until the model stabilizes. Run it only against an empty database. It does not
update an existing volume and must not be used to reset an existing database.
Legacy SQL under `backend/tests/fixtures/legacy_sql` is only a regression-test
fixture, not a supported database upgrade path.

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

- `uhai.meteo_source`: provider code and display name.
- `uhai.meteo_network`: `fk_meteo_source`, network code and display name.
- `uhai.meteo_station`: `fk_meteo_network`, station `code`, `display_name`,
  elevation and geometry in EPSG:4326.
- `uhai.meteo_observation`: `fk_meteo_station`, `observed_at`, nullable source-system `registered_at`, `temperature`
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
Fresh initialization already uses the agreed names.

## Observation timestamps

- `observed_at`: the instant when the station observed the event.
- `registered_at`: the instant when the system to which the station belongs
  registered that event. This is **not** the UHAI ingestion timestamp.

Both fields use `timestamptz`. `registered_at` is nullable and has no default.
Copy it only when explicitly supplied by the source, preserving the instant
and normalizing its presentation to UTC. If unavailable, leave it NULL: do
not substitute the current time, the observation time or a file timestamp.
It does not change the station/observed_at uniqueness key.

## Prepared AirQuino import function

`init/01-schema.sql` defines `staging.import_airqino` (spelling as requested).
Installing its definition does not invoke it. The manually loaded raw table is
**staging.meteo_airqino** (not staging.airqino or staging.airquino); it must exist
before invoking the function. Initialization now includes its raw columns and `loaded int4 NOT NULL
DEFAULT 0`, without any data.

The function loops over raw rows with `loaded = 0`, matches stations by source=`CNR`,
network code=`AQ` (AirQino) and station code=trimmed `station`, and inserts missing stations
and observations. New stations use the source code as display_name, with no
invented elevation. Existing names are preserved. Coordinates must be EPSG:4326.
Date strings and explicit UTC offsets are combined independently of the session
time zone. registered_at remains NULL because the source does not supply it.
Successful inserts and identical duplicates increment `loaded`; the original raw
fields are preserved. Missing timezone or NaN rows are skipped. Other invalid
input or coordinate/value conflicts roll back that row and leave `loaded = 0`,
with a warning. Unexpected database errors abort the entire call. Returned
counters report rows read, stations inserted, observations inserted and identical
duplicates. Skipped invalid rows equal rows read minus inserted observations
minus duplicates. The source table is locked to serialize processing.

The confirmed import loaded 7,730 rows across 11 stations; 454 rows with missing
timezones or NaN remain at zero. A second invocation inserted no further data.

Before any invocation, verify extT units (`C` or `K`), rh as relative humidity
in percent (`%`), and that bucket_start_timestamp may represent observed_at.
These are required explicit arguments; the observation-time confirmation defaults
to false and prevents accidental promotion of aggregates as instantaneous values.
No bucket duration or end time is inferred. Kelvin is converted only on the
operational insert. Installation and imports must remain separate actions.

`uhai.meteo_station.code` identifies a station within its network;
`display_name` is its human-readable name. The AirQuino function uses `code`.
The original SIR staging field remains `staging.sir_station.external_id`.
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

## SIR operational import

`staging.import_sir()` is installed by `database/init/01-schema.sql`, without
being invoked. The current database has provider `MH` / MeteoHub and network
`SIR` / SIR Toscana; fresh initialization remains data-free. The function
creates these catalog entries if missing.

Only `staging.sir_observation.loaded = 0` rows are considered. Supported inputs
are `B12101` in K and `B13003` in %, from `meteohub` / `sir-toscana`, at level
103/2000 with no second level and timerange `[254,0,0]`. Other variables and
contexts remain pending, not silently marked as imported. No reliability filter
is applied; the source reliability flag remains in staging.

Temperature is converted with `value - 273.15`. Temperature and humidity at the
same station/time share an operational row: missing fields are filled, identical
values reused, and conflicting non-null values are never overwritten.
`registered_at` stays NULL. Successful raw rows increment `loaded`, including
identical duplicates; invalid/conflicting rows remain zero. Unexpected database
errors abort the transaction. Counters distinguish raw rows loaded/skipped from
operational records inserted/updated and duplicates.

Synthetic station codes are `SIR-` plus the MD5 of the hexadecimal EPSG:4326
point EWKB using fixed XDR byte order. They are internal identifiers, not official
SIR codes. Identical coordinates reproduce the same code regardless of staging
PKs; changed coordinates produce a different identity. Collocated records with
different names/elevations are rejected for manual resolution. Original names,
elevations and geometry are preserved. No new official station identifier is inferred.

The function was tested in a disposable database; real SIR promotion has not
been run. To run it explicitly:

```sql
SELECT * FROM staging.import_sir();
```

Regression test (from repository root, development Docker database available):

```bash
.venv/bin/python scripts/tests/test_import_sir_sql.py
```

## ITIS operational import

`staging.import_itis(p_longitude, p_latitude, p_timezone, p_humidity_unit,
p_is_observation_time DEFAULT false)` promotes `staging.meteo_itis` rows with
`loaded = 0`. The existing loaded column is reused. Provider: `ITIS` / ITIS G.
Galileo Arezzo; network: `ITIS` / ITIS Arezzo. These catalogs exist in the current
database and are created on demand by the function; initialization remains empty.
The single station uses internal code `ITIS`, no invented elevation, and caller-
supplied verified EPSG:4326 coordinates. Coordinate conflicts remain pending.

`outtemp` is already Celsius. `outhumidity` requires explicit confirmation of
relative humidity percent (`%`). `dataora` must be YYYY-MM-DD HH:MM:SS; the caller
must supply its verified IANA timezone and confirm observation-time semantics.
No timezone or coordinates are inferred from the school address. Nonexistent
local times and ambiguous one-hour DST transitions (including Europe/Rome) are
left pending rather than choosing an offset. Other raw fields, including
`spastamento_oo`, are not interpreted without source documentation.

Blank/NULL measurement fields become SQL NULL; at least one valid measurement
is required. NaN, invalid values/dates, and conflicts leave loaded unchanged.
Missing operational fields can be filled; non-null values are never overwritten.
Identical duplicates count as successfully processed. Successful rows increment
loaded atomically with operational writes. registered_at remains NULL.
Unexpected database errors abort the transaction. The function is installed but
imported real data on 2026-10-08. Coordinates, timezone and humidity/time semantics
were confirmed by the maintainer on 2026-10-08 (see below).

Regression test: `.venv/bin/python scripts/tests/test_import_itis_sql.py` from
repository root with the development Docker database available. It creates and
drops a disposable database and tests conversion-free Celsius, humidity merging,
UTC timestamps, DST ambiguity, invalid input, conflicts, loaded reset and reruns.

### Confirmed ITIS parameters (2026-10-08)

The maintainer supplied `FV7F+W8 Arezzo`, recovered as `8FMHFV7F+W8`.
The center of this Plus Code cell is latitude 43.4648125, longitude 11.8733125
(EPSG:4326). This is a cell-center position, not a surveyed sensor coordinate.
Decoding follows the Google Open Location Code specification:
https://github.com/google/open-location-code/blob/main/Documentation/Specification/olc_definition.adoc

The maintainer confirmed Italian local time (`Europe/Rome`, with historical
DST rules), relative humidity in percent and dataora as observation time.
The prepared call is (longitude first):

```sql
SELECT * FROM staging.import_itis(
    11.8733125, 43.4648125, 'Europe/Rome', '%', true
);
```

Import executed and committed on 2026-10-08: 648,052 rows examined, 640,245
observations inserted for one station and marked loaded=1. The 7,807 pending
rows comprise 7,735 invalid temperature/humidity records and 72 ambiguous or
nonexistent local timestamps. Original measurements remain untouched; pending
rows retain loaded=0. No existing observations were updated.

## Instantaneous AirQino import (2026-10-09)

`staging.import_airqino2()` reads `staging.meteo_airqino2` rows with loaded=0.
The new raw table and function are in the single data-free init. The live table
received `loaded int4 NOT NULL DEFAULT 0`. No real import has been run.

The maintainer confirmed this dataset contains instantaneous readings and removed
the earlier aggregated AirQino observations from uhai. Use this function for the
new dataset; do not re-promote the old aggregate dataset as instantaneous data.

smart_id matches an existing station code strictly within provider CNR / network
AQ. Missing stations are created with smart_id as code/display_name, source coordinates
and NULL elevation. The CNR/AQ catalog must already exist.
timestamp_utc is interpreted explicitly as UTC, accepting YYYY-MM-DD HH:MM:SS
(or T separator), optional fractional seconds and optional Z/+00:00. temperature
is Celsius and humidity is relative humidity percent. No unit conversion occurs.
registered_at remains NULL. Empty/NULL measurement fields are allowed if at least
one valid value is available; NaN, infinities and out-of-range values are rejected.

On explicit maintainer instruction, valid source coordinates update the existing
station geometry only when the observation is successfully inserted or recognized
as an identical duplicate. Other station attributes stay unchanged. Failed or
conflicting rows roll back all their writes and remain loaded=0. Existing
observations with different values are not overwritten. Successful rows increment
loaded, including identical duplicates; resetting loaded does not duplicate data.

Coordinates are applied in processing order (ctid) rather than observation-time
order; if records contain different positions, the last successfully processed
position wins. No station relocation history is inferred or recorded. Raw source
coordinates are preserved. The returned coordinates_updated counter counts update
events, not distinct stations. Tables are locked to serialize processing.

Returned counters: rows_read, rows_loaded, observations_inserted,
duplicates_skipped, stations_inserted, coordinates_updated, invalid_rows,
observation_conflicts. Unexpected database failures abort the transaction.

Manual invocation: `SELECT * FROM staging.import_airqino2();`
Regression test: `.venv/bin/python scripts/tests/test_import_airqino2_sql.py`.
