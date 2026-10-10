#!/usr/bin/env python3
"""One-off transition of an existing UHAI database from the wide
``uhai.meteo_observation`` (``temperature``/``humidity`` columns) to the long
model of database/init/01-schema.sql, rebuilt from the original staging data.

Not a migration framework: it targets exactly the wide model of 2026-10-09 and
refuses anything else. Everything runs in ONE transaction:

1. guard the target (database name, wide shape, no dependent objects);
2. snapshot the wide temperature/humidity values and fingerprints of every
   staging table and of the existing source/network/station rows;
3. drop the old import functions (including the decommissioned aggregated
   ``staging.import_airqino``) and ``uhai.meteo_observation`` (RESTRICT, never
   CASCADE), then execute the canonical "meteo observation model" block of
   01-schema.sql verbatim;
4. replay the SIR, ITIS and AirQino2 imports (``p_replay => true``: every
   staging row is reread, no staging data or loaded marker is modified);
5. verify: every wide value is reproduced exactly or its absence is explained
   by a classified conflict/invalid outcome; staging and pre-existing
   stations are unchanged; one context per station/variable series;
6. write a JSON/Markdown report and COMMIT only with ``--commit`` and only if
   every check passed; otherwise ROLLBACK (a full rehearsal on real data).

Usage (repository root; PG* variables as for scripts/import_meteohub.py):

    .venv/bin/python scripts/transition_meteo_long.py            # rehearsal
    .venv/bin/python scripts/transition_meteo_long.py --commit \\
        --backup-file data/backups/<dump>                         # real run
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = ROOT / 'database' / 'init' / '01-schema.sql'
BLOCK_BEGIN = '-- >>> meteo observation model'
BLOCK_END = '-- <<< meteo observation model'

# Confirmed by the maintainer on 2026-10-08 (database/README.md).
# Executed without parameters, so '%' is literal.
ITIS_CALL = "SELECT * FROM staging.import_itis(11.8733125, 43.4648125, 'Europe/Rome', '%', true, p_replay => true)"
IMPORTS = (
    ('SIR', 'SELECT * FROM staging.import_sir(p_replay => true)'),
    ('ITIS', ITIS_CALL),
    ('AQ', 'SELECT * FROM staging.import_airqino2(p_replay => true)'),
)
OLD_FUNCTIONS = (
    'staging.import_airqino(text, text, boolean)',
    'staging.import_sir()',
    'staging.import_itis(double precision, double precision, text, text, boolean)',
    'staging.import_airqino2()',
)
STAGING_TABLES = (
    'staging.sir_unit', 'staging.sir_station', 'staging.sir_variable', 'staging.sir_observation',
    'staging.meteo_airqino', 'staging.meteo_itis', 'staging.meteo_airqino2',
)
WIDE_TO_LONG = (('temperature', 'AIR_TEMP'), ('humidity', 'REL_HUMIDITY'))


class TransitionError(Exception):
    """The target is not the expected wide database, or a check failed."""


def model_block() -> str:
    text = SCHEMA_SQL.read_text()
    start, end = text.find(BLOCK_BEGIN), text.find(BLOCK_END)
    if start < 0 or end < start:
        raise TransitionError(f'markers not found in {SCHEMA_SQL}')
    block = text[start:end]
    if '\\' in ''.join(line[:1] for line in block.splitlines()):
        raise TransitionError('the model block must not contain psql meta-commands')
    return block


def fingerprint(cur, relation: str, where: str = 'TRUE') -> dict:
    # Order-independent: count plus the sum of 64-bit hashes of each row's text.
    cur.execute(f'SELECT count(*) AS rows, coalesce(sum(hashtextextended(t::text, 0)), 0)::text AS hash '
                f'FROM {relation} t WHERE {where}')
    return dict(cur.fetchone())


def guard(cur, expected_database: str) -> None:
    cur.execute('SELECT current_database() AS db')
    database = cur.fetchone()['db']
    if database != expected_database:
        raise TransitionError(f'connected to {database!r}, expected {expected_database!r}')
    cur.execute('''SELECT column_name FROM information_schema.columns
                   WHERE table_schema = 'uhai' AND table_name = 'meteo_observation' ''')
    columns = {row['column_name'] for row in cur.fetchall()}
    if not {'temperature', 'humidity'} <= columns or 'fk_meteo_variable' in columns:
        raise TransitionError(f'uhai.meteo_observation is not the expected wide model: {sorted(columns)}')
    cur.execute("SELECT to_regclass('uhai.meteo_variable') AS v, to_regclass('uhai.meteo_context') AS c")
    row = cur.fetchone()
    if row['v'] is not None or row['c'] is not None:
        raise TransitionError('long-model catalog tables already exist')
    # Foreign keys or views depending on the table would block DROP ... RESTRICT
    # anyway; report them explicitly instead of an opaque error.
    cur.execute('''
        SELECT conrelid::regclass::text AS dependent FROM pg_constraint
        WHERE confrelid = 'uhai.meteo_observation'::regclass
        UNION ALL
        SELECT DISTINCT r.ev_class::regclass::text FROM pg_depend d JOIN pg_rewrite r ON r.oid = d.objid
        WHERE d.classid = 'pg_rewrite'::regclass AND d.refobjid = 'uhai.meteo_observation'::regclass
          AND r.ev_class <> 'uhai.meteo_observation'::regclass''')
    dependents = [row['dependent'] for row in cur.fetchall()]
    if dependents:
        raise TransitionError(f'objects depend on uhai.meteo_observation: {dependents}')


def snapshot_wide(cur) -> dict:
    cur.execute('''CREATE TEMP TABLE transition_wide ON COMMIT DROP AS
                   SELECT fk_meteo_station, observed_at, temperature, humidity FROM uhai.meteo_observation''')
    cur.execute('''
        SELECT src.code AS source, n.code AS network, count(*) AS rows,
               count(w.temperature) AS temperature, count(w.humidity) AS humidity,
               count(DISTINCT w.fk_meteo_station) AS stations,
               min(w.observed_at) AS first_observed_at, max(w.observed_at) AS last_observed_at
        FROM transition_wide w
        JOIN uhai.meteo_station s ON s.pkid = w.fk_meteo_station
        JOIN uhai.meteo_network n ON n.pkid = s.fk_meteo_network
        JOIN uhai.meteo_source src ON src.pkid = n.fk_meteo_source
        GROUP BY 1, 2 ORDER BY 1, 2''')
    return {f"{row['source']}/{row['network']}": row for row in cur.fetchall()}


def run_imports(cur) -> dict:
    cur.execute('''CREATE TEMP TABLE transition_status (
        import text, station_pkid int4, variable_code text, observed_at timestamptz,
        value float8, status text) ON COMMIT DROP''')
    results = {}
    for name, call in IMPORTS:
        started = time.monotonic()
        cur.execute(call)
        results[name] = dict(cur.fetchone(), seconds=round(time.monotonic() - started, 1))
        cur.execute('''INSERT INTO transition_status
                       SELECT %s, station_pkid, variable_code, observed_at, value, status
                       FROM pg_temp.meteo_import_measurement WHERE selected''', (name,))
    cur.execute('CREATE INDEX ON transition_status (station_pkid, variable_code, observed_at)')
    cur.execute('CREATE INDEX ON transition_wide (fk_meteo_station, observed_at)')
    cur.execute('ANALYZE uhai.meteo_observation')
    cur.execute('ANALYZE transition_status')
    cur.execute('ANALYZE transition_wide')
    return results


def compare_wide(cur) -> dict:
    """Every wide temperature/humidity value against the long table."""
    comparison = {}
    for column, code in WIDE_TO_LONG:
        cur.execute(f'''
            WITH wide AS (
                SELECT w.fk_meteo_station, w.observed_at, w.{column} AS value
                FROM transition_wide w WHERE w.{column} IS NOT NULL
            ), joined AS (
                SELECT wide.*, o.value AS long_value
                FROM wide
                LEFT JOIN uhai.meteo_observation o
                  ON o.fk_meteo_station = wide.fk_meteo_station AND o.observed_at = wide.observed_at
                 AND o.fk_meteo_variable = (SELECT pkid FROM uhai.meteo_variable WHERE code = %s)
            ), missing AS (
                SELECT (SELECT string_agg(DISTINCT t.status, ',') FROM transition_status t
                        WHERE t.station_pkid = j.fk_meteo_station AND t.variable_code = %s
                          AND t.observed_at = j.observed_at) AS statuses
                FROM joined j WHERE j.long_value IS NULL
            )
            SELECT count(*) AS wide_values,
                   count(*) FILTER (WHERE long_value = value) AS identical,
                   count(*) FILTER (WHERE long_value IS NOT NULL AND long_value <> value) AS different,
                   (SELECT count(*) FROM missing WHERE statuses ~ '(conflict|invalid)') AS missing_explained,
                   (SELECT count(*) FROM missing WHERE statuses IS NULL OR statuses !~ '(conflict|invalid)')
                       AS missing_unexplained
            FROM joined''', (code, code))
        summary = dict(cur.fetchone())
        cur.execute(f'''
            SELECT s.code AS station, w.observed_at, w.{column} AS wide_value,
                   (SELECT string_agg(t.status || ':' || coalesce(t.value::text, 'NULL'), ', ' ORDER BY t.value)
                    FROM transition_status t WHERE t.station_pkid = w.fk_meteo_station
                      AND t.variable_code = %s AND t.observed_at = w.observed_at) AS source_outcomes
            FROM transition_wide w JOIN uhai.meteo_station s ON s.pkid = w.fk_meteo_station
            WHERE w.{column} IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM uhai.meteo_observation o JOIN uhai.meteo_variable v ON v.pkid = o.fk_meteo_variable
                WHERE o.fk_meteo_station = w.fk_meteo_station AND o.observed_at = w.observed_at AND v.code = %s)
            ORDER BY s.code, w.observed_at LIMIT 50''', (code, code))
        summary['missing_examples'] = cur.fetchall()
        # Long values absent from the wide table: rows the old row-level
        # policy rejected as a whole although this measurement is valid.
        cur.execute('''
            SELECT count(*) AS long_only FROM uhai.meteo_observation o
            WHERE o.fk_meteo_variable = (SELECT pkid FROM uhai.meteo_variable WHERE code = %s)
              AND NOT EXISTS (SELECT 1 FROM transition_wide w
                              WHERE w.fk_meteo_station = o.fk_meteo_station AND w.observed_at = o.observed_at
                                AND w.''' + column + ' IS NOT NULL)', (code,))
        summary['long_only'] = cur.fetchone()['long_only']
        cur.execute(f'''
            SELECT s.code AS station, w.observed_at, w.{column} AS wide_value, o.value AS long_value
            FROM transition_wide w
            JOIN uhai.meteo_station s ON s.pkid = w.fk_meteo_station
            JOIN uhai.meteo_observation o ON o.fk_meteo_station = w.fk_meteo_station AND o.observed_at = w.observed_at
            JOIN uhai.meteo_variable v ON v.pkid = o.fk_meteo_variable AND v.code = %s
            WHERE w.{column} IS NOT NULL
            ORDER BY md5(s.code || w.observed_at::text) LIMIT 12''', (code,))
        summary['samples'] = cur.fetchall()
        comparison[code] = summary
    return comparison


def long_summary(cur) -> list[dict]:
    cur.execute('''
        SELECT src.code AS source, n.code AS network, v.code AS variable, c.code AS context,
               count(*) AS observations, count(DISTINCT o.fk_meteo_station) AS stations,
               min(o.observed_at) AS first_observed_at, max(o.observed_at) AS last_observed_at,
               min(o.value) AS min_value, max(o.value) AS max_value
        FROM uhai.meteo_observation o
        JOIN uhai.meteo_variable v ON v.pkid = o.fk_meteo_variable
        JOIN uhai.meteo_context c ON c.pkid = o.fk_meteo_context
        JOIN uhai.meteo_station s ON s.pkid = o.fk_meteo_station
        JOIN uhai.meteo_network n ON n.pkid = s.fk_meteo_network
        JOIN uhai.meteo_source src ON src.pkid = n.fk_meteo_source
        GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, v.code''')
    return cur.fetchall()


def integrity(cur) -> dict:
    checks = {}
    cur.execute('''SELECT count(*) AS n FROM (SELECT 1 FROM uhai.meteo_observation
                   GROUP BY fk_meteo_station, fk_meteo_variable HAVING count(DISTINCT fk_meteo_context) > 1) x''')
    checks['series_with_several_contexts'] = cur.fetchone()['n']
    cur.execute('''SELECT count(*) AS n FROM uhai.meteo_observation o JOIN uhai.meteo_variable v ON v.pkid = o.fk_meteo_variable
                   WHERE o.value < v.valid_min OR o.value > v.valid_max OR o.value = 'NaN'::float8''')
    checks['values_outside_bounds'] = cur.fetchone()['n']
    cur.execute('''SELECT count(*) AS n FROM (SELECT 1 FROM uhai.meteo_observation
                   GROUP BY fk_meteo_station, fk_meteo_variable, observed_at HAVING count(*) > 1) x''')
    checks['duplicate_identities'] = cur.fetchone()['n']
    cur.execute('SELECT count(*) AS n FROM uhai.meteo_observation WHERE registered_at IS NOT NULL')
    checks['registered_at_not_null'] = cur.fetchone()['n']
    cur.execute('''SELECT count(*) AS n FROM uhai.meteo_station s
                   WHERE NOT EXISTS (SELECT 1 FROM uhai.meteo_observation o WHERE o.fk_meteo_station = s.pkid)''')
    checks['stations_without_observations'] = cur.fetchone()['n']
    return checks


def write_report(report_dir: Path, report: dict) -> Path:
    report_dir.mkdir(parents=True, exist_ok=True)
    stamp = report['started_at'].replace(':', '').replace('-', '')
    json_path = report_dir / f'transition-{stamp}.json'
    json_path.write_text(json.dumps(report, indent=2, default=str))
    lines = [f"# Meteo long-model transition ({report['started_at']})", '',
             f"- Database: `{report['database']}`", f"- Outcome: **{report['outcome']}**",
             f"- Backup file: `{report.get('backup_file')}`", '']
    if report.get('error'):
        lines += [f"Error: {report['error']}", '']
    if report.get('failed_checks'):
        lines += ['## Failed checks', ''] + [f'- {c}' for c in report['failed_checks']] + ['']
    lines += ['## Wide model before', '', '| Network | Rows | Temperature | Humidity | Stations | First | Last |',
              '|---|---:|---:|---:|---:|---|---|']
    for key, row in report.get('wide_before', {}).items():
        lines.append(f"| {key} | {row['rows']} | {row['temperature']} | {row['humidity']} | {row['stations']} | "
                     f"{row['first_observed_at']} | {row['last_observed_at']} |")
    lines += ['', '## Replayed imports', '', '```json', json.dumps(report.get('imports', {}), indent=2, default=str),
              '```', '', '## Wide values reproduced in the long table', '']
    for code, summary in report.get('comparison', {}).items():
        lines.append(f"- {code}: {summary['wide_values']} wide values, {summary['identical']} identical, "
                     f"{summary['different']} different, {summary['missing_explained']} absent with a classified "
                     f"conflict/invalid outcome, {summary['missing_unexplained']} absent unexplained; "
                     f"{summary['long_only']} long-only values.")
        for example in summary['missing_examples']:
            lines.append(f"  - absent: {example['station']} {example['observed_at']} wide={example['wide_value']} "
                         f"source={example['source_outcomes']}")
    lines += ['', '## Long model after', '',
              '| Source/network | Variable | Context | Observations | Stations | First | Last | Min | Max |',
              '|---|---|---|---:|---:|---|---|---:|---:|']
    for row in report.get('long_after', []):
        lines.append(f"| {row['source']}/{row['network']} | {row['variable']} | {row['context']} | "
                     f"{row['observations']} | {row['stations']} | {row['first_observed_at']} | "
                     f"{row['last_observed_at']} | {row['min_value']} | {row['max_value']} |")
    lines += ['', '## Integrity', '', '```json', json.dumps(report.get('integrity', {}), indent=2), '```', '',
              '## Unchanged data', '', '```json', json.dumps(report.get('unchanged', {}), indent=2), '```', '']
    (report_dir / f'transition-{stamp}.md').write_text('\n'.join(lines))
    return json_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--expect-database', default='uhai')
    parser.add_argument('--commit', action='store_true', help='commit when every check passes (default: roll back)')
    parser.add_argument('--backup-file', type=Path, help='existing backup of the database; required with --commit')
    parser.add_argument('--report-dir', type=Path, default=ROOT / 'data' / 'reports' / 'meteo-long-transition')
    args = parser.parse_args(argv)
    if args.commit and (args.backup_file is None or not args.backup_file.is_file()
                        or args.backup_file.stat().st_size == 0):
        parser.error('--commit requires --backup-file pointing to an existing, non-empty backup')

    report: dict = dict(started_at=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                        database=args.expect_database, commit_requested=args.commit,
                        backup_file=str(args.backup_file) if args.backup_file else None, outcome='failed')
    conninfo = psycopg.conninfo.make_conninfo(
        host=os.getenv('PGHOST', '127.0.0.1'), port=os.getenv('PGPORT', os.getenv('UHAI_DB_PORT', '5432')),
        dbname=os.getenv('PGDATABASE', args.expect_database), user=os.getenv('PGUSER', 'uhai'),
        password=os.getenv('PGPASSWORD', os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only')))
    block = model_block()
    try:
        with psycopg.connect(conninfo, row_factory=dict_row) as conn, conn.cursor() as cur:
            cur.execute("SET lock_timeout = '10s'")
            cur.execute("SET TIME ZONE 'UTC'")
            guard(cur, args.expect_database)
            cur.execute('LOCK TABLE ' + ', '.join(STAGING_TABLES) + ', uhai.meteo_source, uhai.meteo_network, '
                        'uhai.meteo_station, uhai.meteo_observation IN ACCESS EXCLUSIVE MODE')
            staging_before = {t: fingerprint(cur, t) for t in STAGING_TABLES}
            cur.execute('SELECT coalesce(max(pkid), 0) AS m FROM uhai.meteo_station')
            last_station = cur.fetchone()['m']
            catalogs_before = {
                'uhai.meteo_source': fingerprint(cur, 'uhai.meteo_source'),
                'uhai.meteo_network': fingerprint(cur, 'uhai.meteo_network'),
                'uhai.meteo_station (existing rows)': fingerprint(cur, 'uhai.meteo_station', f'pkid <= {last_station}'),
            }
            report['wide_before'] = snapshot_wide(cur)

            for function in OLD_FUNCTIONS:
                cur.execute(f'DROP FUNCTION IF EXISTS {function} RESTRICT')
            cur.execute('DROP TABLE uhai.meteo_observation RESTRICT')
            cur.execute(block)
            report['imports'] = run_imports(cur)
            report['comparison'] = compare_wide(cur)
            report['long_after'] = long_summary(cur)
            report['integrity'] = integrity(cur)

            staging_after = {t: fingerprint(cur, t) for t in STAGING_TABLES}
            catalogs_after = {
                'uhai.meteo_source': fingerprint(cur, 'uhai.meteo_source'),
                'uhai.meteo_network': fingerprint(cur, 'uhai.meteo_network'),
                'uhai.meteo_station (existing rows)': fingerprint(cur, 'uhai.meteo_station', f'pkid <= {last_station}'),
            }
            report['unchanged'] = {name: staging_before[name] == staging_after[name] for name in STAGING_TABLES}
            report['unchanged'].update({name: catalogs_before[name] == catalogs_after[name] for name in catalogs_before})

            failed = [f'changed: {name}' for name, same in report['unchanged'].items() if not same]
            for code, summary in report['comparison'].items():
                if summary['different'] or summary['missing_unexplained']:
                    failed.append(f'{code}: {summary["different"]} different, '
                                  f'{summary["missing_unexplained"]} unexplained absent values')
            for check in ('series_with_several_contexts', 'values_outside_bounds', 'duplicate_identities',
                          'registered_at_not_null', 'stations_without_observations'):
                if report['integrity'][check]:
                    failed.append(f'{check}: {report["integrity"][check]}')
            report['failed_checks'] = failed

            if failed:
                conn.rollback()
                report['outcome'] = 'rolled back: checks failed'
            elif args.commit:
                conn.commit()
                report['outcome'] = 'committed'
            else:
                conn.rollback()
                report['outcome'] = 'rolled back: rehearsal (no --commit)'
    except (psycopg.Error, TransitionError) as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
        report['outcome'] = 'rolled back: error'
    path = write_report(args.report_dir, report)
    print(f"{report['outcome']}; report: {path}")
    for problem in ([report['error']] if report.get('error') else []) + report.get('failed_checks', []):
        print(f'  {problem}', file=sys.stderr)
    return 0 if report['outcome'] in ('committed', 'rolled back: rehearsal (no --commit)') else 1


if __name__ == '__main__':
    sys.exit(main())
