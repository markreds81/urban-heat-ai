"""Connection pool lifecycle. No FastAPI imports: reusable by non-web code."""
from __future__ import annotations

import logging

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from .config import Settings

logger = logging.getLogger('uhai.db')

_REQUIRED_TABLES = (
    'uhai.meteo_source',
    'uhai.meteo_network',
    'uhai.meteo_station',
    'uhai.meteo_variable',
    'uhai.meteo_context',
    'uhai.meteo_observation',
)

# Columns the backend's queries actually select or filter on. This is
# deliberately a metadata-only check (information_schema.columns), never a
# data read, and it is not exhaustive of every column in the schema - only
# the ones this API depends on, so a database still on an older model (e.g.
# station `source`/`network` text columns instead of the network foreign
# key, or the former wide observations with `temperature`/`humidity`
# columns instead of `fk_meteo_variable`/`value`) is caught here as "not
# ready" instead of every query against it failing with a 500. An empty
# catalog or observation table is ready: no data is ever required.
_REQUIRED_COLUMNS: dict[str, tuple[str, ...]] = {
    'meteo_source': ('pkid', 'code', 'display_name'),
    'meteo_network': ('pkid', 'fk_meteo_source', 'code', 'display_name'),
    'meteo_station': ('pkid', 'fk_meteo_network', 'code', 'display_name', 'elevation', 'geom'),
    'meteo_variable': ('pkid', 'code', 'display_name', 'unit', 'description', 'is_circular'),
    'meteo_context': ('pkid', 'code', 'processing', 'period_seconds', 'level_type', 'level_height', 'description'),
    'meteo_observation': ('pkid', 'fk_meteo_station', 'fk_meteo_variable', 'fk_meteo_context', 'observed_at',
                          'value', 'registered_at'),
}


async def _configure_session(conn: AsyncConnection) -> None:
    # Never rely on the connecting role's or database's default session time
    # zone: every timestamptz value this API reads or writes must round-trip
    # as UTC regardless of how the server/role is configured elsewhere.
    await conn.execute("SET TIME ZONE 'UTC'")


def create_pool(settings: Settings) -> AsyncConnectionPool:
    """Build the pool without opening it; callers open/close it in a lifespan."""
    return AsyncConnectionPool(
        conninfo=settings.conninfo,
        min_size=settings.pool_min_size,
        max_size=settings.pool_max_size,
        kwargs={'row_factory': dict_row, 'autocommit': True},
        configure=_configure_session,
        open=False,
    )


async def is_ready(pool: AsyncConnectionPool) -> bool:
    """True when the database answers, the expected uhai tables exist, and
    each carries every column this API's queries depend on."""
    try:
        async with pool.connection(timeout=2) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    'SELECT to_regclass(t) FROM unnest(%s::text[]) AS t', (list(_REQUIRED_TABLES),))
                rows = await cur.fetchall()
                if any(row['to_regclass'] is None for row in rows):
                    return False

                table_names: list[str] = []
                column_names: list[str] = []
                for table, columns in _REQUIRED_COLUMNS.items():
                    for column in columns:
                        table_names.append(table)
                        column_names.append(column)
                await cur.execute('''
                    SELECT count(*) AS present
                    FROM unnest(%s::text[], %s::text[]) AS expected(table_name, column_name)
                    JOIN information_schema.columns c
                      ON c.table_schema = 'uhai'
                     AND c.table_name = expected.table_name
                     AND c.column_name = expected.column_name
                ''', (table_names, column_names))
                row = await cur.fetchone()
                return row['present'] == len(table_names)
    except Exception:
        logger.exception('readiness check failed')
        return False
