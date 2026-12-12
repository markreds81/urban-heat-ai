#!/usr/bin/env python3
"""Import MeteoHub v0.1 JSON Lines into staging.sir_*; one atomic transaction per file."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
from datetime import datetime, timezone

from meteo_catalog import (
    DEFAULT_CATALOG,
    default_catalog,
    load_catalog,
    ensure_variables,
    sync_existing_variables,
)


def number(value, label):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ValueError(f'{label}: expected a finite number')
    return value


def integers(value, size, label):
    if not isinstance(value, list) or len(value) != size:
        raise ValueError(f'{label}: expected {size} entries')
    if any(
        v is not None and (type(v) is not int or not -2147483648 <= v <= 2147483647)
        for v in value
    ):
        raise ValueError(f'{label}: expected int4 or null entries')
    return value


def parse_record(record, catalog=None):
    """Return station metadata, normalized observations and count of null values."""
    catalog = catalog if catalog is not None else default_catalog()
    if record.get('version') != '0.1':
        raise ValueError('only MeteoHub JSON version 0.1 is supported')
    network = record['network']
    if not isinstance(network, str) or not network or len(network) > 50:
        raise ValueError('invalid network')
    ident = record.get('ident')
    if ident is not None and (not isinstance(ident, str) or len(ident) > 100):
        raise ValueError('ident must be a string or null')
    lon = number(record['lon'], 'lon') / 100000
    lat = number(record['lat'], 'lat') / 100000
    if not -180 <= lon <= 180 or not -90 <= lat <= 90:
        raise ValueError('coordinates outside EPSG:4326 bounds')
    stamp = datetime.fromisoformat(record['date'].replace('Z', '+00:00'))
    if stamp.tzinfo is None:
        raise ValueError('timestamp must include a UTC offset')
    stamp = stamp.astimezone(timezone.utc)
    metadata = {}
    for context in record['data']:
        if 'level' not in context and 'timerange' not in context:
            for code, entry in context['vars'].items():
                value = entry['v']
                if code in metadata and metadata[code] != value:
                    raise ValueError(f'conflicting station metadata: {code}')
                metadata[code] = value
    name = metadata.get('B01019')
    if not isinstance(name, str) or not name or len(name) > 255:
        raise ValueError('missing/invalid B01019 station name')
    for code, expected in [('B05001', lat), ('B06001', lon)]:
        if code in metadata and not math.isclose(
            number(metadata[code], code), expected, abs_tol=0.000005, rel_tol=0
        ):
            raise ValueError(f'{code} disagrees with scaled coordinates')
    if metadata.get('B01194', network) != network:
        raise ValueError('B01194 disagrees with network')
    elevation = metadata.get('B07030')
    if elevation is not None:
        number(elevation, 'elevation')
    station = (network, ident, name, elevation, lon, lat)
    observations = []
    missing = 0
    for context in record['data']:
        if 'level' not in context and 'timerange' not in context:
            continue
        level = integers(context['level'], 4, 'level')
        timerange = integers(context['timerange'], 3, 'timerange')
        for code, entry in context['vars'].items():
            if not re.fullmatch(r'B\d{5}', code):
                raise ValueError(f'invalid variable code: {code}')
            catalog.require(code)
            # Quality attributes need a verified mapping; never guess their meaning.
            if set(entry) - {'v', 'a'} or entry.get('a'):
                raise ValueError(
                    f'{code}: unsupported attributes; quality mapping required'
                )
            value = entry['v']
            if value is None:
                missing += 1
                continue
            number(value, code)
            observations.append((code, stamp, value, *level, timerange, None))
    return station, observations, missing


def import_file(conn, path: Path, catalog=None):
    catalog = catalog if catalog is not None else default_catalog()
    stations = {}
    identities = {}
    digest = hashlib.sha256()
    records = missing = observations = 0
    with conn.transaction():
        # Serialize imports, including absent station identities, without schema-wide uniqueness guesses.
        conn.execute(
            'LOCK TABLE staging.sir_unit, staging.sir_station, staging.sir_variable, staging.sir_observation IN SHARE ROW EXCLUSIVE MODE'
        )
        conn.execute(
            '''CREATE TEMP TABLE meteo_import_stage (
            station_key int4, code text, observed_at timestamptz, value float8,
            level_type int4, level_value float8, level_type2 int4, level_value2 float8,
            timerange int4[], reliable boolean) ON COMMIT DROP'''
        )
        with conn.cursor().copy('COPY meteo_import_stage FROM STDIN') as copy:
            with path.open('rb') as source:
                for line_number, line in enumerate(source, 1):
                    digest.update(line)
                    if not line.strip():
                        continue
                    try:
                        station, values, nulls = parse_record(json.loads(line), catalog)
                        network, ident, name, elevation, lon, lat = station
                        identity = (
                            (network, ident)
                            if ident is not None
                            else (network, None, lon, lat)
                        )
                        if identity in identities and identities[identity] != station:
                            raise ValueError(
                                'station identity has conflicting name, elevation or position'
                            )
                        identities[identity] = station
                        key = stations.setdefault(station, len(stations) + 1)
                        for observation in values:
                            copy.write_row((key, *observation))
                        missing += nulls
                        observations += len(values)
                        records += 1
                    except (
                        ValueError,
                        KeyError,
                        TypeError,
                        AttributeError,
                        OverflowError,
                    ) as exc:
                        raise ValueError(f'{path}:{line_number}: {exc}') from exc
                    if records % 100000 == 0:
                        print(
                            f'{path.name}: {records:,} records processed',
                            file=sys.stderr,
                        )
        if records == 0:
            raise ValueError(f'{path}: no records found')
        conn.execute(
            'CREATE TEMP TABLE meteo_import_station_map (local_key int4 PRIMARY KEY, pkid int4) ON COMMIT DROP'
        )
        station_count = 0
        for station, key in stations.items():
            network, ident, name, elevation, lon, lat = station
            rows = conn.execute(
                '''SELECT pkid, display_name, elevation, ST_X(geom), ST_Y(geom)
                FROM staging.sir_station WHERE source='meteohub' AND network=%s
                AND external_id IS NOT DISTINCT FROM %s
                AND (%s::text IS NOT NULL OR (ST_X(geom)=%s AND ST_Y(geom)=%s))''',
                (network, ident, ident, lon, lat),
            ).fetchall()
            if len(rows) > 1:
                raise ValueError(f'ambiguous existing station: {network}/{name}')
            if rows:
                pkid, old_name, old_elevation, old_lon, old_lat = rows[0]
                if (old_name, old_elevation, old_lon, old_lat) != (
                    name,
                    elevation,
                    lon,
                    lat,
                ):
                    raise ValueError(
                        f'existing station metadata differs: {network}/{name}'
                    )
            else:
                pkid = conn.execute(
                    '''INSERT INTO staging.sir_station
                    (source,network,external_id,display_name,elevation,geom)
                    VALUES ('meteohub',%s,%s,%s,%s,ST_SetSRID(ST_MakePoint(%s,%s),4326)) RETURNING pkid''',
                    station,
                ).fetchone()[0]
                station_count += 1
            conn.execute(
                'INSERT INTO meteo_import_station_map VALUES (%s,%s)', (key, pkid)
            )
        codes = [
            row[0]
            for row in conn.execute('SELECT DISTINCT code FROM meteo_import_stage')
        ]
        catalog_counts = ensure_variables(conn, codes, catalog)
        conn.execute(
            '''CREATE TEMP TABLE meteo_import_values ON COMMIT DROP AS
            SELECT DISTINCT m.pkid AS fk_sir_station, v.pkid AS fk_sir_variable,
                s.observed_at,s.value,s.level_type,s.level_value,s.level_type2,s.level_value2,s.timerange,s.reliable
            FROM meteo_import_stage s JOIN meteo_import_station_map m ON m.local_key=s.station_key
            JOIN staging.sir_variable v ON v.code=s.code'''
        )
        key_columns = 'fk_sir_station,fk_sir_variable,observed_at,level_type,level_value,level_type2,level_value2,timerange'
        conflict = conn.execute(
            f'''SELECT 1 FROM meteo_import_values GROUP BY {key_columns}
            HAVING count(*) > 1 LIMIT 1'''
        ).fetchone()
        if conflict:
            raise ValueError(
                'conflicting values for the same observation inside the file'
            )
        condition = ' AND '.join(
            (
                f'o.{c} = s.{c}'
                if c in ('fk_sir_station', 'fk_sir_variable', 'observed_at')
                else f'o.{c} IS NOT DISTINCT FROM s.{c}'
            )
            for c in key_columns.split(',')
        )
        conflict = conn.execute(
            f'''SELECT 1 FROM meteo_import_values s JOIN staging.sir_observation o
            ON {condition} WHERE o.value IS DISTINCT FROM s.value
            OR o.reliable IS DISTINCT FROM s.reliable LIMIT 1'''
        ).fetchone()
        if conflict:
            raise ValueError(
                'file conflicts with stored observations; no data overwritten'
            )
        inserted = conn.execute(
            '''INSERT INTO staging.sir_observation
            (fk_sir_station,fk_sir_variable,observed_at,value,level_type,level_value,
             level_type2,level_value2,timerange,reliable)
            SELECT * FROM meteo_import_values ON CONFLICT DO NOTHING'''
        ).rowcount
    return dict(
        file=str(path.resolve()),
        sha256=digest.hexdigest(),
        records=records,
        observations=observations,
        missing_values=missing,
        stations_inserted=station_count,
        **catalog_counts,
        catalog_sha256=catalog.sha256,
        catalog_retrieved_on=catalog.retrieved_on,
        observations_inserted=inserted,
        duplicates_skipped=observations - inserted,
        imported_at=datetime.now(timezone.utc).isoformat(),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        'files', type=Path, nargs='*', help='MeteoHub v0.1 JSON Lines files'
    )
    parser.add_argument(
        '--catalog',
        type=Path,
        default=DEFAULT_CATALOG,
        help='Verified local WMO catalog',
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        '--sync-catalog',
        action='store_true',
        help='Update existing variable metadata without importing files',
    )
    mode.add_argument(
        '--validate-only',
        action='store_true',
        help='Parse files without connecting to PostgreSQL',
    )
    args = parser.parse_args()
    if args.sync_catalog and args.files:
        parser.error('--sync-catalog does not accept input files')
    if not args.sync_catalog and not args.files:
        parser.error('at least one input file is required')
    try:
        catalog = load_catalog(args.catalog)
        if args.validate_only:
            for path in args.files:
                count = missing = 0
                with path.open('rb') as source:
                    for line_number, line in enumerate(source, 1):
                        if not line.strip():
                            continue
                        try:
                            _, values, nulls = parse_record(json.loads(line), catalog)
                        except (
                            ValueError,
                            KeyError,
                            TypeError,
                            AttributeError,
                            OverflowError,
                        ) as exc:
                            raise ValueError(f'{path}:{line_number}: {exc}') from exc
                        count += len(values)
                        missing += nulls
                if count == 0:
                    raise ValueError(f'{path}: no non-null observations found')
                print(
                    json.dumps(
                        dict(file=str(path), observations=count, missing_values=missing)
                    )
                )
        else:
            import psycopg

            # libpq PG* variables override local development defaults; passwords stay out of argv.
            with psycopg.connect(
                host=os.getenv('PGHOST', '127.0.0.1'),
                port=os.getenv('PGPORT', os.getenv('UHAI_DB_PORT', '5432')),
                dbname=os.getenv('PGDATABASE', 'uhai'),
                user=os.getenv('PGUSER', 'uhai'),
                password=os.getenv(
                    'PGPASSWORD', os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only')
                ),
                connect_timeout=10,
                autocommit=True,
            ) as conn:
                if args.sync_catalog:
                    print(
                        json.dumps(sync_existing_variables(conn, catalog)), flush=True
                    )
                else:
                    for path in args.files:
                        print(json.dumps(import_file(conn, path, catalog)), flush=True)
        return 0
    except Exception as exc:
        print(f'Import failed: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
