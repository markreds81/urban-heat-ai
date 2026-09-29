"""Application logic and SQL for the meteo read API.

Framework-agnostic: functions take a psycopg AsyncConnection and plain
values, and return plain dicts/pydantic models. No FastAPI import here, so a
future independent AI module can reuse this module and app.db directly
without depending on the web layer (see backend/README.md).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import math

from psycopg import AsyncConnection

from ..errors import NotFoundError, ValidationError
from ..filters import Filter, sql_predicate
from ..schemas.common import GeoJSONFeature, GeoJSONPoint, PaginationMeta
from ..schemas.meteo import (
    AvailabilityBucketsOut, AvailabilityContextOut, AvailabilityFilters, AvailabilityOut, AvailabilityScope,
    InstantAvailabilityOut, LayerFeatureCollection, LayerFeatureProperties, LayerQueryMeta, ObservationContext,
    ObservationOut, ObservationSeriesOut, StationFeatureCollection, StationProperties, StationRef, TimeBucketOut,
    UnitOut, VariableOut, VariableRef, VariablesOut,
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


def _validate_max_age_seconds(max_age_seconds: float) -> None:
    if not math.isfinite(max_age_seconds):
        raise ValidationError('max_age_seconds must be a finite number (NaN/Infinity are not supported)')
    if not 0 <= max_age_seconds <= MAX_AGE_SECONDS:
        raise ValidationError(f'max_age_seconds must be between 0 and {MAX_AGE_SECONDS}')


def _require_full_context(level_type: Filter, level_value: Filter, level_type2: Filter,
                           level_value2: Filter, timerange: Filter) -> None:
    """Shared by every endpoint that, like the layer, must never average or
    pick "latest"/"count" across two different heights, accumulation
    periods or instant/sum measurements - every context field must be given
    explicitly (a value or 'null'), never left to match anything."""
    context_filters = dict(level_type=level_type, level_value=level_value,
                            level_type2=level_type2, level_value2=level_value2, timerange=timerange)
    missing = [name for name, filt in context_filters.items() if filt.omitted]
    if missing:
        raise ValidationError(
            "an explicit context is required: pass a value or 'null' for "
            f"{', '.join(missing)} to avoid mixing incompatible measurements")


def _scope_predicates(params: list, *, network: str | None, source: str | None,
                       bbox: tuple[float, float, float, float] | None) -> list[str]:
    """Station-scope predicates shared by the layer and the two new
    availability endpoints - appends to `params` in the same order as the
    returned predicates, same convention as `sql_predicate`."""
    predicates = []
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
    return predicates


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
        external_id=row['external_id'], display_name=row['display_name'], elevation_m=row['elevation_m'],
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
        SELECT pkid, source, network, external_id, display_name, elevation_m, ST_AsGeoJSON(geom) AS geom_json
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
            SELECT pkid, source, network, external_id, display_name, elevation_m, ST_AsGeoJSON(geom) AS geom_json
            FROM uhai.meteo_station WHERE pkid = %s
        ''', (pkid,))
        row = await cur.fetchone()
    if row is None:
        raise NotFoundError(f'station {pkid} not found')
    return GeoJSONFeature(geometry=_station_point(row['geom_json']), properties=_station_properties(row))


async def _fetch_station_ref(conn: AsyncConnection, pkid: int) -> dict:
    async with conn.cursor() as cur:
        await cur.execute('SELECT pkid, display_name, source, network FROM uhai.meteo_station WHERE pkid = %s', (pkid,))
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
        station=StationRef(pkid=station_row['pkid'], display_name=station_row['display_name'],
                            source=station_row['source'], network=station_row['network']),
        variable=_variable_ref(variable_row), start=start, end=end,
        pagination=PaginationMeta(limit=limit, offset=offset, returned=len(observations), has_more=has_more),
        observations=observations,
    )


async def get_availability(
    conn: AsyncConnection, *, variable_code: str, station_pkid: int | None, network: str | None,
    bbox: tuple[float, float, float, float] | None = None,
) -> AvailabilityOut:
    variable_row = await _fetch_variable_ref(conn, variable_code)
    params: list = [variable_row['pkid']]
    predicates = ['o.fk_meteo_variable = %s']
    joins = 'JOIN uhai.meteo_station s ON s.pkid = o.fk_meteo_station' if network is not None or bbox is not None else ''
    predicates.extend(_scope_predicates(params, network=network, source=None, bbox=bbox))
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
        filters=AvailabilityFilters(station=station_pkid, network=network, bbox=bbox),
        contexts=contexts,
    )


async def get_layer_observations(
    conn: AsyncConnection, *, variable_code: str, at: datetime, max_age_seconds: float,
    level_type: Filter, level_value: Filter, level_type2: Filter, level_value2: Filter, timerange: Filter,
    reliable: Filter, network: str | None, source: str | None,
    bbox: tuple[float, float, float, float] | None, max_features: int,
):
    at = require_utc(at, 'at')
    _validate_max_age_seconds(max_age_seconds)
    _require_full_context(level_type, level_value, level_type2, level_value2, timerange)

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
    predicates.extend(_scope_predicates(params, network=network, source=source, bbox=bbox))

    query = f'''
        SELECT DISTINCT ON (o.fk_meteo_station)
            o.pkid AS observation_pkid, o.observed_at, o.value, o.reliable,
            o.level_type, o.level_value, o.level_type2, o.level_value2, o.timerange,
            s.pkid AS station_pkid, s.display_name AS station_display_name, s.source, s.network,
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
            station_pkid=row['station_pkid'], station_display_name=row['station_display_name'],
            source=row['source'], network=row['network'], observation_pkid=row['observation_pkid'],
            variable_code=variable_row['code'], variable_name=variable_row['name'], value=row['value'],
            unit_code=variable_row['unit_code'], unit_name=variable_row['unit_name'],
            observed_at=row['observed_at'], age_seconds=age_seconds, reliable=row['reliable'],
            context=_row_context(row),
        )
        features.append(GeoJSONFeature(geometry=_station_point(row['geom_json']), properties=properties))

    return LayerFeatureCollection(
        features=features,
        meta=LayerQueryMeta(variable=_variable_ref(variable_row), at=at,
                             max_age_seconds=max_age_seconds,
                             context=_resolved_context(level_type, level_value, level_type2, level_value2, timerange)),
    )


def _resolved_context(level_type: Filter, level_value: Filter, level_type2: Filter,
                       level_value2: Filter, timerange: Filter) -> ObservationContext:
    """The exact context actually applied, from filters already checked by
    `_require_full_context` (so every `.value` here is meaningful, never
    "omitted"). Echoed back in every full-context response's meta, next to
    `_resolved_scope` below."""
    return ObservationContext(
        level_type=level_type.value, level_value=level_value.value,
        level_type2=level_type2.value, level_value2=level_value2.value,
        timerange=tuple(timerange.value) if timerange.value is not None else None,
    )


def _resolved_scope(*, network: str | None, source: str | None,
                     bbox: tuple[float, float, float, float] | None) -> AvailabilityScope:
    return AvailabilityScope(network=network, source=source, bbox=bbox)


_GRANULARITY_INTERVALS: dict[str, timedelta] = {'day': timedelta(days=1), 'hour': timedelta(hours=1)}


async def get_availability_buckets(
    conn: AsyncConnection, *, variable_code: str, granularity: str, start: datetime, end: datetime,
    level_type: Filter, level_value: Filter, level_type2: Filter, level_value2: Filter, timerange: Filter,
    network: str | None, source: str | None, bbox: tuple[float, float, float, float] | None, max_buckets: int,
) -> AvailabilityBucketsOut:
    """Daily/hourly `[start, end)` distribution for the calendar and hour
    grid (see backend/README.md): one query, aggregated in the database -
    the caller asks once per displayed month or day, never once per cell.
    Empty buckets are included explicitly (`LEFT JOIN` below), not omitted.
    """
    bucket_interval = _GRANULARITY_INTERVALS.get(granularity)
    if bucket_interval is None:
        raise ValidationError(f"granularity must be one of {sorted(_GRANULARITY_INTERVALS)}")
    start = require_utc(start, 'start')
    end = require_utc(end, 'end')
    if not start < end:
        raise ValidationError('start must be before end (interval is [start, end))')
    span = end - start
    if span % bucket_interval != timedelta(0):
        raise ValidationError(f'end - start must be an exact multiple of one {granularity}')
    bucket_count = span // bucket_interval
    if bucket_count > max_buckets:
        raise ValidationError(
            f'the requested range would produce {bucket_count} buckets; the limit is {max_buckets} - narrow start/end')
    _require_full_context(level_type, level_value, level_type2, level_value2, timerange)

    variable_row = await _fetch_variable_ref(conn, variable_code)

    # Positional params, in the exact order their `%s` appear in `query`
    # below: the `bucket_series`/`date_bin` arguments first, then `matched`'s
    # own WHERE clause (variable, range, then every predicate appended after).
    params: list = [start, end, bucket_interval, bucket_interval, bucket_interval, start, variable_row['pkid'], start, end]
    predicates = ['o.fk_meteo_variable = %s', 'o.observed_at >= %s', 'o.observed_at < %s']
    for column, filt in zip(_CONTEXT_COLUMNS, (level_type, level_value, level_type2, level_value2, timerange)):
        predicates.append(sql_predicate(f'o.{column}', filt, params))
    predicates.extend(_scope_predicates(params, network=network, source=source, bbox=bbox))

    query = f'''
        WITH bucket_series AS (
            SELECT generate_series(%s::timestamptz, %s::timestamptz - %s::interval, %s::interval) AS bucket_start
        ),
        matched AS (
            SELECT date_bin(%s::interval, o.observed_at, %s::timestamptz) AS bucket_start,
                   o.fk_meteo_station AS station_pkid
            FROM uhai.meteo_observation o
            JOIN uhai.meteo_station s ON s.pkid = o.fk_meteo_station
            WHERE {' AND '.join(predicates)}
        ),
        agg AS (
            SELECT bucket_start, count(DISTINCT station_pkid) AS station_count, count(*) AS observation_count
            FROM matched
            GROUP BY bucket_start
        )
        SELECT bs.bucket_start, COALESCE(a.station_count, 0) AS station_count,
               COALESCE(a.observation_count, 0) AS observation_count
        FROM bucket_series bs
        LEFT JOIN agg a USING (bucket_start)
        ORDER BY bs.bucket_start
    '''
    async with conn.cursor() as cur:
        await cur.execute(query, params)
        rows = await cur.fetchall()

    buckets = [
        TimeBucketOut(start=row['bucket_start'], end=row['bucket_start'] + bucket_interval,
                      station_count=row['station_count'], observation_count=row['observation_count'])
        for row in rows
    ]
    return AvailabilityBucketsOut(
        variable=_variable_ref(variable_row),
        context=_resolved_context(level_type, level_value, level_type2, level_value2, timerange),
        granularity=granularity, start=start, end=end,
        scope=_resolved_scope(network=network, source=source, bbox=bbox),
        buckets=buckets,
    )


async def get_instant_availability(
    conn: AsyncConnection, *, variable_code: str, at: datetime, max_age_seconds: float,
    level_type: Filter, level_value: Filter, level_type2: Filter, level_value2: Filter, timerange: Filter,
    reliable: Filter, network: str | None, source: str | None,
    bbox: tuple[float, float, float, float] | None,
) -> InstantAvailabilityOut:
    """How many distinct stations match the same selection `/layers/
    observations` would use, without fetching every feature: exactly at
    `at`, and anywhere in `[at - max_age_seconds, at]` (never a future
    value) - the same "latest per station, no future values" semantics as
    the layer, just counted instead of returned. `window_station_count`
    always includes every station counted by `exact_station_count`, since
    `at` itself is always inside `[at - max_age_seconds, at]`.
    """
    at = require_utc(at, 'at')
    _validate_max_age_seconds(max_age_seconds)
    _require_full_context(level_type, level_value, level_type2, level_value2, timerange)

    variable_row = await _fetch_variable_ref(conn, variable_code)

    params: list = [at, variable_row['pkid'], at, max_age_seconds, at]
    predicates = [
        'o.fk_meteo_variable = %s',
        'o.observed_at >= %s - make_interval(secs => %s)',
        'o.observed_at <= %s',
    ]
    for column, filt in zip(_CONTEXT_COLUMNS, (level_type, level_value, level_type2, level_value2, timerange)):
        predicates.append(sql_predicate(f'o.{column}', filt, params))
    predicates.append(sql_predicate('o.reliable', reliable, params))
    predicates.extend(_scope_predicates(params, network=network, source=source, bbox=bbox))

    query = f'''
        SELECT
            count(DISTINCT o.fk_meteo_station) FILTER (WHERE o.observed_at = %s) AS exact_station_count,
            count(DISTINCT o.fk_meteo_station) AS window_station_count
        FROM uhai.meteo_observation o
        JOIN uhai.meteo_station s ON s.pkid = o.fk_meteo_station
        WHERE {' AND '.join(predicates)}
    '''
    async with conn.cursor() as cur:
        await cur.execute(query, params)
        row = await cur.fetchone()

    return InstantAvailabilityOut(
        variable=_variable_ref(variable_row), at=at, max_age_seconds=max_age_seconds,
        context=_resolved_context(level_type, level_value, level_type2, level_value2, timerange),
        scope=_resolved_scope(network=network, source=source, bbox=bbox),
        exact_station_count=row['exact_station_count'], window_station_count=row['window_station_count'],
    )
