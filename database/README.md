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

Compose mounts the whole `init/` directory; PostgreSQL runs its files in name
order, each in its own transaction. Together they are the canonical
definition of the database:

| File | Contents |
| --- | --- |
| `init/01-schema.sql` | PostGIS, UTC database time zone, schemas, tables, sequences, constraints, indexes, comments |
| `init/02-functions.sql` | Functions and triggers: parsing helpers, plausibility trigger, import functions |
| `init/03-data.sql` | Fixed reference data, as plain `INSERT INTO`: providers, networks, variables, contexts |

Stations, observations and staging tables start empty. No files are imported
and no import function is invoked by initialization.

During schema modeling, update these files directly; there is no migration
history. Run them only against an empty database. They do not update an
existing volume and must not be used to reset an existing database. To change
a function on the existing volume, rerun `init/02-functions.sql` (its
statements are `CREATE OR REPLACE`). The one-off transition of the existing
volume to the long model is described below.
Legacy SQL under `backend/tests/fixtures/legacy_sql` is only a regression-test
fixture, not a supported database upgrade path.

## Staging model (original data)

- `staging.sir_station`: source, network, external ID, display name, elevation,
  and geometry in EPSG:4326.
- `staging.sir_unit`: original unit code, name, WMO URI.
- `staging.sir_variable`: BUFR code, WMO FXY and `fk_sir_unit`.
- `staging.sir_observation`: `fk_sir_station`, `fk_sir_variable`, UTC timestamp,
  original value, both level pairs, time range and reliability (`reliable` is
  NULL in every current row: no quality flag was supplied).
- `staging.meteo_itis`, `staging.meteo_airqino2`, `staging.meteo_skytel`: raw
  text exactly as delivered.
- `staging.meteo_airqino`: the superseded **aggregated** AirQino extract, kept
  only as original data. No importer reads it (see "Decommissioned").

SIR staging preserves the original WMO units (including Kelvin and pascal).
Staging is never read by the API; imports only update its `loaded` markers.

## Operational model

```text
meteo_source 1─N meteo_network 1─N meteo_station 1─N meteo_observation N─1 meteo_variable
                                                                       N─1 meteo_context
```

- `uhai.meteo_source`: uppercase provider `code`, `display_name`.
- `uhai.meteo_network`: `fk_meteo_source`, `code` (unique within the provider),
  `display_name`. The provider is the current supplier, not import history.
- `uhai.meteo_station`: `fk_meteo_network`, `code` (unique within the network),
  `display_name`, `elevation` (metres), `geom` (Point, EPSG:4326).
- `uhai.meteo_variable`: the physical quantities UHAI supports - `code`
  (canonical, uppercase, unique), `display_name`, `unit`, `description`, plus
  `valid_min`/`valid_max` (inclusive physical plausibility bounds, not quality
  control) and `is_circular` (angular quantities must never be averaged or
  coloured linearly). Provider names and BUFR descriptors stay in staging.
- `uhai.meteo_context`: how a value was obtained - `processing`
  (`instant`, `sum`, `mean`, `min`, `max`, `unknown`), `period_seconds` (the
  interval ending at `observed_at`, for statistics), `level_type`
  (`height_above_ground`, `ground_surface`, `unknown`) and `level_height`
  (metres above ground). The definition tuple is unique.
- `uhai.meteo_observation`: `pkid` (int8), `fk_meteo_station`,
  `fk_meteo_variable`, `fk_meteo_context`, `observed_at`, `value`,
  `registered_at`. One row is one available measurement: a missing value has
  no row (never NULL, never zero); valid zeros are rows.

Why the context table: the minimal long model cannot tell an instantaneous
temperature at 2 m from one of unknown height, nor a 15-minute accumulation
from an instantaneous value. The context makes this explicit with a small,
reviewed catalog instead of reintroducing the full BUFR level/timerange model.

### Identity, constraints and indexes

- Identity: `UNIQUE (fk_meteo_station, fk_meteo_variable, observed_at)`.
  The context is **not** part of the identity: two measurements of one
  variable with different contexts can never share station and instant.
  The imports additionally keep one context per station/variable series (a
  new context for an existing series is a conflict), so a series and the map
  layer never choose arbitrarily between contexts. Different stations of one
  layer may have different contexts: the API returns the context of every
  observation and the frontend lists them.
- `ck_meteo_observation_value_finite` rejects NaN and ±Infinity; the trigger
  `trg_meteo_observation_value` rejects values outside the variable's
  `valid_min`/`valid_max` (resolved by FK, never by hardcoded PKs).
- Indexes: the unique index serves station/variable/time series;
  `idx_meteo_observation_variable_time (fk_meteo_variable, observed_at)` serves
  availability, buckets and the layer window (all filter one variable over
  time across stations). The former `observed_at`-only index was removed:
  every query filters the variable first.
- PKs are `pkid` (int4 for catalogs/stations, int8 for observations) with
  owned `<table>_seq` sequences; FKs follow `fk_<table>`. No application
  tables live in `public`.
- Never use `name` as a column or field name in project-defined tables,
  models or contracts: `display_name` is the human-readable label; any other
  meaning gets a specific descriptive name. Raw source fields kept in staging
  and external formats are exempt.

### Observation timestamps

- `observed_at`: the instant the station observed the event; for interval
  statistics, the **end** of the interval (DB-All.e convention).
- `registered_at`: when the source system registered the event - never the
  UHAI ingestion time. Nullable, no default. No current source supplies it, so
  it is NULL everywhere. Both are `timestamptz`, presented in UTC.

## Variable catalog

Fixed reference data loaded by `init/03-data.sql` (variables and contexts).
The imports only look entries up by code and fail if one is missing. Changing
a stored unit, bound or context definition is a deliberate, reviewed act on
the database itself, never a relabel of existing observations.

| Code | Name | Unit | Bounds | Circular |
| --- | --- | --- | --- | --- |
| AIR_TEMP | Air temperature | °C | ≥ −273.15 | no |
| REL_HUMIDITY | Relative humidity | % | 0–100 | no |
| ATM_PRESSURE | Atmospheric pressure (station level, not reduced to MSL) | hPa | ≥ 0 | no |
| WIND_SPEED | Wind speed | m/s | ≥ 0 | no |
| WIND_DIRECTION | Wind direction (from which it blows, from true north) | ° | 0–360 | yes |
| PRECIPITATION | Precipitation, liquid water equivalent, over the context period | mm | ≥ 0 | no |

| Context | Processing | Period | Level |
| --- | --- | --- | --- |
| INSTANT_2M | instant | - | 2 m above ground |
| INSTANT_10M | instant | - | 10 m above ground |
| INSTANT_SURFACE | instant | - | ground/water surface |
| SUM_900S_SURFACE | sum | 900 s ending at `observed_at` | ground/water surface |
| INSTANT_UNKNOWN_LEVEL | instant | - | not documented |
| UNSPECIFIED | not documented | - | not documented (defined, currently unused) |
| INSTANT_4M | instant | - | about 4 m above ground (approximate installation height; AirQino) |

Not added (no source data with a verified meaning): WIND_GUST,
SOLAR_RADIATION, GLOBAL_RADIATION (a distinct second radiation variable would
need a documented physical difference), DEW_POINT (only derivable, and a
derived value must not be presented as observed), SOIL_TEMP, SOIL_MOISTURE and
LEAF_WETNESS (units/scales vary by sensor and none is present). Add them when a
source documents them.

## Source mapping matrix

Definitions: WMO BUFR Table B via the reviewed catalog in
`scripts/catalogs/` (<https://codes.wmo.int/bufr4/b>); DB-All.e levels
(<https://arpa-simc.github.io/dballe/general_ref/ltypes.html>: level 1 = ground
or water surface, 103 = height above ground in mm) and time ranges
(<https://arpa-simc.github.io/dballe/general_ref/tranges.html>: 254 =
instantaneous, 1 = accumulation over P2 seconds, validity time = end of the
interval); maintainer confirmations recorded below.

| Source field | Variable | Original unit | Conversion | Temporal / vertical meaning | Status |
| --- | --- | --- | --- | --- | --- |
| SIR B12101, level 103/2000, [254,0,0] | AIR_TEMP | K | − 273.15 | instant, 2 m (INSTANT_2M) | supported |
| SIR B13003, level 103/2000, [254,0,0] | REL_HUMIDITY | % | none | instant, 2 m | supported |
| SIR B10004, level 1, [254,0,0] | ATM_PRESSURE | Pa | ÷ 100 | instant, at the station (surface level; not MSL) | supported |
| SIR B11001, level 103/10000, [254,0,0] | WIND_DIRECTION | degree true | none | instant, 10 m | supported (see note) |
| SIR B11002, level 103/10000, [254,0,0] | WIND_SPEED | m/s | none | instant, 10 m | supported |
| SIR B13011, level 1, [1,0,900] | PRECIPITATION | kg m-2 | none (1 kg m-2 of water = 1 mm) | sum over the 900 s ending at `observed_at` | supported |
| SIR B13012, level 1, [1,0,900] | - | m | - | fresh snow depth "accumulated" over 900 s | **suspended** |
| SIR other variables/levels/time ranges | - | - | - | - | unsupported (none present today) |
| AirQino2 `temperature` | AIR_TEMP | °C (maintainer) | none | instant (maintainer, 2026-10-09); about 4 m above ground (maintainer, 2026-10-13; INSTANT_4M) | supported |
| AirQino2 `humidity` | REL_HUMIDITY | % (maintainer) | none | same (INSTANT_4M) | supported |
| SkyTel `temperature` | AIR_TEMP | °C (maintainer, 2026-10-11) | none | instant (maintainer); height not documented (INSTANT_UNKNOWN_LEVEL) | supported |
| SkyTel `humidity` | REL_HUMIDITY | % (maintainer) | none | INSTANT_UNKNOWN_LEVEL | supported |
| ITIS `outtemp` | AIR_TEMP | °C (data owner, 2026-10-08) | none | instant (`dataora` is the measurement instant); height not documented (INSTANT_UNKNOWN_LEVEL) | supported |
| ITIS `outhumidity` | REL_HUMIDITY | % (data owner) | none | INSTANT_UNKNOWN_LEVEL | supported |
| ITIS `maxouttemp`, `minouttemp` | - | °C? | - | interval extremes; interval length not documented | suspended |
| ITIS `intemp`, `inhumidity` | - | - | - | apparently indoor readings: not outdoor air | suspended |
| ITIS `pressure` | - | hPa-like (974.8–1039.9) | - | station vs sea-level reduction not documented | suspended |
| ITIS `windspeed`, `maxwindspeed` | - | m/s-like (multiples of 0.44704 = 1 mph) | - | averaging period and gust definition not documented; `maxwindspeed` is not assumed to be a gust | suspended |
| ITIS `winddirection`, `maxwinddirection` | - | ° (16 sectors) | - | contains −22.5 (apparent sentinel); averaging not documented | suspended |
| ITIS `precipitation` | - | ? | - | 208.08–210.39, nearly constant: looks like a counter with unknown reset; no differences derived | suspended |
| ITIS `maxprecipitationrate` | - | ? | - | rate unit not documented | suspended |
| ITIS `solarrad`, `maxsolarrad` | - | - | - | always NULL | no data |
| ITIS `uv`, `maxuv`, `extrarad`, `et` | - | - | - | constants −0.1, −32768, 0: no sensor/sentinels | no data |
| ITIS `forecast`, `numwindsamples` | - | - | - | forecast code and diagnostic count, not observations | not observations |
| ITIS `controllo`, `spastamento_oo` | - | - | - | empty / meaning not documented | not interpreted |

Notes:

- B11001: 0° occurs with non-zero speed (197 cases) and non-zero directions
  with zero speed (364): no "0 = calm" or "360 = north" convention is inferred;
  values are stored as delivered (0–359 observed).
- B13012 is suspended because the WMO element (reference value −2, scale 2)
  can encode −0.01/−0.02 m, and 1,613 zero and some negative values (min
  −0.02 m) are present, while the reviewed sources do not document those
  special values or what a 900 s "accumulated" depth means here. The 8,202
  values stay in staging.
- Values not mapped stay in staging; the imports report them as
  `measurements_unsupported`.

## Import functions

Each import is an explicit call; initialization never invokes one. ITIS and
AirQino share the same set-based steps over temporary work tables
(`staging.create_meteo_import_tables`, `staging.promote_meteo_measurements`,
`staging.finish_meteo_new_stations`, `staging.complete_meteo_import_rows`):
every staging row is unpivoted into one candidate measurement per supported
field (`CROSS JOIN LATERAL`). `staging.import_sir` and `staging.import_skytel`
apply the same rules in a single SQL statement without work tables (SIR: one
measurement per staging row, station codes computed per staging station),
because the temporary-table version did not complete in two hours on 10.8
million SIR rows; they create only stations that receive an observation.
The rules are:

- absent value (NULL, blank, literal `NULL`): no measurement;
- unparsable text, NaN, ±Infinity or outside the variable bounds: `invalid`;
- source rows (loaded or not) giving different values for the same
  station/variable/instant: `conflict` for all of them - no row wins;
- an identical stored value and context: `duplicate`; a different stored
  value or context, or a series already using another context: `conflict`;
  stored values are never overwritten;
- identical repetitions within the source: inserted once, the rest `duplicate`;
- otherwise `inserted` (in station/variable/time order).

Row-level problems (unparsable or ambiguous timestamp, invalid station code or
coordinates, conflicting station metadata, no available supported value)
reject the row as a whole. Unexpected database errors are not caught: they
abort the call and its transaction. Stations created by a call that end up
without any observation are removed again (no orphan stations).

Returned columns (identical for the four functions): `rows_read`,
`rows_loaded`, `rows_rejected`, `measurements_inserted`,
`measurements_duplicate`, `measurements_invalid`, `measurements_conflict`,
`measurements_unsupported`, `stations_inserted`, `coordinates_updated`,
`coordinate_conflicts` (the last two are non-zero only for AirQino and SkyTel).

### `loaded` markers and replay

- Default call: reads rows with `loaded = 0` and increments `loaded` only for
  rows whose every available supported measurement was `inserted` or
  `duplicate`. A row with any invalid or conflicting measurement stays at 0
  even if its other measurements were imported, so nothing becomes
  unrecoverable; rerunning is idempotent (the imported ones become duplicates).
- `p_replay => true`: rereads **every** row regardless of `loaded`, writes no
  marker and never modifies staging. Used to rebuild observations and to pick
  up newly supported variables in rows already marked.
- Unsupported fields never block a row's marker; when a mapping is added,
  replay (or resetting markers explicitly) picks them up.
- To detect disagreeing source rows, every call parses the whole source table
  (not only pending rows): ITIS takes about a minute even for a few pending rows.

### Calls

```sql
SELECT * FROM staging.import_sir();                       -- MH / SIR
SELECT * FROM staging.import_itis(
    11.8733125, 43.4648125, 'Europe/Rome', '%', true);    -- ITIS / ITIS
SELECT * FROM staging.import_airqino2();                  -- CNR / AQ
SELECT * FROM staging.import_skytel();                    -- SKYTEL / STA
-- Rebuild without touching staging: add p_replay => true, e.g.
SELECT * FROM staging.import_sir(p_replay => true);
```

### SIR (`staging.import_sir`)

Provider `MH` / MeteoHub, network `SIR` / SIR Toscana (from `init/03-data.sql`).
Only `meteohub` / `sir-toscana` staging stations and the mappings of
`staging.sir_measurement_mapping()` (variable, unit, level, second level NULL,
time range) are supported; a mapped variable with a different unit is
`invalid`. Synthetic station codes are `SIR-` plus the MD5 of the hexadecimal
EPSG:4326 point EWKB in fixed XDR byte order: internal identifiers, not
official SIR codes (all staging `external_id` values are NULL). Identical
coordinates reproduce the same code; collocated staging stations with
different names/elevations, or an operational station with different
metadata, reject their rows for manual resolution. Names, elevations and
geometry are copied unchanged. No reliability filter is applied.

### ITIS (`staging.import_itis`)

`staging.import_itis(p_longitude, p_latitude, p_timezone, p_humidity_unit,
p_is_observation_time DEFAULT false, p_replay DEFAULT false)`. Provider
`ITIS` / ITIS G. Galileo Arezzo, network `ITIS` / ITIS Arezzo, single station
`ITIS` with the caller-supplied coordinates and no invented elevation; a
coordinate conflict with the stored station aborts the call. `dataora`
(`YYYY-MM-DD HH:MM:SS`) is local time in the supplied IANA zone; nonexistent
and ambiguous one-hour DST times are rejected rather than guessing an offset.

Confirmed by the maintainer on 2026-10-08: Plus Code `FV7F+W8 Arezzo`
(`8FMHFV7F+W8`), cell centre latitude 43.4648125, longitude 11.8733125
(EPSG:4326; a cell centre, not a surveyed sensor position), decoded per the
[Open Location Code specification](https://github.com/google/open-location-code/blob/main/Documentation/Specification/olc_definition.adoc);
`Europe/Rome`; `outtemp` in Celsius; `outhumidity` in percent; `dataora` is
the instant of the measurement, so `outtemp`/`outhumidity` are instantaneous
values. The sensor height is not documented: context INSTANT_UNKNOWN_LEVEL
(until 2026-10-10 these observations used UNSPECIFIED; see "Corrections").

### AirQino instantaneous (`staging.import_airqino2`)

Provider `CNR` / CNR, network `AQ` / AirQino (from `init/03-data.sql`). `smart_id` is
the station code; missing stations are created with it as code and display
name, no elevation. `timestamp_utc` is UTC (`YYYY-MM-DD HH:MM:SS`, optional
`T`, fraction, `Z`/`+00:00`), independent of the session time zone.
Temperature is Celsius and humidity percent (maintainer, 2026-10-09). The
sensors are installed about 4 m above ground (maintainer, 2026-10-13): context
INSTANT_4M (INSTANT_UNKNOWN_LEVEL until then; see "AirQino sensor height").

Coordinates (creation and updates authorized by the maintainer) are derived
from the **whole** staging table on every call - loaded rows included - never
from the rows of one call, so incremental imports and replays converge, and
`ctid`, physical order and batch boundaries play no role:

- **Admissible reading**: a non-rejected row with at least one valid
  measurement and no measurement in conflict (source rows disagreeing on the
  value, or a stored value that differs). An invalid measurement alone (e.g.
  NaN temperature with valid humidity) does not exclude the row; a conflicting
  one does. Rejected rows never provide coordinates.
- **Position**: the coordinates of the most recent `observed_at` whose
  admissible readings all agree. Late older readings therefore never move a
  station.
- **Geographic conflict**: admissible readings at the most recent instant
  with discordant coordinates. No coordinate is preferred (no "smallest
  latitude" rule): the station takes the most recent non-ambiguous position,
  the conflict is counted in `coordinate_conflicts` and reported with a
  `WARNING`.
- **No resolvable position**: an existing station keeps its geometry; a new
  station is not created (no position is invented) and its valid measurements
  stay pending as `conflict` until resolvable.

`coordinates_updated` counts stations moved. Because the position follows the
admissible (hence stored) readings, a newer source row that turns the latest
reading into a value conflict moves the station back to the previous
admissible position - exactly what a replay yields. No relocation history is
recorded; raw coordinates stay in staging.

### SkyTel (`staging.import_skytel`)

Provider `SKYTEL` / SkyTel Arezzo, network `STA` / SkyTel Arezzo (from
`init/03-data.sql`). SkyTel Arezzo is a private organization with, at present,
a single site in Arezzo; the network level leaves room for further sites.
`station` is a Weather Underground personal weather station ID and becomes the
station code; no elevation. `observedat` is UTC (`YYYY-MM-DDTHH:MM:SSZ`),
temperature Celsius, humidity percent, all instantaneous (maintainer,
2026-10-11); sensor height not documented: context INSTANT_UNKNOWN_LEVEL.

| Code | Display name (maintainer) | References |
| --- | --- | --- |
| IARAREZZ2 | SkyTel - Via Fiorentina 218/A, Arezzo | <https://maps.app.goo.gl/rrXcoAN2YjKgM1kU9>, <https://meteo.skytel.it/>, <https://www.wunderground.com/dashboard/pws/IARAREZZ2> |
| ITOSCANA327 | Località Stroppiello | <https://maps.app.goo.gl/FZNrCb778ReGbBtx7>, ik5qkk.altervista.org, <https://www.wunderground.com/dashboard/pws/ITOSCANA327> |

The labels are set when the import creates a station (any other code is
labelled with itself) and never overwrite an existing label. The links are
recorded here only: the station table has no column for them.

- **Missing-value placeholder**: a row with temperature **and** humidity both
  exactly 0 is rejected (maintainer decision, 2026-10-11) and stays at
  `loaded = 0`; a single zero is a valid measurement, also when the other
  value is absent or unparsable (such a row was rejected by mistake until
  2026-10-13; the extract loaded on 2026-10-13 contains none).
- **Coordinates**: the same whole-table rule as AirQino (below). The source
  coordinates of each station differ only in precision (e.g. `43.471638` vs
  `43.47163773`, well under one metre), so no conflict arises; each station
  takes the coordinates of its most recent admissible reading.
- Everything else is imported as delivered: no quality control beyond the
  catalog's physical bounds.

Import run on 2026-10-13 (development database, after rehearsals rolled
back with identical counts). It replaces the hourly extract imported on
2026-10-11 (179,767 rows loaded, 176 rejected, 359,534 measurements), whose
`STA` observations and staging rows had been removed beforehand by the
maintainer; the stations and their labels were kept.

| Station | Rows | Rejected (0/0) | AIR_TEMP | REL_HUMIDITY | Period (UTC) |
| --- | ---: | ---: | ---: | ---: | --- |
| IARAREZZ2 | 1,106,396 | 711 | 1,105,685 | 1,105,685 | 2015-08-01 17:49 – 2026-10-12 20:29 |
| ITOSCANA327 | 1,016,327 | 233 | 1,016,088 | 1,016,094 | 2015-08-10 17:33 – 2026-10-12 20:14 |

Total 4,243,552 measurements, no invalid values, no duplicates, no
conflicts, no coordinate change; 2,121,779 rows loaded; 17,302,567
operational observations afterwards; 5 min 25 s. The cadence is one reading
every 5 minutes (median step 5 min; 10th-90th percentile 4 min 58 s - 5 min
2 s).

Anomalies reported as delivered (imported unchanged, not corrected):

- the 944 rejected 0/0 rows;
- 6 ITOSCANA327 rows on 2025-12-02 from 13:14 to 13:38 UTC without
  temperature and with humidity 1.0 % (only REL_HUMIDITY is stored);
- IARAREZZ2 2016-04-20 13:58 and 14:03 UTC: −29.1 °C, within the physical
  bounds but implausible for Arezzo in April;
- 1,797 relative humidity values above 0 and below 5 % (1,794 ITOSCANA327,
  3 IARAREZZ2).

**Re-import.** Importing a new extract into the same table is safe: new instants
are inserted, instants already stored with the same value are duplicates,
and a different value at a stored instant is a `conflict` - never an
overwrite. If the new extract must **replace** the current one, do it
deliberately, on explicit maintainer request, in one transaction: delete the
`STA` observations, replace the content of `staging.meteo_skytel`, then run
the import (stations and their labels are kept):

```sql
BEGIN;
DELETE FROM uhai.meteo_observation o
    USING uhai.meteo_station s, uhai.meteo_network n
    WHERE o.fk_meteo_station = s.pkid AND s.fk_meteo_network = n.pkid AND n.code = 'STA';
-- replace staging.meteo_skytel rows here (keep a copy of the old extract)
SELECT * FROM staging.import_skytel();
COMMIT;
```

### Decommissioned: aggregated AirQino

`staging.import_airqino` promoted the aggregated `staging.meteo_airqino`
extract (bucket starts) as if instantaneous. The maintainer removed its
observations on 2026-10-09; the function was dropped on 2026-10-10 and is no
longer in the init. The raw table remains, unread, as original data.

## Transition of the existing database (2026-10-10)

The development volume held the wide model (`temperature`/`humidity`
columns). `scripts/transition_meteo_long.py` converted it once, in a single
transaction (the script and its test were removed on 2026-10-11 and remain in
Git history, commit `09f53fb`); it is not a migration framework and refuses any database not in
that exact wide shape. Steps actually used:

1. Backup (in ignored `data/backups/`):
   ```bash
   docker exec uhai-dev-db-1 pg_dump -U uhai -d uhai -Fc > data/backups/uhai-before-meteo-long-20261010.dump
   docker exec uhai-dev-db-1 pg_dump -U uhai -d uhai -s > data/backups/uhai-schema-before-meteo-long-20261010.sql
   ```
2. Rehearsal on a restored copy (`pg_restore` into `uhai_rehearsal`), first
   rolled back, then committed and exercised through the API; dropped after.
3. Real run: `.venv/bin/python scripts/transition_meteo_long.py --commit
   --backup-file data/backups/uhai-before-meteo-long-20261010.dump`.

Inside the transaction the runner guards the target (database name, wide
shape, no dependent views/FKs), locks staging and operational tables,
fingerprints every staging table and the existing source/network/station rows,
snapshots the wide values, drops the old import functions and
`uhai.meteo_observation` (RESTRICT, never CASCADE), executed the
"meteo observation model" block of the then single `init/01-schema.sql`, replays the
three imports with `p_replay => true`, and commits only if: every wide value
is reproduced exactly or its absence is explained by a classified
conflict/invalid outcome; staging and pre-existing catalog rows are unchanged;
no series has several contexts; no value violates its bounds; no station is
left without observations. Without `--commit` it always rolls back. Reports:
`data/reports/meteo-long-transition/` (ignored).

Result (committed 2026-10-10T14:16Z):

| Network | Variable | Context | Observations | Stations | Period (UTC) |
| --- | --- | --- | ---: | ---: | --- |
| CNR/AQ | AIR_TEMP | INSTANT_UNKNOWN_LEVEL (INSTANT_4M since 2026-10-13) | 499,010 | 11 | 2026-06-01 – 2026-08-31 |
| CNR/AQ | REL_HUMIDITY | INSTANT_UNKNOWN_LEVEL (idem) | 499,010 | 11 | 2026-06-01 – 2026-08-31 |
| ITIS/ITIS | AIR_TEMP | UNSPECIFIED (INSTANT_UNKNOWN_LEVEL since the correction below) | 640,221 | 1 | 2013-12-31 – 2026-10-06 |
| ITIS/ITIS | REL_HUMIDITY | UNSPECIFIED (idem) | 640,245 | 1 | 2013-12-31 – 2026-10-06 |
| MH/SIR | AIR_TEMP | INSTANT_2M | 163,976 | 264 | 2026-08-01 – 2026-08-07 |
| MH/SIR | REL_HUMIDITY | INSTANT_2M | 116,799 | 208 | 2026-08-01 – 2026-08-07 |
| MH/SIR | ATM_PRESSURE | INSTANT_SURFACE | 17,341 | 30 | 2026-08-01 – 2026-08-07 |
| MH/SIR | WIND_DIRECTION | INSTANT_10M | 81,310 | 146 | 2026-08-01 – 2026-08-07 |
| MH/SIR | WIND_SPEED | INSTANT_10M | 81,310 | 146 | 2026-08-01 – 2026-08-07 |
| MH/SIR | PRECIPITATION | SUM_900S_SURFACE | 266,473 | 397 | 2026-08-01 – 2026-08-07 |

Total 3,005,695 measurements. Of the 2,559,265 wide temperature/humidity
values (1,303,209 + 1,256,056), 2,559,261 are reproduced identically. The
other 4 belong to SMART270 at 2026-07-01 13:35 and 19:21 UTC, where two source
rows disagree (36.0/36.2 °C and 36.0/35.7 %; 28.2/28.3 °C and 50.1/49.8 %):
the wide import had kept whichever row it processed first; the long import
stores neither (8 conflicting measurements, rows left as they were). 141 SIR
stations were added (stations with only pressure, wind or precipitation).
Staging tables, loaded markers, existing sources/networks/stations and
`uhai.comu_geom` are unchanged. ITIS: 7,807 rows rejected (7,741 with no
temperature or humidity; the rest nonexistent/ambiguous DST times),
9,705,258 non-empty values in suspended columns. SIR: 8,202 B13012 values
suspended.

Recovery: the custom-format dump restores the whole pre-transition database
(e.g. `pg_restore -d <new database>` for inspection); the schema-only file
preserves the old function definitions.

Remaining DDL differences between the live volume and a fresh init are
historical names only: NOT NULL constraint names
`meteo_station_external_id_not_null` and `airqino_loaded_not_null`, and the
column order of `meteo_station` (from earlier renames).

## Corrections applied to the existing database (2026-10-10)

Applied in one transaction after a backup
(`data/backups/uhai-before-display-name-itis-context-20261010.dump`), with
before/after fingerprints; no observation was deleted or reimported and no
import or replay ran on real data:

1. `uhai.meteo_variable.name` renamed to `display_name` (`ALTER TABLE ...
   RENAME COLUMN`, plus its NOT NULL constraint name): contents, PKs and
   relations unchanged.
2. Import functions reinstalled from this init (`meteo_variable_definitions`,
   `import_sir`, `import_itis`, `import_airqino2` dropped first because their
   result columns changed); `ensure_meteo_catalog()` confirmed the stored
   catalog.
3. ITIS context: 1,280,466 observations (640,221 AIR_TEMP + 640,245
   REL_HUMIDITY) of source ITIS / network ITIS moved from UNSPECIFIED to
   INSTANT_UNKNOWN_LEVEL, resolved by codes. Values, timestamps,
   `registered_at`, stations, staging data and `loaded` markers verified
   identical; total observations unchanged (3,005,695); one context per series.

## AirQino sensor height (2026-10-13)

The maintainer stated that the AirQino sensors are installed about 4 m above
ground. In one transaction on the development database: context `INSTANT_4M`
(instant, `height_above_ground`, 4 m; also in `init/03-data.sql`) was added;
the 998,020 CNR/AQ observations (499,010 AIR_TEMP + 499,010 REL_HUMIDITY, 11
stations) were moved from INSTANT_UNKNOWN_LEVEL to INSTANT_4M, resolved by
codes; `staging.import_airqino2` was reinstalled with the new context. Values,
timestamps, `registered_at` and stations verified identical; total
observations unchanged (13,059,015); one context per series. The height is
approximate and applies to the whole network, not a per-station survey.

## Init split applied to the existing database (2026-10-11)

The single init file was split into `01-schema.sql`, `02-functions.sql` and
`03-data.sql`. The fixed catalogs are now plain `INSERT INTO` statements, so
`staging.ensure_meteo_catalog()`, `staging.meteo_variable_definitions()` and
`staging.meteo_context_definitions()` were removed, and the imports no longer
create providers, networks or catalog entries. On the existing volume, in one
transaction: the stored providers, networks, variables and contexts were
verified identical to `03-data.sql` (pkids differ in order only; references
are resolved by code), the three functions were dropped and
`02-functions.sql` was rerun. No data were modified (3,005,695 observations).

## Regression tests

From the repository root with the development Docker database available:

```bash
UHAI_TEST_DB=1 .venv/bin/python -m unittest discover -s scripts/tests -v
```

`test_import_sir_sql.py`, `test_import_itis_sql.py`,
`test_import_airqino2_sql.py` and `test_import_skytel_sql.py` create and drop disposable databases from
the `init/*.sql` files (synthetic data only).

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

`scripts/import_sentinel2.py` reads delivered CSV/gzip and adjacent JSON
directly into normalized `uhai` tables. No persistent or temporary staging
table is used. Python holds one bounded batch, a pixel-ID map and a compact duplicate bitmap
(one bit per crop cell; under 1 MB for these 10 m windows).
No real delivery was imported while developing this CLI.

```bash
.venv/bin/python scripts/import_sentinel2.py --input /path/to/delivery --provider SIGEO --check-only
.venv/bin/python scripts/import_sentinel2.py --input /path/to/delivery --provider SIGEO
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
Only psycopg from `scripts/requirements.txt` is needed for database imports;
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

Tests: `python -m unittest discover -s scripts/tests -p test_import_sentinel2.py -v`.
Set `UHAI_TEST_DB=1` for rollback-only PostgreSQL integration tests using the
configured connection. These consume sequence values but retain no fixtures.


## Direct Landsat and Sentinel-3 imports — 31 October 2026

Two CLIs use `scripts/thermal_import.py` for bounded streaming, without staging:

```bash
.venv/bin/python scripts/import_landsat.py --input /path/to/delivery --provider SIGEO --check-only
.venv/bin/python scripts/import_sentinel3.py --input /path/to/delivery --provider SIGEO --check-only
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

Tests: `python -m unittest discover -s scripts/tests -p test_thermal_import.py -v`;
set `UHAI_TEST_DB=1` for rollback-only database coverage. Run the existing
`test_import_sentinel2.py` suite after changes to shared schema.


## Period catalog deliveries — 7 November 2026

The October 2025 – October 2026 delivery describes each product with one
period catalog JSON. The earlier per-file sidecar layout is still accepted;
CSV columns are the same in both.

```bash
D="/path/to/BigData/Satellite"   # the delivery folder
.venv/bin/python scripts/import_sentinel2.py --input "$D" --provider SIGEO --check-only
.venv/bin/python scripts/import_landsat.py --input "$D" --provider SIGEO --check-only
.venv/bin/python scripts/import_sentinel3.py --input "$D" --provider SIGEO --check-only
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

## Quality-filtered model dataset

See [MODEL_DATASET.md](MODEL_DATASET.md) for policy v1 ordinary views and the
scene-scoped `uhai.model_dataset_v1` function. No materialized observation copies
are created. This quality selection does not change scientific acceptance.
