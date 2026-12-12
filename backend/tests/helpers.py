"""Disposable PostgreSQL database with synthetic meteo fixtures for API tests.

A uniquely named database is created and dropped by each test class, and
initialized with the canonical ``database/init/*.sql`` files in name order (the
same files Compose mounts), applied through ``psql`` because they contain psql
meta-commands. Requires CREATE DATABASE permission on the local development
role and is only used when UHAI_TEST_DB=1 (see tests using it). Never touches
the real ``uhai`` data: only synthetic rows are inserted.
"""
from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
import subprocess
import uuid

import psycopg
from psycopg import sql

from app.config import Settings

REPO_ROOT = Path(__file__).resolve().parents[2]
INIT_SQL_FILES = sorted((REPO_ROOT / 'database' / 'init').glob('*.sql'))
LEGACY_SQL_DIR = Path(__file__).parent / 'fixtures' / 'legacy_sql'

ADMIN_OPTIONS = dict(
    host=os.getenv('PGHOST', '127.0.0.1'),
    port=os.getenv('PGPORT', os.getenv('UHAI_DB_PORT', '5432')),
    user=os.getenv('PGUSER', 'uhai'),
    password=os.getenv('PGPASSWORD', os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only')),
    autocommit=True,
)


def ts(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def apply_schema(dbname: str) -> None:
    """Run the database/init files with psql: a local client if available,
    otherwise the one inside the Compose `db` container (same as importers/tests)."""
    script = '\n'.join(path.read_text() for path in INIT_SQL_FILES)
    if shutil.which('psql'):
        command = ['psql', '-X', '-q', '-v', 'ON_ERROR_STOP=1', '-h', ADMIN_OPTIONS['host'],
                   '-p', str(ADMIN_OPTIONS['port']), '-U', ADMIN_OPTIONS['user'], '-d', dbname]
        env = {**os.environ, 'PGPASSWORD': ADMIN_OPTIONS['password']}
    else:
        command = ['docker', 'compose', 'exec', '-T', 'db', 'psql', '-X', '-q', '-v', 'ON_ERROR_STOP=1',
                   '-U', ADMIN_OPTIONS['user'], '-d', dbname]
        env = None
    subprocess.run(command, input=script, text=True, capture_output=True, check=True, cwd=REPO_ROOT, env=env)


class DisposableDatabase:
    """
    ``schema``: whether to apply the current database/init files (``False`` gives
    an empty database, e.g. for applying legacy fixtures by hand).

    ``seed``: whether to insert the synthetic fixture below.

    ``role_timezone``: if set, forces the connecting role's default session
    time zone for *this* database only (``ALTER ROLE ... IN DATABASE ...``),
    to prove that the API's own UTC normalization does not depend on the
    server/role's default (used by the UTC-normalization regression test).
    """

    def __init__(self, *, schema: bool = True, seed: bool = True, role_timezone: str | None = None) -> None:
        self.name = 'uhai_api_test_' + uuid.uuid4().hex
        self.ids: dict[str, int] = {}
        self._schema = schema
        self._seed_enabled = seed and schema
        self._role_timezone = role_timezone

    def __enter__(self) -> 'DisposableDatabase':
        with psycopg.connect(dbname=os.getenv('PGDATABASE', 'uhai'), **ADMIN_OPTIONS) as admin:
            admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(self.name)))
        try:
            if self._schema:
                apply_schema(self.name)
            with psycopg.connect(dbname=self.name, **ADMIN_OPTIONS) as conn:
                if self._role_timezone is not None:
                    conn.execute(sql.SQL('ALTER ROLE {} IN DATABASE {} SET timezone = {}').format(
                        sql.Identifier(ADMIN_OPTIONS['user']), sql.Identifier(self.name),
                        sql.Literal(self._role_timezone)))
                if self._seed_enabled:
                    self._seed(conn)
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *exc_info) -> None:
        with psycopg.connect(dbname=os.getenv('PGDATABASE', 'uhai'), **ADMIN_OPTIONS) as admin:
            admin.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(self.name)))

    def connect(self) -> psycopg.Connection:
        return psycopg.connect(dbname=self.name, **ADMIN_OPTIONS)

    def settings(self, **overrides) -> Settings:
        return Settings(
            pg_host=ADMIN_OPTIONS['host'], pg_port=str(ADMIN_OPTIONS['port']), pg_dbname=self.name,
            pg_user=ADMIN_OPTIONS['user'], pg_password=ADMIN_OPTIONS['password'], **overrides)

    def _seed(self, conn: psycopg.Connection) -> None:
        def one(query: str, params: tuple) -> int:
            return conn.execute(query, params).fetchone()[0]

        def source(code, name):
            return one('INSERT INTO uhai.meteo_source (code, display_name) VALUES (%s, %s) RETURNING pkid',
                       (code, name))

        def network(source_id, code, name):
            return one('''INSERT INTO uhai.meteo_network (fk_meteo_source, code, display_name)
                          VALUES (%s, %s, %s) RETURNING pkid''', (source_id, code, name))

        def station(network_id, code, name, elevation, lon, lat):
            return one('''
                INSERT INTO uhai.meteo_station (fk_meteo_network, code, display_name, elevation, geom)
                VALUES (%s, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326)) RETURNING pkid
            ''', (network_id, code, name, elevation, lon, lat))

        def measurement(station_id, variable_code, context_code, observed_at, value, registered_at=None):
            # Catalog rows are resolved by code, never by a hardcoded pkid.
            return one('''
                INSERT INTO uhai.meteo_observation
                    (fk_meteo_station, fk_meteo_variable, fk_meteo_context, observed_at, value, registered_at)
                SELECT %s, v.pkid, c.pkid, %s, %s, %s
                FROM uhai.meteo_variable v, uhai.meteo_context c WHERE v.code = %s AND c.code = %s
                RETURNING pkid
            ''', (station_id, ts(observed_at), value, None if registered_at is None else ts(registered_at),
                  variable_code, context_code))

        def observation(station_id, observed_at, temperature, humidity, registered_at=None):
            """Long rows for one instant: a missing value produces no row."""
            for code, value in (('AIR_TEMP', temperature), ('REL_HUMIDITY', humidity)):
                if value is not None:
                    measurement(station_id, code, 'INSTANT_2M', observed_at, value, registered_at)

        # Variables and contexts come from database/init/03-data.sql (no hardcoded pkids).

        ids = self.ids
        ids['source_a'] = source('SRCA', 'Source A')
        ids['source_b'] = source('SRCB', 'Source B')
        ids['network_alpha'] = network(ids['source_a'], 'ALPHA', 'Network Alpha')
        ids['network_beta'] = network(ids['source_b'], 'BETA', 'Network Beta')

        # Stations A and C share the code 'S1' in different networks: codes
        # are unique within a network, not globally. B has no elevation.
        ids['station_a'] = station(ids['network_alpha'], 'S1', 'Station Alpha', 120.5, 11.00, 43.00)
        ids['station_b'] = station(ids['network_alpha'], 'S2', 'Station Beta', None, 11.20, 43.20)
        ids['station_c'] = station(ids['network_beta'], 'S1', 'Station Gamma', 300.0, 12.00, 44.00)

        # All on 2026-08-01 (UTC). Temperature and humidity are separate
        # rows; an instant may have either one alone.
        observation(ids['station_a'], '2026-08-01T00:00:00', 30.0, 40.0, registered_at='2026-08-01T00:01:30')
        observation(ids['station_a'], '2026-08-01T00:05:00', 31.5, None)  # temperature only
        observation(ids['station_a'], '2026-08-01T00:10:00', 32.2, 45.0)
        observation(ids['station_a'], '2026-08-01T00:11:00', None, 50.0)  # humidity only
        observation(ids['station_b'], '2026-08-01T00:03:00', 28.0, 55.0)
        observation(ids['station_b'], '2026-08-01T00:07:00', None, 60.0)  # humidity only
        observation(ids['station_c'], '2026-08-01T00:09:00', 20.0, 70.0)
        # 15-minute accumulations (a valid zero included) and a circular
        # quantity, to check context and catalog metadata in the responses.
        measurement(ids['station_c'], 'PRECIPITATION', 'SUM_900S_SURFACE', '2026-08-01T00:00:00', 0.0)
        measurement(ids['station_c'], 'PRECIPITATION', 'SUM_900S_SURFACE', '2026-08-01T00:15:00', 1.2)
        measurement(ids['station_b'], 'WIND_DIRECTION', 'INSTANT_10M', '2026-08-01T00:05:00', 350.0)
