"""HTTP layer for /api/v1/meteo/*. Query-string parsing only; all business
logic and SQL live in app.services.meteo.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query

from ..dependencies import get_conn, get_settings
from ..geo import AREZZO_CENTER_LON_LAT, MAX_RADIUS_KM, parse_spatial_scope
from ..pagination import clamp_pagination
from ..schemas.common import GeoJSONFeature
from ..schemas.meteo import (
    AvailabilityBucketsOut, AvailabilityOut, InstantAvailabilityOut, LayerFeatureCollection,
    ObservationSeriesOut, StationFeatureCollection, StationProperties, VariablesOut,
)
from ..services import meteo as services
from ..services.meteo import MAX_AGE_SECONDS

router = APIRouter(prefix='/api/v1/meteo', tags=['meteo'])

_VARIABLE_DOC = 'Operational variable code from /api/v1/meteo/variables (e.g. AIR_TEMP)'
_NETWORK_DOC = 'Exact network code match (unique only within a source; combine with source to identify one network)'
_SOURCE_DOC = 'Exact source (provider) code match'
_BBOX_DOC = 'minLon,minLat,maxLon,maxLat in EPSG:4326; mutually exclusive with radius_km'
_RADIUS_DOC = (
    f'Keep only stations within this geodesic distance, in kilometres (border included; not a road distance), '
    f'of the conventional centre of Arezzo, lon {AREZZO_CENTER_LON_LAT[0]} / lat {AREZZO_CENTER_LON_LAT[1]} '
    f'(EPSG:4326). Greater than 0, at most {MAX_RADIUS_KM:g}; mutually exclusive with bbox')


@router.get('/variables', response_model=VariablesOut)
async def list_variables(conn=Depends(get_conn)) -> VariablesOut:
    """Operational variable catalog (uhai.meteo_variable) with units; empty until populated by an import."""
    return await services.list_variables(conn)


@router.get('/stations', response_model=StationFeatureCollection)
async def list_stations(
    network: Optional[str] = Query(None, description=_NETWORK_DOC),
    source: Optional[str] = Query(None, description=_SOURCE_DOC),
    bbox: Optional[str] = Query(None, description=_BBOX_DOC),
    radius_km: Optional[float] = Query(None, description=_RADIUS_DOC),
    limit: Optional[int] = Query(None, ge=1),
    offset: Optional[int] = Query(None, ge=0),
    conn=Depends(get_conn), settings=Depends(get_settings),
) -> StationFeatureCollection:
    resolved_limit, resolved_offset = clamp_pagination(limit, offset, settings)
    spatial = parse_spatial_scope(bbox, radius_km)
    return await services.list_stations(
        conn, network=network, source=source, spatial=spatial, limit=resolved_limit, offset=resolved_offset)


@router.get('/stations/{pkid}', response_model=GeoJSONFeature[StationProperties])
async def get_station(pkid: int, conn=Depends(get_conn)):
    return await services.get_station(conn, pkid)


@router.get('/stations/{pkid}/observations', response_model=ObservationSeriesOut)
async def station_observations(
    pkid: int,
    variable: str = Query(..., description=_VARIABLE_DOC),
    start: datetime = Query(..., description='Inclusive interval start; requires a UTC offset'),
    end: datetime = Query(..., description='Exclusive interval end; requires a UTC offset'),
    limit: Optional[int] = Query(None, ge=1),
    offset: Optional[int] = Query(None, ge=0),
    conn=Depends(get_conn), settings=Depends(get_settings),
) -> ObservationSeriesOut:
    resolved_limit, resolved_offset = clamp_pagination(limit, offset, settings)
    return await services.get_station_observations(
        conn, station_pkid=pkid, variable_code=variable, start=start, end=end,
        limit=resolved_limit, offset=resolved_offset)


@router.get('/availability', response_model=AvailabilityOut)
async def availability(
    variable: str = Query(..., description=_VARIABLE_DOC),
    station: Optional[int] = Query(None, description='Restrict to one station pkid'),
    network: Optional[str] = Query(None, description=_NETWORK_DOC),
    source: Optional[str] = Query(None, description=_SOURCE_DOC),
    bbox: Optional[str] = Query(None, description=_BBOX_DOC),
    radius_km: Optional[float] = Query(None, description=_RADIUS_DOC),
    conn=Depends(get_conn),
) -> AvailabilityOut:
    spatial = parse_spatial_scope(bbox, radius_km)
    return await services.get_availability(
        conn, variable_code=variable, station_pkid=station, network=network, source=source, spatial=spatial)


@router.get('/availability/buckets', response_model=AvailabilityBucketsOut)
async def availability_buckets(
    variable: str = Query(..., description=_VARIABLE_DOC),
    granularity: Literal['day', 'hour'] = Query(..., description="Bucket width: one calendar day or one hour"),
    start: datetime = Query(..., description='Inclusive range start; requires a UTC offset'),
    end: datetime = Query(..., description='Exclusive range end; requires a UTC offset'),
    network: Optional[str] = Query(None, description=_NETWORK_DOC),
    source: Optional[str] = Query(None, description=_SOURCE_DOC),
    bbox: Optional[str] = Query(None, description=_BBOX_DOC),
    radius_km: Optional[float] = Query(None, description=_RADIUS_DOC),
    conn=Depends(get_conn), settings=Depends(get_settings),
) -> AvailabilityBucketsOut:
    spatial = parse_spatial_scope(bbox, radius_km)
    return await services.get_availability_buckets(
        conn, variable_code=variable, granularity=granularity, start=start, end=end,
        network=network, source=source, spatial=spatial, max_buckets=settings.max_availability_buckets)


@router.get('/availability/instant', response_model=InstantAvailabilityOut)
async def availability_instant(
    variable: str = Query(..., description=_VARIABLE_DOC),
    at: datetime = Query(..., description='Reference timestamp; requires a UTC offset'),
    max_age_seconds: float = Query(
        ..., ge=0, le=MAX_AGE_SECONDS,
        description=f'Maximum age of the observation counted as "within window", in seconds (0..{MAX_AGE_SECONDS})'),
    network: Optional[str] = Query(None, description=_NETWORK_DOC),
    source: Optional[str] = Query(None, description=_SOURCE_DOC),
    bbox: Optional[str] = Query(None, description=_BBOX_DOC),
    radius_km: Optional[float] = Query(None, description=_RADIUS_DOC),
    conn=Depends(get_conn),
) -> InstantAvailabilityOut:
    spatial = parse_spatial_scope(bbox, radius_km)
    return await services.get_instant_availability(
        conn, variable_code=variable, at=at, max_age_seconds=max_age_seconds,
        network=network, source=source, spatial=spatial)


@router.get('/layers/observations', response_model=LayerFeatureCollection)
async def layer_observations(
    variable: str = Query(..., description=_VARIABLE_DOC),
    at: datetime = Query(..., description='Reference timestamp; requires a UTC offset'),
    max_age_seconds: float = Query(
        ..., ge=0, le=MAX_AGE_SECONDS,
        description=f'Maximum age of the selected observation, in seconds (0..{MAX_AGE_SECONDS})'),
    network: Optional[str] = Query(None, description=_NETWORK_DOC),
    source: Optional[str] = Query(None, description=_SOURCE_DOC),
    bbox: Optional[str] = Query(None, description=_BBOX_DOC),
    radius_km: Optional[float] = Query(None, description=_RADIUS_DOC),
    conn=Depends(get_conn), settings=Depends(get_settings),
) -> LayerFeatureCollection:
    spatial = parse_spatial_scope(bbox, radius_km)
    return await services.get_layer_observations(
        conn, variable_code=variable, at=at, max_age_seconds=max_age_seconds,
        network=network, source=source, spatial=spatial, max_features=settings.max_layer_features)
