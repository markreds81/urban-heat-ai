"""Application logic and SQL for the meteo read API.

Framework-agnostic: functions take a psycopg AsyncConnection and plain
values, and return plain dicts/pydantic models. No FastAPI import here, so a
future independent AI module can reuse this module and app.db directly
without depending on the web layer (see backend/README.md).

Reads only the operational tables ``uhai.meteo_source``, ``meteo_network``,
``meteo_station`` and ``meteo_observation``; never ``staging.*``.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import math

from psycopg import AsyncConnection

from ..errors import NotFoundError, ValidationError
from ..schemas.common import GeoJSONFeature, GeoJSONPoint, PaginationMeta
from ..schemas.meteo import (
    AvailabilityBucketsOut, AvailabilityFilters, AvailabilityOut, AvailabilityScope, InstantAvailabilityOut,
    LayerFeatureCollection, LayerFeatureProperties, LayerQueryMeta, NetworkRef, ObservationOut,
    ObservationSeriesOut, SourceRef, StationFeatureCollection, StationProperties, StationRef, TimeBucketOut,
    VariableOut, VariablesOut,
)


@dataclass(frozen=True)
class Quantity:
    code: str
    name: str
    unit: str
    # Column of uhai.meteo_observation holding this quantity. Only ever
    # taken from `QUANTITIES` below, never from request input, so it is
    # safe to place in SQL text.
    column: str

    def out(self) -> VariableOut:
        return VariableOut(code=self.code, name=self.name, unit=self.unit)


# The complete, static catalog of selectable operational quantities. Units
# match the column comments in database/init/01-schema.sql; values are
# already normalized at import, so nothing here converts them.
QUANTITIES: dict[str, Quantity] = {
    'temperature': Quantity(code='temperature', name='Air temperature', unit='°C', column='temperature'),
    'humidity': Quantity(code='humidity', name='Relative humidity', unit='%', column='humidity'),
}

# make_interval(secs => x) and timestamp arithmetic overflow PostgreSQL's
# interval/timestamp range for very large (but finite) inputs ("interval out
# of range"), which would otherwise surface as an uncaught 500. 100 years is
# far beyond any plausible use of "how stale can a layer observation be" and
# comfortably inside PostgreSQL's interval range (microseconds fit in int64
# up to roughly 292,000 years).
MAX_AGE_SECONDS = 100 * 365 * 24 * 3600

# Station with its network and source, resolved through the foreign keys.
# Every query below that exposes or filters stations uses these aliases.
_STATION_JOINS = '''
    JOIN uhai.meteo_network n ON n.pkid = s.fk_meteo_network
    JOIN uhai.meteo_source src ON src.pkid = n.fk_meteo_source
'''

_STATION_COLUMNS = '''
    s.pkid AS station_pkid, s.code AS station_code, s.display_name AS station_display_name,
    s.elevation AS station_elevation, ST_AsGeoJSON(s.geom) AS geom_json,
    src.pkid AS source_pkid, src.code AS source_code, src.display_name AS source_display_name,
    n.pkid AS network_pkid, n.code AS network_code, n.display_name AS network_display_name
'''


def require_utc(value: datetime, label: str) -> datetime:
    """Reject a naive timestamp; return the same instant normalized to UTC."""
    if value.tzinfo is None:
        raise ValidationError(f'{label}: timestamp must include a UTC offset')
    return value.astimezone(timezone.utc)


def _quantity(code: str) -> Quantity:
    quantity = QUANTITIES.get(code)
    if quantity is None:
        raise ValidationError(f'unknown variable code {code!r}; expected one of {sorted(QUANTITIES)}')
    return quantity


def _validate_max_age_seconds(max_age_seconds: float) -> None:
    if not math.isfinite(max_age_seconds):
        raise ValidationError('max_age_seconds must be a finite number (NaN/Infinity are not supported)')
    if not 0 <= max_age_seconds <= MAX_AGE_SECONDS:
        raise ValidationError(f'max_age_seconds must be between 0 and {MAX_AGE_SECONDS}')


def _scope_predicates(params: list, *, network: str | None, source: str | None,
                       bbox: tuple[float, float, float, float] | None) -> list[str]:
    """Station-scope predicates shared by every endpoint that filters
    stations - appends to `params` in the same order as the returned
    predicates. `network`/`source` are codes; a network code is unique only
    within its source, so `network` alone may match networks of several
    sources (combine it with `source` to identify exactly one)."""
    predicates = []
    if network is not None:
        predicates.append('n.code = %s')
        params.append(network)
    if source is not None:
        predicates.append('src.code = %s')
        params.append(source)
    if bbox is not None:
        min_lon, min_lat, max_lon, max_lat = bbox
        predicates.append('s.geom && ST_MakeEnvelope(%s, %s, %s, %s, 4326)')
        params.extend([min_lon, min_lat, max_lon, max_lat])
    return predicates


def _station_point(geom_json: str) -> GeoJSONPoint:
    geometry = json.loads(geom_json)
    lon, lat = geometry['coordinates']
    return GeoJSONPoint(coordinates=(lon, lat))


def _source_ref(row: dict) -> SourceRef:
    return SourceRef(pkid=row['source_pkid'], code=row['source_code'], display_name=row['source_display_name'])


def _network_ref(row: dict) -> NetworkRef:
    return NetworkRef(pkid=row['network_pkid'], code=row['network_code'], display_name=row['network_display_name'])


def _station_properties(row: dict) -> StationProperties:
    return StationProperties(
        pkid=row['station_pkid'], code=row['station_code'], display_name=row['station_display_name'],
        elevation=row['station_elevation'], source=_source_ref(row), network=_network_ref(row),
    )


def list_variables() -> VariablesOut:
    return VariablesOut(variables=[quantity.out() for quantity in QUANTITIES.values()])


async def list_stations(
    conn: AsyncConnection, *, network: str | None, source: str | None,
    bbox: tuple[float, float, float, float] | None, limit: int, offset: int,
) -> StationFeatureCollection:
    params: list = []
    predicates = ['TRUE', *_scope_predicates(params, network=network, source=source, bbox=bbox)]
    query = f'''
        SELECT {_STATION_COLUMNS}
        FROM uhai.meteo_station s
        {_STATION_JOINS}
        WHERE {' AND '.join(predicates)}
        ORDER BY s.pkid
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


async def _fetch_station_row(conn: AsyncConnection, pkid: int) -> dict:
    async with conn.cursor() as cur:
        await cur.execute(f'''
            SELECT {_STATION_COLUMNS}
            FROM uhai.meteo_station s
            {_STATION_JOINS}
            WHERE s.pkid = %s
        ''', (pkid,))
        row = await cur.fetchone()
    if row is None:
        raise NotFoundError(f'station {pkid} not found')
    return row


async def get_station(conn: AsyncConnection, pkid: int) -> GeoJSONFeature:
    row = await _fetch_station_row(conn, pkid)
    return GeoJSONFeature(geometry=_station_point(row['geom_json']), properties=_station_properties(row))


async def get_station_observations(
    conn: AsyncConnection, *, station_pkid: int, variable_code: str, start: datetime, end: datetime,
    limit: int, offset: int,
) -> ObservationSeriesOut:
    quantity = _quantity(variable_code)
    start = require_utc(start, 'start')
    end = require_utc(end, 'end')
    if not start < end:
        raise ValidationError('start must be before end (interval is [start, end))')

    station_row = await _fetch_station_row(conn, station_pkid)

    # One row per station and instant (uq_meteo_observation), so ordering by
    # observed_at alone is already deterministic; pkid is a harmless tiebreak.
    query = f'''
        SELECT pkid, observed_at, registered_at, {quantity.column} AS value
        FROM uhai.meteo_observation
        WHERE fk_meteo_station = %s AND observed_at >= %s AND observed_at < %s
          AND {quantity.column} IS NOT NULL
        ORDER BY observed_at ASC, pkid ASC
        LIMIT %s OFFSET %s
    '''
    async with conn.cursor() as cur:
        await cur.execute(query, [station_pkid, start, end, limit + 1, offset])
        rows = await cur.fetchall()
    has_more = len(rows) > limit
    rows = rows[:limit]

    observations = [
        ObservationOut(pkid=row['pkid'], observed_at=row['observed_at'], registered_at=row['registered_at'],
                        value=row['value'])
        for row in rows
    ]
    return ObservationSeriesOut(
        station=StationRef(pkid=station_row['station_pkid'], code=station_row['station_code'],
                            display_name=station_row['station_display_name'],
                            source=_source_ref(station_row), network=_network_ref(station_row)),
        variable=quantity.out(), start=start, end=end,
        pagination=PaginationMeta(limit=limit, offset=offset, returned=len(observations), has_more=has_more),
        observations=observations,
    )


async def get_availability(
    conn: AsyncConnection, *, variable_code: str, station_pkid: int | None, network: str | None,
    source: str | None = None, bbox: tuple[float, float, float, float] | None = None,
) -> AvailabilityOut:
    quantity = _quantity(variable_code)
    params: list = []
    predicates = [f'o.{quantity.column} IS NOT NULL',
                  *_scope_predicates(params, network=network, source=source, bbox=bbox)]
    if station_pkid is not None:
        predicates.append('o.fk_meteo_station = %s')
        params.append(station_pkid)

    query = f'''
        SELECT count(*) AS count, min(o.observed_at) AS first_observed_at, max(o.observed_at) AS last_observed_at
        FROM uhai.meteo_observation o
        JOIN uhai.meteo_station s ON s.pkid = o.fk_meteo_station
        {_STATION_JOINS}
        WHERE {' AND '.join(predicates)}
    '''
    async with conn.cursor() as cur:
        await cur.execute(query, params)
        row = await cur.fetchone()
    return AvailabilityOut(
        variable=quantity.out(),
        filters=AvailabilityFilters(station=station_pkid, network=network, source=source, bbox=bbox),
        count=row['count'], first_observed_at=row['first_observed_at'], last_observed_at=row['last_observed_at'],
    )


def _window_predicates(quantity: Quantity, params: list, at: datetime, max_age_seconds: float) -> list[str]:
    """`[at - max_age_seconds, at]` (closed, never a future value), counting
    only observations where the selected quantity is present."""
    params.extend([at, max_age_seconds, at])
    return [
        f'o.{quantity.column} IS NOT NULL',
        'o.observed_at >= %s - make_interval(secs => %s)',
        'o.observed_at <= %s',
    ]


async def get_layer_observations(
    conn: AsyncConnection, *, variable_code: str, at: datetime, max_age_seconds: float,
    network: str | None, source: str | None,
    bbox: tuple[float, float, float, float] | None, max_features: int,
) -> LayerFeatureCollection:
    quantity = _quantity(variable_code)
    at = require_utc(at, 'at')
    _validate_max_age_seconds(max_age_seconds)

    params: list = []
    predicates = _window_predicates(quantity, params, at, max_age_seconds)
    predicates.extend(_scope_predicates(params, network=network, source=source, bbox=bbox))

    # Latest observation per station; (fk_meteo_station, observed_at) is
    # unique, so the choice is deterministic.
    query = f'''
        SELECT DISTINCT ON (o.fk_meteo_station)
            o.pkid AS observation_pkid, o.observed_at, o.registered_at, o.{quantity.column} AS value,
            {_STATION_COLUMNS}
        FROM uhai.meteo_observation o
        JOIN uhai.meteo_station s ON s.pkid = o.fk_meteo_station
        {_STATION_JOINS}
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
        properties = LayerFeatureProperties(
            station_pkid=row['station_pkid'], station_code=row['station_code'],
            station_display_name=row['station_display_name'], station_elevation=row['station_elevation'],
            source=_source_ref(row), network=_network_ref(row),
            observation_pkid=row['observation_pkid'],
            variable_code=quantity.code, variable_name=quantity.name, value=row['value'], unit=quantity.unit,
            observed_at=row['observed_at'], registered_at=row['registered_at'],
            age_seconds=(at - row['observed_at']).total_seconds(),
        )
        features.append(GeoJSONFeature(geometry=_station_point(row['geom_json']), properties=properties))

    return LayerFeatureCollection(
        features=features,
        meta=LayerQueryMeta(variable=quantity.out(), at=at, max_age_seconds=max_age_seconds,
                             scope=AvailabilityScope(network=network, source=source, bbox=bbox)),
    )


_GRANULARITY_INTERVALS: dict[str, timedelta] = {'day': timedelta(days=1), 'hour': timedelta(hours=1)}


async def get_availability_buckets(
    conn: AsyncConnection, *, variable_code: str, granularity: str, start: datetime, end: datetime,
    network: str | None, source: str | None, bbox: tuple[float, float, float, float] | None, max_buckets: int,
) -> AvailabilityBucketsOut:
    """Daily/hourly `[start, end)` distribution for the calendar and hour
    grid (see backend/README.md): one query, aggregated in the database -
    the caller asks once per displayed month or day, never once per cell.
    Empty buckets are included explicitly (`LEFT JOIN` below), not omitted.
    Only observations with a non-NULL value for the variable are counted.
    """
    quantity = _quantity(variable_code)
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

    # Positional params, in the exact order their `%s` appear in `query`
    # below: the `bucket_series`/`date_bin` arguments first, then `matched`'s
    # own WHERE clause (range, then every scope predicate appended after).
    params: list = [start, end, bucket_interval, bucket_interval, bucket_interval, start, start, end]
    predicates = [f'o.{quantity.column} IS NOT NULL', 'o.observed_at >= %s', 'o.observed_at < %s']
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
            {_STATION_JOINS}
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
        variable=quantity.out(), granularity=granularity, start=start, end=end,
        scope=AvailabilityScope(network=network, source=source, bbox=bbox),
        buckets=buckets,
    )


async def get_instant_availability(
    conn: AsyncConnection, *, variable_code: str, at: datetime, max_age_seconds: float,
    network: str | None, source: str | None, bbox: tuple[float, float, float, float] | None,
) -> InstantAvailabilityOut:
    """How many distinct stations match the same selection `/layers/
    observations` would use, without fetching every feature: exactly at
    `at`, and anywhere in `[at - max_age_seconds, at]` (never a future
    value) - the same "latest per station, no future values, variable value
    present" semantics as the layer, just counted instead of returned.
    """
    quantity = _quantity(variable_code)
    at = require_utc(at, 'at')
    _validate_max_age_seconds(max_age_seconds)

    params: list = [at]
    predicates = _window_predicates(quantity, params, at, max_age_seconds)
    predicates.extend(_scope_predicates(params, network=network, source=source, bbox=bbox))

    query = f'''
        SELECT
            count(DISTINCT o.fk_meteo_station) FILTER (WHERE o.observed_at = %s) AS exact_station_count,
            count(DISTINCT o.fk_meteo_station) AS window_station_count
        FROM uhai.meteo_observation o
        JOIN uhai.meteo_station s ON s.pkid = o.fk_meteo_station
        {_STATION_JOINS}
        WHERE {' AND '.join(predicates)}
    '''
    async with conn.cursor() as cur:
        await cur.execute(query, params)
        row = await cur.fetchone()

    return InstantAvailabilityOut(
        variable=quantity.out(), at=at, max_age_seconds=max_age_seconds,
        scope=AvailabilityScope(network=network, source=source, bbox=bbox),
        exact_station_count=row['exact_station_count'], window_station_count=row['window_station_count'],
    )
