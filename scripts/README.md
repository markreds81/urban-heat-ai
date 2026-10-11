> The MeteoHub importer and the SIR audit address only the staging tables
> `staging.sir_station`, `sir_variable`, `sir_observation` and `sir_unit`
> (original values and units). Promotion to the long operational model in
> `uhai` is a separate SQL call (`staging.import_sir()` etc., see
> [database/README.md](../database/README.md)). Run imports only when
> explicitly requested; initialization loads no data. Legacy migration
> fixtures are isolated in backend/tests/fixtures/legacy_sql.

# MeteoHub JSON Lines importer

Python 3.11+; the single dependency is Psycopg 3. From the repository root:

```bash
python3 -m venv .venv
.venv/bin/pip install -r scripts/requirements.txt
# The database must match database/init/*.sql; see database/README.md.
.venv/bin/python scripts/import_meteohub.py --validate-only /path/to/export.json
.venv/bin/python scripts/import_meteohub.py /path/to/export.json
# Multiple files or shell-expanded paths are accepted:
.venv/bin/python scripts/import_meteohub.py /path/to/exports/*.json
```

A fresh Compose data volume runs the database/init/*.sql files automatically,
loading only the fixed providers/networks/variables/contexts. During modeling, no migration history is maintained.
Do not rerun initialization against an existing database or delete its volume.

Connection defaults match the development Compose service. Override with
`PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`; `UHAI_DB_PORT` and
`UHAI_DB_PASSWORD` are also supported. Passwords are not command-line arguments.

## Supported input and scientific meaning

The supplied MeteoHub export is **JSON Lines**, one version `0.1` object per
line, despite its `.json` suffix. The importer streams lines and uses PostgreSQL
COPY into temporary staging tables. It does not accept arbitrary JSON arrays.

- `network`, `ident`, B01019 and B07030 map to network, external ID, name and
  elevation in metres. Source is `meteohub`.
- Integer longitude/latitude are divided by 100000 and stored as WGS84
  EPSG:4326 points (longitude first). B05001/B06001 are checked when present.
- Offset-aware `date` is normalized to UTC. Naive timestamps are rejected.
- Only variable entries in measurement contexts are observations; station and
  calendar metadata are not measurements.
- Values are copied without unit conversion, including temperature. Variable
  codes are resolved through the verified [WMO Table B subset](catalogs/README.md).
  `staging.sir_variable.fk_sir_unit` references a shared `staging.sir_unit`;
  WMO names fill missing variable names. FXY is generated from the MeteoHub code.
  Unknown descriptors or conflicting existing units abort the file. Values
  remain in WMO units: 305.35 K stays 305.35, and Pa is not converted to hPa.
- Both level pairs and all three `timerange` elements are preserved unchanged.
  Level values are not converted to metres. The observation uniqueness index
  includes this context, so instantaneous and accumulated values stay distinct.
- Null measurements are counted and skipped, never replaced by zero. Reliability
  remains unknown (NULL): this sample contains no quality flags. Nonempty
  attributes fail explicitly until their meaning has been mapped.

Station matching uses source/network/external ID, or source/network/coordinates
when `ident` is null. Conflicting names, elevations or locations fail rather
than silently merge stations. No external ID is fabricated.

## Transactions, provenance and repeat imports

One transaction per file: any invalid record or conflicting stored value rolls
back that entire file. Earlier successful files remain committed. Exact repeated
observations are skipped, including NULL levels; different values for the same
identity fail rather than overwrite original data. Imports serialize table
writes to avoid concurrent station duplicates. Plan imports outside other writes.
PostgreSQL sequence gaps after rollback or conflicts are normal.

Raw files are read-only and must be retained. Each committed file prints a JSON
receipt with its absolute path, SHA-256, UTC import time, counts and the
exact catalog SHA-256/retrieval date. Save stdout
alongside the unchanged source, e.g. `... > data/import-receipts.jsonl`; progress
and errors go to stderr. The raw file preserves all source metadata, including
fields not represented in the relational model. Source acquisition time and
licence are not present in the sample: retain the original extraction request
and provider licence separately. Import time is not acquisition time.

`--validate-only` checks parsing and catalog coverage without connecting to the database; database
identity/conflict checks occur only during actual import. The process returns
nonzero on failure. A crash after commit but before the receipt is written can
be recovered by rerunning the file safely.

## Complete metadata for existing observations

After explicitly importing data into the current staging schema, catalog
metadata for existing variables can be synchronized with:

```bash
.venv/bin/python scripts/import_meteohub.py --sync-catalog
```

This only resolves variables already present; it does not preload the catalog
or touch observations. It is repeatable. Existing compatible units are reused,
missing units/names are filled, and existing non-null variable names are kept.
Conflicting unit associations or unsupported legacy codes fail atomically;
review those cases explicitly rather than relabeling historical measurements.
A legacy unit alias (e.g. a different spelling) is not silently assumed equivalent.

`--catalog /path/to/catalog.json` selects another verified local mapping for
validation, import or synchronization. See [catalog documentation](catalogs/README.md)
for source URLs, extension rules and future automated catalog ingestion.

## Verification

```bash
.venv/bin/python -m unittest discover -s scripts/tests -v
UHAI_TEST_DB=1 .venv/bin/python -m unittest discover -s scripts/tests -v
```

Database tests use synthetic records in a rolled-back transaction and a uniquely
named disposable database (created and removed by the test). They require the
local development database and CREATE DATABASE
permission, available to the development role. Tests cover lossless migration,
backfill, idempotency, unsupported codes, conflicting units and unchanged K/Pa values.

## Temperature comparability audit

`analyze_temperatures.py` reads B12101 in a single read-only, repeatable-read
snapshot. It creates an Italian HTML report for discussion, plus JSON and CSV
exports under `data/reports/temperature-audit/` (ignored by Git). It does not
interpolate, change the database, or classify observations as validated.

From the repository root, using the existing virtualenv and PostgreSQL variables:

```bash
.venv/bin/python scripts/analyze_temperatures.py
# Explicit UTC window and optional raw-export reconciliation:
.venv/bin/python scripts/analyze_temperatures.py \
  --start 2026-08-01T00:00:00Z --end 2026-08-08T00:00:00Z \
  --source-jsonl /absolute/path/to/meteohub.json
.venv/bin/python -m unittest discover -s scripts/tests -p 'test_temperature_audit.py' -v
```

Connection settings follow the importer's PG* environment variables and local
fallbacks; no credentials are written to the report. Default time bounds cover
whole UTC days from the first to the last temperature observation. End is
exclusive. Windows longer than 366 days must be split explicitly.

Outputs separate every full measurement context. Cadence is inferred from modal
consecutive timestamp differences, not from a declared acquisition schedule.
Coverage uses that modal cadence and phase over the entire requested window,
including leading/trailing missing slots. It is a diagnostic, not official
network completeness. Tied modes are flagged; the smaller is used deterministically.
Timestamp arrays are retained in memory for the selected temperature window;
observations are read with a server-side cursor. The importer itself is unchanged.

Exact hourly and three-hourly comparisons use UTC clock boundaries. Tolerances
of 15/60 minutes are explicitly separate, backward-looking diagnostic scenarios,
not scientifically simultaneous values. Optional JSONL reconciliation streams
the original file and compares non-null counts for every timestamp; it does not
claim station/value-level identity. Observation, script and station-metadata
fingerprints are recorded, alongside Git HEAD and source-file hash when supplied.

The interpretation of level 103 and timerange 254 follows the linked DB-All.e
documentation. Unit K follows the project's reviewed WMO catalog. Provider-side
sensor processing, quality metadata, urban/rural classification and the rural
reference still require investigation. Generated datasets must not be committed.

## Import receipts

`data/meteohub-import-receipts.jsonl` records executions, not a queue of source
files. The same file/hash may appear repeatedly: read `observations_inserted`
and `duplicates_skipped` to distinguish an initial import from an idempotent
rerun. Older entries refer to the database before its reset. The 2026-10-07
entry explicitly records the `staging` destination and the `sir_*` tables.
Do not deduplicate this execution history merely because filenames match.

In the SIR extract imported on 2026-10-07, all 735,411 records have ident=NULL.
The 405 stations therefore have external_id=NULL; the importer identifies them
using network and coordinates and checks the remaining metadata for conflicts.
Do not invent an external identifier or confuse this fallback with a verified
provider station code. Staging temperatures remain in their original Kelvin units.

## Long-model transition (one-off, 2026-10-10)

`transition_meteo_long.py` (removed on 2026-10-11; see Git history) converted the existing development database from
the wide `uhai.meteo_observation` (`temperature`/`humidity` columns) to the
long model, replaying the staging imports in one guarded transaction. It
rolls back unless `--commit` (with `--backup-file`) is given and every check
passes, and refuses a database that is not in the former wide shape. The
procedure actually used, its checks and results are in
[database/README.md](../database/README.md#transition-of-the-existing-database-2026-10-10);
reports go to ignored `data/reports/meteo-long-transition/`.

SQL import and transition tests (disposable databases, synthetic data):

```bash
UHAI_TEST_DB=1 .venv/bin/python -m unittest discover -s scripts/tests -v
```

