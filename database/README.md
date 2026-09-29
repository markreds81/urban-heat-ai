# Development database

From the repository root, with Docker Desktop (or Docker Engine and Compose) running:

```bash
docker compose up -d --wait
docker compose exec db psql -U uhai -d uhai
```

Connection: `localhost:5432`, database/user `uhai`, password `uhai_dev_only`.
These credentials are for local development only. Optionally set
`UHAI_DB_PORT` and `UHAI_DB_PASSWORD` in your shell before starting Compose.
The database port is bound to loopback only.

The service uses PostgreSQL 18 and PostGIS 3.6. The upstream image is amd64;
Docker Desktop emulates this platform on Apple Silicon.
See the [upstream image documentation](https://github.com/postgis/docker-postgis).

Data lives in the named volume `uhai-dev_postgis_data`, mounted at
`/var/lib/postgresql` (the PostgreSQL 18 layout). `docker compose down`
keeps the volume. `docker compose down --volumes` permanently deletes it.

Initialization runs only on an empty data volume. Changing credentials or SQL
files does not update an existing database: apply subsequent schema changes
explicitly with `psql` or migrations, without deleting the data volume.
The initialization file enables PostGIS and sets the database time zone to UTC.

## Meteorological schema

Application tables live exclusively in the `uhai` schema:

- `meteo_station`: provenance, network, external identifier, name, elevation
  in metres and WGS84 point geometry (EPSG:4326, longitude/latitude).
- `meteo_unit`: unique unit code, name and optional WMO unit URI.
- `meteo_variable`: unique MeteoHub descriptor code, generated WMO FXY, name
  and `fk_meteo_unit` reference.
- `meteo_observation`: station/variable references, timestamp, value, original
  vertical level and optional reliability flag.

The schema follows the agreement in the chat "Progetto Urban Heat AI": `pkid`
primary keys, `int4` for stations/variables and `int8` for observations,
`fk_<table>` foreign keys and explicit `<table>_seq` sequences used by
`DEFAULT nextval(...)`. Sequences are owned by their respective columns.
Applications can reserve a key with `SELECT nextval('uhai.meteo_station_seq')`
or omit `pkid` and use `INSERT ... RETURNING pkid`. Sequence gaps are normal.

Spatial, source/network and time-series indexes support retrieval. A unique
observation index includes station, variable, timestamp and vertical level,
with `NULLS NOT DISTINCT` to prevent duplicates even when levels are absent.
PostGIS extension objects remain in their upstream default schemas; no UHAI
application tables are created in `public`. No sample observations are seeded.

For an existing database initialized before meteorological tables were added,
apply this script once (it deliberately fails if the schema already exists):

```bash
docker compose exec -T db psql -U uhai -d uhai -v ON_ERROR_STOP=1 < database/init/20-meteo.sql
```


## MeteoHub import

`init/30-meteo-context.sql` adds the second level pair and full time range to
observations and their uniqueness index. Apply it once to existing databases.
See [the importer guide](../scripts/README.md) for commands and semantics.

## Upgrade an existing database to normalized WMO units

After `20-meteo.sql` and `30-meteo-context.sql` have been applied, run once:

```bash
docker compose exec -T db psql -U uhai -d uhai -v ON_ERROR_STOP=1 < database/init/40-meteo-units.sql
.venv/bin/python scripts/import_meteohub.py --sync-catalog
```

The SQL transaction adds `meteo_unit` and its explicit int4 sequence, adds the
foreign key, and derives `wmo_fxy` as a stored generated column (`B12101` →
`012101`). It preserves every non-null legacy `unit` string in the unit table
and links variables before dropping the redundant old column. Variable PKIDs,
observation references and observation values are untouched. The foreign key
remains nullable for unresolved legacy metadata; new imports always require a
verified unit. Non-B codes have NULL FXY rather than an invented identifier.

The second command fills metadata from the reviewed catalog for existing
variables only. SQL migration and catalog synchronization are separate
transactions. If synchronization fails, the structural migration remains applied
and data is preserved; fix the catalog/conflict and rerun only synchronization.
Do not rerun the SQL migration or recreate/delete the data volume.

On a fresh volume Compose runs `40-meteo-units.sql` after earlier scripts.
No variables or units are preloaded: the importer creates only those needed.
See [WMO catalog documentation](../scripts/catalogs/README.md).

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
