"""HTTP layer for /api/v1/meteo/*. Query-string parsing only; all business
logic and SQL live in app.services.meteo.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query

from ..dependencies import get_conn, get_settings
from ..filters import parse_filter, parse_finite_float, parse_int4, parse_reliable, parse_timerange
from ..geo import parse_bbox
from ..pagination import clamp_pagination
from ..schemas.common import GeoJSONFeature
from ..schemas.meteo import (
    AvailabilityBucketsOut, AvailabilityOut, InstantAvailabilityOut, LayerFeatureCollection,
    ObservationSeriesOut, StationFeatureCollection, StationProperties, VariablesOut,
)
from ..services import meteo as services
from ..services.meteo import MAX_AGE_SECONDS

router = APIRouter(prefix='/api/v1/meteo', tags=['meteo'])

_CONTEXT_QUERY_DOC = (
    "a value, or the literal 'null' for an explicit IS NULL match; "
    'omitting the parameter applies no filter on this field'
)


def _context_filters(level_type, level_value, level_type2, level_value2, timerange) -> dict:
    return dict(
        level_type=parse_filter(level_type, parse_int4, label='level_type'),
        level_value=parse_filter(level_value, parse_finite_float, label='level_value'),
        level_type2=parse_filter(level_type2, parse_int4, label='level_type2'),
        level_value2=parse_filter(level_value2, parse_finite_float, label='level_value2'),
        timerange=parse_timerange(timerange),
    )


@router.get('/variables', response_model=VariablesOut)
async def list_variables(conn=Depends(get_conn)) -> VariablesOut:
    return await services.list_variables(conn)


@router.get('/stations', response_model=StationFeatureCollection)
async def list_stations(
    network: Optional[str] = Query(None, description='Exact station network match'),
    source: Optional[str] = Query(None, description='Exact station source match'),
    bbox: Optional[str] = Query(None, description='minLon,minLat,maxLon,maxLat in EPSG:4326'),
    limit: Optional[int] = Query(None, ge=1),
    offset: Optional[int] = Query(None, ge=0),
    conn=Depends(get_conn), settings=Depends(get_settings),
) -> StationFeatureCollection:
    resolved_limit, resolved_offset = clamp_pagination(limit, offset, settings)
    bbox_tuple = parse_bbox(bbox) if bbox is not None else None
    return await services.list_stations(
        conn, network=network, source=source, bbox=bbox_tuple, limit=resolved_limit, offset=resolved_offset)


@router.get('/stations/{pkid}', response_model=GeoJSONFeature[StationProperties])
async def get_station(pkid: int, conn=Depends(get_conn)):
    return await services.get_station(conn, pkid)


@router.get('/stations/{pkid}/observations', response_model=ObservationSeriesOut)
async def station_observations(
    pkid: int,
    variable: str = Query(..., description='MeteoHub variable code, e.g. B12101'),
    start: datetime = Query(..., description='Inclusive interval start; requires a UTC offset'),
    end: datetime = Query(..., description='Exclusive interval end; requires a UTC offset'),
    level_type: Optional[str] = Query(None, description=_CONTEXT_QUERY_DOC),
    level_value: Optional[str] = Query(None, description=_CONTEXT_QUERY_DOC),
    level_type2: Optional[str] = Query(None, description=_CONTEXT_QUERY_DOC),
    level_value2: Optional[str] = Query(None, description=_CONTEXT_QUERY_DOC),
    timerange: Optional[str] = Query(None, description="'p1,p2,p3' " + _CONTEXT_QUERY_DOC),
    reliable: Optional[str] = Query(None, description="'true', 'false', or 'null' for unknown; omit for no filter"),
    limit: Optional[int] = Query(None, ge=1),
    offset: Optional[int] = Query(None, ge=0),
    conn=Depends(get_conn), settings=Depends(get_settings),
) -> ObservationSeriesOut:
    resolved_limit, resolved_offset = clamp_pagination(limit, offset, settings)
    filters = _context_filters(level_type, level_value, level_type2, level_value2, timerange)
    return await services.get_station_observations(
        conn, station_pkid=pkid, variable_code=variable, start=start, end=end,
        reliable=parse_reliable(reliable), limit=resolved_limit, offset=resolved_offset, **filters)


@router.get('/availability', response_model=AvailabilityOut)
async def availability(
    variable: str = Query(..., description='MeteoHub variable code, e.g. B12101'),
    station: Optional[int] = Query(None, description='Restrict to one station pkid'),
    network: Optional[str] = Query(None, description='Restrict to one station network'),
    bbox: Optional[str] = Query(None, description='minLon,minLat,maxLon,maxLat in EPSG:4326'),
    conn=Depends(get_conn),
) -> AvailabilityOut:
    bbox_tuple = parse_bbox(bbox) if bbox is not None else None
    return await services.get_availability(
        conn, variable_code=variable, station_pkid=station, network=network, bbox=bbox_tuple)


@router.get('/availability/buckets', response_model=AvailabilityBucketsOut)
async def availability_buckets(
    variable: str = Query(..., description='MeteoHub variable code, e.g. B12101'),
    granularity: Literal['day', 'hour'] = Query(..., description="Bucket width: one calendar day or one hour"),
    start: datetime = Query(..., description='Inclusive range start; requires a UTC offset'),
    end: datetime = Query(..., description='Exclusive range end; requires a UTC offset'),
    level_type: Optional[str] = Query(None, description='Required: ' + _CONTEXT_QUERY_DOC),
    level_value: Optional[str] = Query(None, description='Required: ' + _CONTEXT_QUERY_DOC),
    level_type2: Optional[str] = Query(None, description='Required: ' + _CONTEXT_QUERY_DOC),
    level_value2: Optional[str] = Query(None, description='Required: ' + _CONTEXT_QUERY_DOC),
    timerange: Optional[str] = Query(None, description="Required: 'p1,p2,p3' " + _CONTEXT_QUERY_DOC),
    network: Optional[str] = Query(None, description='Exact station network match'),
    source: Optional[str] = Query(None, description='Exact station source match'),
    bbox: Optional[str] = Query(None, description='minLon,minLat,maxLon,maxLat in EPSG:4326'),
    conn=Depends(get_conn), settings=Depends(get_settings),
) -> AvailabilityBucketsOut:
    filters = _context_filters(level_type, level_value, level_type2, level_value2, timerange)
    bbox_tuple = parse_bbox(bbox) if bbox is not None else None
    return await services.get_availability_buckets(
        conn, variable_code=variable, granularity=granularity, start=start, end=end,
        network=network, source=source, bbox=bbox_tuple, max_buckets=settings.max_availability_buckets, **filters)


@router.get('/availability/instant', response_model=InstantAvailabilityOut)
async def availability_instant(
    variable: str = Query(..., description='MeteoHub variable code, e.g. B12101'),
    at: datetime = Query(..., description='Reference timestamp; requires a UTC offset'),
    max_age_seconds: float = Query(
        ..., ge=0, le=MAX_AGE_SECONDS,
        description=f'Maximum age of the observation counted as "within window", in seconds (0..{MAX_AGE_SECONDS})'),
    level_type: Optional[str] = Query(None, description='Required: ' + _CONTEXT_QUERY_DOC),
    level_value: Optional[str] = Query(None, description='Required: ' + _CONTEXT_QUERY_DOC),
    level_type2: Optional[str] = Query(None, description='Required: ' + _CONTEXT_QUERY_DOC),
    level_value2: Optional[str] = Query(None, description='Required: ' + _CONTEXT_QUERY_DOC),
    timerange: Optional[str] = Query(None, description="Required: 'p1,p2,p3' " + _CONTEXT_QUERY_DOC),
    reliable: Optional[str] = Query(None, description="'true', 'false', or 'null' for unknown; omit for no filter"),
    network: Optional[str] = Query(None, description='Exact station network match'),
    source: Optional[str] = Query(None, description='Exact station source match'),
    bbox: Optional[str] = Query(None, description='minLon,minLat,maxLon,maxLat in EPSG:4326'),
    conn=Depends(get_conn),
) -> InstantAvailabilityOut:
    filters = _context_filters(level_type, level_value, level_type2, level_value2, timerange)
    bbox_tuple = parse_bbox(bbox) if bbox is not None else None
    return await services.get_instant_availability(
        conn, variable_code=variable, at=at, max_age_seconds=max_age_seconds,
        reliable=parse_reliable(reliable), network=network, source=source, bbox=bbox_tuple, **filters)


@router.get('/layers/observations', response_model=LayerFeatureCollection)
async def layer_observations(
    variable: str = Query(..., description='MeteoHub variable code, e.g. B12101'),
    at: datetime = Query(..., description='Reference timestamp; requires a UTC offset'),
    max_age_seconds: float = Query(
        ..., ge=0, le=MAX_AGE_SECONDS,
        description=f'Maximum age of the selected observation, in seconds (0..{MAX_AGE_SECONDS})'),
    level_type: Optional[str] = Query(None, description='Required: ' + _CONTEXT_QUERY_DOC),
    level_value: Optional[str] = Query(None, description='Required: ' + _CONTEXT_QUERY_DOC),
    level_type2: Optional[str] = Query(None, description='Required: ' + _CONTEXT_QUERY_DOC),
    level_value2: Optional[str] = Query(None, description='Required: ' + _CONTEXT_QUERY_DOC),
    timerange: Optional[str] = Query(None, description="Required: 'p1,p2,p3' " + _CONTEXT_QUERY_DOC),
    reliable: Optional[str] = Query(None, description="'true', 'false', or 'null' for unknown; omit for no filter"),
    network: Optional[str] = Query(None, description='Exact station network match'),
    source: Optional[str] = Query(None, description='Exact station source match'),
    bbox: Optional[str] = Query(None, description='minLon,minLat,maxLon,maxLat in EPSG:4326'),
    conn=Depends(get_conn), settings=Depends(get_settings),
) -> LayerFeatureCollection:
    filters = _context_filters(level_type, level_value, level_type2, level_value2, timerange)
    bbox_tuple = parse_bbox(bbox) if bbox is not None else None
    return await services.get_layer_observations(
        conn, variable_code=variable, at=at, max_age_seconds=max_age_seconds,
        reliable=parse_reliable(reliable), network=network, source=source, bbox=bbox_tuple,
        max_features=settings.max_layer_features, **filters)
