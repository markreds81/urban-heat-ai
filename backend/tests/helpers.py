"""Disposable PostgreSQL database with synthetic meteo fixtures for API tests.

Mirrors the pattern in scripts/tests/test_meteo_units.py: a uniquely named
database, created and dropped by the test, applying the same init SQL files
retained as legacy test fixtures; these are not the current Compose schema. Requires CREATE DATABASE permission on the local
development role and is only used when UHAI_TEST_DB=1 (see tests using it).
"""
from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import uuid

import psycopg
from psycopg import sql

from app.config import Settings

REPO_ROOT = Path(__file__).resolve().parents[2]
LEGACY_SQL_DIR = Path(__file__).parent / 'fixtures' / 'legacy_sql'

ADMIN_OPTIONS = dict(
    host=os.getenv('PGHOST', '127.0.0.1'),
    port=os.getenv('PGPORT', os.getenv('UHAI_DB_PORT', '5432')),
    user=os.getenv('PGUSER', 'uhai'),
    password=os.getenv('PGPASSWORD', os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only')),
    autocommit=True,
)

# Both level pairs share one measurement height context (ctx1, 2 m) and a
# second, distinct height (ctx2, 10 m) to prove context separation.
CTX1 = dict(level_type=103, level_value=2000.0, level_type2=None, level_value2=None, timerange=[254, 0, 0])
CTX2 = dict(level_type=103, level_value=10000.0, level_type2=None, level_value2=None, timerange=[254, 0, 0])
# A third context whose timerange has a NULL middle element, distinct both
# from CTX1/CTX2 and from the whole `timerange` column being NULL.
CTX3 = dict(level_type=1, level_value=None, level_type2=None, level_value2=None, timerange=[254, None, 0])


def ts(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


class DisposableDatabase:
    """
    ``migrations``: which fixtures/legacy_sql/*.sql files to apply, in order, after
    ``CREATE EXTENSION postgis`` — pass a prefix (e.g. without
    ``40-meteo-units.sql``) to reproduce a database that predates a later
    migration (used by the /ready schema-compatibility regression test).

    ``seed``: whether to insert the synthetic fixture; the schema-compatibility
    test needs empty tables with a stripped-down schema, not fixture rows that
    assume columns the stripped-down schema doesn't have.

    ``role_timezone``: if set, forces the connecting role's default session
    time zone for *this* database only (``ALTER ROLE ... IN DATABASE ...``),
    to prove that the API's own UTC normalization does not depend on the
    server/role's default (used by the UTC-normalization regression test).
    """

    def __init__(self, *, migrations: tuple[str, ...] = ('20-meteo.sql', '30-meteo-context.sql', '40-meteo-units.sql'),
                 seed: bool = True, role_timezone: str | None = None) -> None:
        self.name = 'uhai_api_test_' + uuid.uuid4().hex
        self.ids: dict[str, int] = {}
        self._migrations = migrations
        self._seed_enabled = seed
        self._role_timezone = role_timezone

    def __enter__(self) -> 'DisposableDatabase':
        with psycopg.connect(dbname=os.getenv('PGDATABASE', 'uhai'), **ADMIN_OPTIONS) as admin:
            admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(self.name)))
        with psycopg.connect(dbname=self.name, **ADMIN_OPTIONS) as conn:
            conn.execute('CREATE EXTENSION postgis')
            for filename in self._migrations:
                conn.execute((LEGACY_SQL_DIR / filename).read_text())
            # Historical fixtures retain their original column spelling.
            conn.execute('ALTER TABLE uhai.meteo_station RENAME COLUMN external_id TO code')
            if self._role_timezone is not None:
                conn.execute(sql.SQL('ALTER ROLE {} IN DATABASE {} SET timezone = {}').format(
                    sql.Identifier(ADMIN_OPTIONS['user']), sql.Identifier(self.name),
                    sql.Literal(self._role_timezone)))
            if self._seed_enabled:
                self._seed(conn)
        return self

    def __exit__(self, *exc_info) -> None:
        with psycopg.connect(dbname=os.getenv('PGDATABASE', 'uhai'), **ADMIN_OPTIONS) as admin:
            admin.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(self.name)))

    def settings(self, **overrides) -> Settings:
        return Settings(
            pg_host=ADMIN_OPTIONS['host'], pg_port=str(ADMIN_OPTIONS['port']), pg_dbname=self.name,
            pg_user=ADMIN_OPTIONS['user'], pg_password=ADMIN_OPTIONS['password'], **overrides)

    def _seed(self, conn: psycopg.Connection) -> None:
        def station(source, network, code, name, lon, lat):
            return conn.execute('''
                INSERT INTO uhai.meteo_station (source, network, code, display_name, geom)
                VALUES (%s, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326)) RETURNING pkid
            ''', (source, network, code, name, lon, lat)).fetchone()[0]

        def unit(code, name):
            return conn.execute('INSERT INTO uhai.meteo_unit (code, name) VALUES (%s, %s) RETURNING pkid',
                                 (code, name)).fetchone()[0]

        def variable(code, name, unit_id):
            return conn.execute('''
                INSERT INTO uhai.meteo_variable (code, name, fk_meteo_unit) VALUES (%s, %s, %s) RETURNING pkid
            ''', (code, name, unit_id)).fetchone()[0]

        def observation(station_id, variable_id, observed_at, value, *, reliable=None, **context):
            return conn.execute('''
                INSERT INTO uhai.meteo_observation
                    (fk_meteo_station, fk_meteo_variable, observed_at, value,
                     level_type, level_value, level_type2, level_value2, timerange, reliable)
                VALUES (%(station_id)s, %(variable_id)s, %(observed_at)s, %(value)s,
                        %(level_type)s, %(level_value)s, %(level_type2)s, %(level_value2)s, %(timerange)s, %(reliable)s)
                RETURNING pkid
            ''', dict(station_id=station_id, variable_id=variable_id, observed_at=observed_at, value=value,
                      reliable=reliable, **context)).fetchone()[0]

        ids = self.ids
        ids['station_a'] = station('test', 'alpha', 'A', 'Station Alpha', 11.00, 43.00)
        ids['station_b'] = station('test', 'alpha', 'B', 'Station Beta', 11.20, 43.20)
        ids['station_c'] = station('test', 'beta', 'C', 'Station Gamma', 12.00, 44.00)

        unit_k = unit('K', 'kelvin')
        unit_pa = unit('Pa', 'pascal')
        ids['variable_temp'] = variable('B12101', 'Temperature/air temperature', unit_k)
        ids['variable_pres'] = variable('B10004', 'Pressure', unit_pa)

        # Station A, context 1 (2 m height): three timestamps 5 minutes apart,
        # one reliability value each, to test tri-state reliability and the
        # "no future values" rule (00:05 is after the 00:04 reference used by
        # some tests).
        ids['obs_a_0000'] = observation(ids['station_a'], ids['variable_temp'], ts('2026-08-01T00:00:00'), 300.00,
                                         reliable=None, **CTX1)
        ids['obs_a_0005'] = observation(ids['station_a'], ids['variable_temp'], ts('2026-08-01T00:05:00'), 300.50,
                                         reliable=True, **CTX1)
        ids['obs_a_0010'] = observation(ids['station_a'], ids['variable_temp'], ts('2026-08-01T00:10:00'), 301.00,
                                         reliable=False, **CTX1)
        # Station A, context 2 (10 m height): must never be selected by a
        # context-1 filter even though its timestamp alone would qualify.
        ids['obs_a_0009_ctx2'] = observation(ids['station_a'], ids['variable_temp'], ts('2026-08-01T00:09:00'),
                                              310.00, reliable=None, **CTX2)
        # Station B, context 1: single observation, used for the
        # per-station "latest within window" and max_age_seconds selection.
        ids['obs_b_0007'] = observation(ids['station_b'], ids['variable_temp'], ts('2026-08-01T00:07:00'), 295.15,
                                         reliable=None, **CTX1)
        # Station C has no temperature observations at all (network 'beta').

        # Station A, context 3: timerange has a NULL middle element
        # ([254, None, 0]). Placed at 00:11, after the [00:00, 00:10) window
        # most tests use, so it only appears in tests that ask for it.
        ids['obs_a_0011_ctx3'] = observation(ids['station_a'], ids['variable_temp'], ts('2026-08-01T00:11:00'),
                                              297.00, reliable=None, **CTX3)
