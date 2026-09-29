"""Application logic and SQL for the meteo read API.

Framework-agnostic: functions take a psycopg AsyncConnection and plain
values, and return plain dicts/pydantic models. No FastAPI import here, so a
future independent AI module can reuse this module and app.db directly
without depending on the web layer (see backend/README.md).
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math

from psycopg import AsyncConnection

from ..errors import NotFoundError, ValidationError
from ..filters import Filter, sql_predicate
from ..schemas.common import GeoJSONFeature, GeoJSONPoint, PaginationMeta
from ..schemas.meteo import (
    AvailabilityContextOut, AvailabilityFilters, AvailabilityOut, LayerFeatureCollection,
    LayerFeatureProperties, LayerQueryMeta, ObservationContext, ObservationOut, ObservationSeriesOut,
    StationFeatureCollection, StationProperties, StationRef, UnitOut, VariableOut, VariableRef, VariablesOut,
)

_CONTEXT_COLUMNS = ('level_type', 'level_value', 'level_type2', 'level_value2', 'timerange')

# make_interval(secs => x) and timestamp arithmetic overflow PostgreSQL's
# interval/timestamp range for very large (but finite) inputs ("interval out
# of range"), which would otherwise surface as an uncaught 500. 100 years is
# far beyond any plausible use of "how stale can a layer observation be" and
# comfortably inside PostgreSQL's interval range (microseconds fit in int64
# up to roughly 292,000 years).
MAX_AGE_SECONDS = 100 * 365 * 24 * 3600


def require_utc(value: datetime, label: str) -> datetime:
    """Reject a naive timestamp; return the same instant normalized to UTC."""
    if value.tzinfo is None:
        raise ValidationError(f'{label}: timestamp must include a UTC offset')
    return value.astimezone(timezone.utc)


def _row_context(row: dict) -> ObservationContext:
    timerange = row['timerange']
    return ObservationContext(
        level_type=row['level_type'], level_value=row['level_value'],
        level_type2=row['level_type2'], level_value2=row['level_value2'],
        timerange=tuple(timerange) if timerange is not None else None,
    )


def _station_point(geom_json: str) -> GeoJSONPoint:
    geometry = json.loads(geom_json)
    lon, lat = geometry['coordinates']
    return GeoJSONPoint(coordinates=(lon, lat))


async def list_variables(conn: AsyncConnection) -> VariablesOut:
    async with conn.cursor() as cur:
        await cur.execute('''
            SELECT v.pkid, v.code, v.wmo_fxy, v.name,
                   u.pkid AS unit_pkid, u.code AS unit_code, u.name AS unit_name, u.wmo_uri AS unit_wmo_uri
            FROM uhai.meteo_variable v
            LEFT JOIN uhai.meteo_unit u ON u.pkid = v.fk_meteo_unit
            ORDER BY v.code
        ''')
        rows = await cur.fetchall()
    variables = [
        VariableOut(
            pkid=row['pkid'], code=row['code'], wmo_fxy=row['wmo_fxy'], name=row['name'],
            unit=None if row['unit_pkid'] is None else UnitOut(
                pkid=row['unit_pkid'], code=row['unit_code'], name=row['unit_name'], wmo_uri=row['unit_wmo_uri']),
        )
        for row in rows
    ]
    return VariablesOut(variables=variables)


def _station_properties(row: dict) -> StationProperties:
    return StationProperties(
        pkid=row['pkid'], source=row['source'], network=row['network'],
        external_id=row['external_id'], name=row['name'], elevation_m=row['elevation_m'],
    )


async def list_stations(
    conn: AsyncConnection, *, network: str | None, source: str | None,
    bbox: tuple[float, float, float, float] | None, limit: int, offset: int,
) -> StationFeatureCollection:
    predicates = ['TRUE']
    params: list = []
    if network is not None:
        predicates.append('network = %s')
        params.append(network)
    if source is not None:
        predicates.append('source = %s')
        params.append(source)
    if bbox is not None:
        min_lon, min_lat, max_lon, max_lat = bbox
        predicates.append('geom && ST_MakeEnvelope(%s, %s, %s, %s, 4326)')
        params.extend([min_lon, min_lat, max_lon, max_lat])
    query = f'''
        SELECT pkid, source, network, external_id, name, elevation_m, ST_AsGeoJSON(geom) AS geom_json
        FROM uhai.meteo_station
        WHERE {' AND '.join(predicates)}
        ORDER BY pkid
        LIMIT %s OFFSET %s
    '''
    async with conn.cursor() as cur:
        await cur.execute(query, [*params, limit + 1, offset])
        rows = await cur.fetchall()
    has_more = len(rows) > limit
    rows = rows[:limit]
    features = [
        GeoJSONFeature(geometry=_station_point(row['geom_json']), properties=_station_properties(row))
        for row in rows
    ]
    return StationFeatureCollection(
        features=features,
        pagination=PaginationMeta(limit=limit, offset=offset, returned=len(features), has_more=has_more),
    )


async def get_station(conn: AsyncConnection, pkid: int) -> GeoJSONFeature:
    async with conn.cursor() as cur:
        await cur.execute('''
            SELECT pkid, source, network, external_id, name, elevation_m, ST_AsGeoJSON(geom) AS geom_json
            FROM uhai.meteo_station WHERE pkid = %s
        ''', (pkid,))
        row = await cur.fetchone()
    if row is None:
        raise NotFoundError(f'station {pkid} not found')
    return GeoJSONFeature(geometry=_station_point(row['geom_json']), properties=_station_properties(row))


async def _fetch_station_ref(conn: AsyncConnection, pkid: int) -> dict:
    async with conn.cursor() as cur:
        await cur.execute('SELECT pkid, name, source, network FROM uhai.meteo_station WHERE pkid = %s', (pkid,))
        row = await cur.fetchone()
    if row is None:
        raise NotFoundError(f'station {pkid} not found')
    return row


async def _fetch_variable_ref(conn: AsyncConnection, code: str) -> dict:
    async with conn.cursor() as cur:
        await cur.execute('''
            SELECT v.pkid, v.code, v.name, u.code AS unit_code, u.name AS unit_name
            FROM uhai.meteo_variable v LEFT JOIN uhai.meteo_unit u ON u.pkid = v.fk_meteo_unit
            WHERE v.code = %s
        ''', (code,))
        row = await cur.fetchone()
    if row is None:
        raise ValidationError(f'unknown variable code {code!r}')
    return row


def _variable_ref(row: dict) -> VariableRef:
    return VariableRef(pkid=row['pkid'], code=row['code'], name=row['name'],
                        unit_code=row['unit_code'], unit_name=row['unit_name'])


async def get_station_observations(
    conn: AsyncConnection, *, station_pkid: int, variable_code: str, start: datetime, end: datetime,
    level_type: Filter, level_value: Filter, level_type2: Filter, level_value2: Filter,
    timerange: Filter, reliable: Filter, limit: int, offset: int,
) -> ObservationSeriesOut:
    start = require_utc(start, 'start')
    end = require_utc(end, 'end')
    if not start < end:
        raise ValidationError('start must be before end (interval is [start, end))')

    station_row = await _fetch_station_ref(conn, station_pkid)
    variable_row = await _fetch_variable_ref(conn, variable_code)

    params: list = [station_pkid, variable_row['pkid'], start, end]
    predicates = ['fk_meteo_station = %s', 'fk_meteo_variable = %s', 'observed_at >= %s', 'observed_at < %s']
    for column, filt in zip(_CONTEXT_COLUMNS, (level_type, level_value, level_type2, level_value2, timerange)):
        predicates.append(sql_predicate(column, filt, params))
    predicates.append(sql_predicate('reliable', reliable, params))

    query = f'''
        SELECT pkid, observed_at, value, reliable, level_type, level_value, level_type2, level_value2, timerange
        FROM uhai.meteo_observation
        WHERE {' AND '.join(predicates)}
        ORDER BY observed_at ASC, pkid ASC
        LIMIT %s OFFSET %s
    '''
    async with conn.cursor() as cur:
        await cur.execute(query, [*params, limit + 1, offset])
        rows = await cur.fetchall()
    has_more = len(rows) > limit
    rows = rows[:limit]

    observations = [
        ObservationOut(pkid=row['pkid'], observed_at=row['observed_at'], value=row['value'],
                        reliable=row['reliable'], context=_row_context(row))
        for row in rows
    ]
    return ObservationSeriesOut(
        station=StationRef(pkid=station_row['pkid'], name=station_row['name'],
                            source=station_row['source'], network=station_row['network']),
        variable=_variable_ref(variable_row), start=start, end=end,
        pagination=PaginationMeta(limit=limit, offset=offset, returned=len(observations), has_more=has_more),
        observations=observations,
    )


async def get_availability(
    conn: AsyncConnection, *, variable_code: str, station_pkid: int | None, network: str | None,
) -> AvailabilityOut:
    variable_row = await _fetch_variable_ref(conn, variable_code)
    params: list = [variable_row['pkid']]
    predicates = ['o.fk_meteo_variable = %s']
    joins = ''
    if network is not None:
        joins = 'JOIN uhai.meteo_station s ON s.pkid = o.fk_meteo_station'
        predicates.append('s.network = %s')
        params.append(network)
    if station_pkid is not None:
        predicates.append('o.fk_meteo_station = %s')
        params.append(station_pkid)

    query = f'''
        SELECT o.level_type, o.level_value, o.level_type2, o.level_value2, o.timerange,
               count(*) AS count, min(o.observed_at) AS first_observed_at, max(o.observed_at) AS last_observed_at
        FROM uhai.meteo_observation o
        {joins}
        WHERE {' AND '.join(predicates)}
        GROUP BY o.level_type, o.level_value, o.level_type2, o.level_value2, o.timerange
        ORDER BY o.level_type NULLS FIRST, o.level_value NULLS FIRST,
                 o.level_type2 NULLS FIRST, o.level_value2 NULLS FIRST, o.timerange NULLS FIRST
    '''
    async with conn.cursor() as cur:
        await cur.execute(query, params)
        rows = await cur.fetchall()
    contexts = [
        AvailabilityContextOut(context=_row_context(row), count=row['count'],
                                first_observed_at=row['first_observed_at'], last_observed_at=row['last_observed_at'])
        for row in rows
    ]
    return AvailabilityOut(
        variable=_variable_ref(variable_row),
        filters=AvailabilityFilters(station=station_pkid, network=network),
        contexts=contexts,
    )


async def get_layer_observations(
    conn: AsyncConnection, *, variable_code: str, at: datetime, max_age_seconds: float,
    level_type: Filter, level_value: Filter, level_type2: Filter, level_value2: Filter, timerange: Filter,
    reliable: Filter, network: str | None, source: str | None,
    bbox: tuple[float, float, float, float] | None, max_features: int,
):
    at = require_utc(at, 'at')
    if not math.isfinite(max_age_seconds):
        raise ValidationError('max_age_seconds must be a finite number (NaN/Infinity are not supported)')
    if not 0 <= max_age_seconds <= MAX_AGE_SECONDS:
        raise ValidationError(f'max_age_seconds must be between 0 and {MAX_AGE_SECONDS}')
    context_filters = dict(level_type=level_type, level_value=level_value,
                            level_type2=level_type2, level_value2=level_value2, timerange=timerange)
    missing = [name for name, filt in context_filters.items() if filt.omitted]
    if missing:
        raise ValidationError(
            "layer requires an explicit context: pass a value or 'null' for "
            f"{', '.join(missing)} to avoid mixing incompatible measurements")

    variable_row = await _fetch_variable_ref(conn, variable_code)

    params: list = [variable_row['pkid'], at, max_age_seconds, at]
    predicates = [
        'o.fk_meteo_variable = %s',
        'o.observed_at >= %s - make_interval(secs => %s)',
        'o.observed_at <= %s',
    ]
    for column, filt in zip(_CONTEXT_COLUMNS, (level_type, level_value, level_type2, level_value2, timerange)):
        predicates.append(sql_predicate(f'o.{column}', filt, params))
    predicates.append(sql_predicate('o.reliable', reliable, params))
    if network is not None:
        predicates.append('s.network = %s')
        params.append(network)
    if source is not None:
        predicates.append('s.source = %s')
        params.append(source)
    if bbox is not None:
        min_lon, min_lat, max_lon, max_lat = bbox
        predicates.append('s.geom && ST_MakeEnvelope(%s, %s, %s, %s, 4326)')
        params.extend([min_lon, min_lat, max_lon, max_lat])

    query = f'''
        SELECT DISTINCT ON (o.fk_meteo_station)
            o.pkid AS observation_pkid, o.observed_at, o.value, o.reliable,
            o.level_type, o.level_value, o.level_type2, o.level_value2, o.timerange,
            s.pkid AS station_pkid, s.name AS station_name, s.source, s.network,
            ST_AsGeoJSON(s.geom) AS geom_json
        FROM uhai.meteo_observation o
        JOIN uhai.meteo_station s ON s.pkid = o.fk_meteo_station
        WHERE {' AND '.join(predicates)}
        ORDER BY o.fk_meteo_station, o.observed_at DESC, o.pkid DESC
        LIMIT %s
    '''
    async with conn.cursor() as cur:
        await cur.execute(query, [*params, max_features + 1])
        rows = await cur.fetchall()
    if len(rows) > max_features:
        raise ValidationError(
            f'layer would return more than {max_features} features; '
            'narrow the request with network/source/bbox filters')

    features = []
    for row in rows:
        age_seconds = (at - row['observed_at']).total_seconds()
        properties = LayerFeatureProperties(
            station_pkid=row['station_pkid'], station_name=row['station_name'],
            source=row['source'], network=row['network'], observation_pkid=row['observation_pkid'],
            variable_code=variable_row['code'], variable_name=variable_row['name'], value=row['value'],
            unit_code=variable_row['unit_code'], unit_name=variable_row['unit_name'],
            observed_at=row['observed_at'], age_seconds=age_seconds, reliable=row['reliable'],
            context=_row_context(row),
        )
        features.append(GeoJSONFeature(geometry=_station_point(row['geom_json']), properties=properties))

    resolved_context = ObservationContext(
        level_type=level_type.value, level_value=level_value.value,
        level_type2=level_type2.value, level_value2=level_value2.value,
        timerange=tuple(timerange.value) if timerange.value is not None else None,
    )
    return LayerFeatureCollection(
        features=features,
        meta=LayerQueryMeta(variable=_variable_ref(variable_row), at=at,
                             max_age_seconds=max_age_seconds, context=resolved_context),
    )
