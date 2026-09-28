# MeteoHub JSON Lines importer

Python 3.11+; the single dependency is Psycopg 3. From the repository root:

```bash
python3 -m venv .venv
.venv/bin/pip install -r scripts/requirements.txt
# For an existing database, first apply missing migrations; see database/README.md.
.venv/bin/python scripts/import_meteohub.py --validate-only /path/to/export.json
.venv/bin/python scripts/import_meteohub.py /path/to/export.json
# Multiple files or shell-expanded paths are accepted:
.venv/bin/python scripts/import_meteohub.py /path/to/exports/*.json
```

A fresh Compose data volume runs all initialization scripts automatically. The
migration is applied once; do not rerun it or delete a volume to apply it.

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
  `meteo_variable.fk_meteo_unit` references a shared `meteo_unit`; WMO names
  fill missing variable names. FXY is generated from the MeteoHub code.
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

After applying `40-meteo-units.sql` once:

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
local development database with all migrations applied and CREATE DATABASE
permission, available to the development role. Tests cover lossless migration,
backfill, idempotency, unsupported codes, conflicting units and unchanged K/Pa values.
