"""Disposable PostgreSQL database initialized with the database/init/*.sql files,
for the SQL import tests. Run from the repository root with the development
Docker database available; never touches the real ``uhai`` data.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import uuid

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[2]
INIT_SQL_FILES = sorted((ROOT / 'database' / 'init').glob('*.sql'))
CONFIG = dict(
    host=os.getenv('PGHOST', '127.0.0.1'),
    port=os.getenv('PGPORT', os.getenv('UHAI_DB_PORT', '5432')),
    user=os.getenv('PGUSER', 'uhai'),
    password=os.getenv('PGPASSWORD', os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only')),
)


class DisposableDatabase:
    def __init__(self, prefix: str) -> None:
        self.name = f'{prefix}_{uuid.uuid4().hex[:10]}'

    def __enter__(self) -> 'DisposableDatabase':
        with psycopg.connect(dbname='uhai', autocommit=True, **CONFIG) as admin:
            admin.execute(
                sql.SQL('CREATE DATABASE {}').format(sql.Identifier(self.name))
            )
        try:
            subprocess.run(
                [
                    'docker',
                    'compose',
                    'exec',
                    '-T',
                    'db',
                    'psql',
                    '-X',
                    '-q',
                    '-v',
                    'ON_ERROR_STOP=1',
                    '-U',
                    CONFIG['user'],
                    '-d',
                    self.name,
                ],
                input='\n'.join(path.read_text() for path in INIT_SQL_FILES),
                text=True,
                capture_output=True,
                check=True,
                cwd=ROOT,
            )
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *exc_info) -> None:
        with psycopg.connect(dbname='uhai', autocommit=True, **CONFIG) as admin:
            admin.execute(
                sql.SQL('DROP DATABASE {} WITH (FORCE)').format(
                    sql.Identifier(self.name)
                )
            )

    def connect(self) -> psycopg.Connection:
        return psycopg.connect(dbname=self.name, autocommit=True, **CONFIG)


IMPORT_COLUMNS = (
    'rows_read',
    'rows_loaded',
    'rows_rejected',
    'measurements_inserted',
    'measurements_duplicate',
    'measurements_invalid',
    'measurements_conflict',
    'measurements_unsupported',
    'stations_inserted',
    'coordinates_updated',
    'coordinate_conflicts',
)


def run_import(conn: psycopg.Connection, call: str) -> dict:
    """An import call's single result row as a dict (see IMPORT_COLUMNS)."""
    return dict(zip(IMPORT_COLUMNS, conn.execute(call).fetchone()))


def long_rows(conn: psycopg.Connection) -> list[tuple]:
    """(station code, variable, context, UTC observed_at text, value) of every observation."""
    return conn.execute(
        '''
        SELECT s.code, v.code, c.code, to_char(o.observed_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI'), o.value
        FROM uhai.meteo_observation o
        JOIN uhai.meteo_station s ON s.pkid = o.fk_meteo_station
        JOIN uhai.meteo_variable v ON v.pkid = o.fk_meteo_variable
        JOIN uhai.meteo_context c ON c.pkid = o.fk_meteo_context
        ORDER BY 1, 2, 4'''
    ).fetchall()


def table_rows(conn: psycopg.Connection, table: str) -> list[tuple]:
    """Every row of a staging table as text, for before/after comparisons."""
    return conn.execute(f'SELECT t::text FROM {table} t ORDER BY 1').fetchall()
