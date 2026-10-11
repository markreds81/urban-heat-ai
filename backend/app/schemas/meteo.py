"""Response models for the meteo read API, over the operational model
``uhai.meteo_source -> meteo_network -> meteo_station -> meteo_observation``,
with ``meteo_variable`` (what was measured, in which unit) and
``meteo_context`` (temporal processing and measurement level) - see
database/init/01-schema.sql (tables) and 03-data.sql (fixed catalogs).

Values are returned exactly as stored, in the unit of their variable, already
normalized at import. This layer never converts or relabels them.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from .common import GeoJSONFeatureCollection, PaginationMeta


class VariableOut(BaseModel):
    """One entry of the operational catalog ``uhai.meteo_variable``."""
    code: str = Field(description='Canonical uppercase code, e.g. AIR_TEMP')
    display_name: str = Field(description='Human-readable label, e.g. "Air temperature"')
    unit: str = Field(description="Unit symbol of every value of this variable, e.g. '°C', '%', 'hPa'")
    description: Optional[str] = None
    is_circular: bool = Field(
        description='Angular quantity (e.g. wind direction): never average it or colour it on a linear scale')


class VariablesOut(BaseModel):
    variables: list[VariableOut]


class ContextOut(BaseModel):
    """Temporal processing and measurement level of an observation
    (``uhai.meteo_context``). A ``sum``/``mean``/``min``/``max`` value refers
    to the ``period_seconds`` interval ending at ``observed_at``; it is not an
    instantaneous measurement."""
    code: str
    processing: Literal['instant', 'sum', 'mean', 'min', 'max', 'unknown']
    period_seconds: Optional[int] = Field(
        None, description='Length of the processing interval ending at observed_at; null for instant/unknown')
    level_type: Literal['height_above_ground', 'ground_surface', 'unknown']
    level_height: Optional[float] = Field(
        None, description='Height above ground in metres when level_type is height_above_ground')
    description: str


class SourceRef(BaseModel):
    """Data provider (``uhai.meteo_source``)."""
    pkid: int
    code: str
    display_name: str


class NetworkRef(BaseModel):
    """Station network (``uhai.meteo_network``); ``code`` is unique only
    within its source."""
    pkid: int
    code: str
    display_name: str


class StationProperties(BaseModel):
    pkid: int
    code: str = Field(description='Station identifier, unique within its network (not globally)')
    display_name: str
    elevation: Optional[float] = Field(None, description='Station elevation in metres; null when unknown')
    source: SourceRef
    network: NetworkRef


class StationFeatureCollection(GeoJSONFeatureCollection[StationProperties]):
    pagination: PaginationMeta


class StationRef(BaseModel):
    pkid: int
    code: str
    display_name: str
    source: SourceRef
    network: NetworkRef


class ObservationOut(BaseModel):
    pkid: int
    observed_at: datetime = Field(description='Observation instant; for interval statistics, the end of the interval')
    registered_at: Optional[datetime] = Field(
        None, description='When the source system registered the observation; null when not supplied. '
                          'Never the UHAI ingestion time.')
    value: float = Field(description="Value of the requested variable, in the variable's unit")
    context_code: str = Field(description='Code of this observation\'s context, described in the series `contexts`')


class ObservationSeriesOut(BaseModel):
    station: StationRef
    variable: VariableOut
    start: datetime
    end: datetime
    pagination: PaginationMeta
    contexts: list[ContextOut] = Field(description='Definitions of the contexts used by `observations`')
    observations: list[ObservationOut]


class CircleScope(BaseModel):
    """The "Around Arezzo" circular filter actually applied: stations whose
    geodesic distance from ``center`` (WGS84 spheroid) is at most
    ``radius_km``, border included. Not a road distance."""
    center: tuple[float, float] = Field(
        description='Conventional centre of Arezzo, [longitude, latitude] in EPSG:4326')
    radius_km: float = Field(description='Radius in kilometres')
    crs: Literal['EPSG:4326'] = 'EPSG:4326'


class AvailabilityScope(BaseModel):
    """Geographic/station scope actually applied to a request - echoed back
    so a client can never mistake a stale scope selection for the one that
    produced these particular numbers. ``source``/``network`` are codes.
    ``spatial_mode`` says which geographic filter applied: ``none`` (entire
    network), ``bbox`` (``bbox`` set) or ``circle`` (``circle`` set)."""
    # A misspelt field must fail loudly, never be dropped from the echo.
    model_config = ConfigDict(extra='forbid')
    network: Optional[str] = None
    source: Optional[str] = None
    spatial_mode: Literal['none', 'bbox', 'circle'] = 'none'
    bbox: Optional[tuple[float, float, float, float]] = Field(
        None, description='[minLon, minLat, maxLon, maxLat] in EPSG:4326 when spatial_mode is bbox')
    circle: Optional[CircleScope] = Field(None, description='Applied circle when spatial_mode is circle')


class AvailabilityFilters(AvailabilityScope):
    station: Optional[int] = None


class AvailabilityOut(BaseModel):
    """Overall extent of the requested variable: only observations of that
    variable are counted. ``first_observed_at``/
    ``last_observed_at`` are null when ``count`` is 0."""
    variable: VariableOut
    filters: AvailabilityFilters
    count: int
    first_observed_at: Optional[datetime] = None
    last_observed_at: Optional[datetime] = None


class TimeBucketOut(BaseModel):
    """One `[start, end)` UTC interval. `station_count` is the number of
    *distinct* stations with at least one observation anywhere in the
    interval (a station with several observations in it is still counted
    once) - not the number of stations with an observation exactly at
    `start`. An interval with no observations is still included, with both
    counts `0`, never omitted."""
    start: datetime
    end: datetime
    station_count: int
    observation_count: int


class AvailabilityBucketsOut(BaseModel):
    variable: VariableOut
    granularity: Literal['day', 'hour']
    start: datetime
    end: datetime
    scope: AvailabilityScope
    buckets: list[TimeBucketOut]


class InstantAvailabilityOut(BaseModel):
    """Companion to `LayerQueryMeta`/`/layers/observations`: the same
    `at`/`max_age_seconds`/variable/scope, but reporting *how many distinct
    stations* would be selected, without fetching every feature.
    `window_station_count` always includes every station counted by
    `exact_station_count` (a match at exactly `at` is also inside
    `[at - max_age_seconds, at]`)."""
    variable: VariableOut
    at: datetime
    max_age_seconds: float
    scope: AvailabilityScope
    exact_station_count: int
    window_station_count: int


class LayerFeatureProperties(BaseModel):
    station_pkid: int
    station_code: str
    station_display_name: str
    station_elevation: Optional[float] = Field(None, description='Station elevation in metres; null when unknown')
    source: SourceRef
    network: NetworkRef
    observation_pkid: int
    variable_code: str
    variable_display_name: str
    value: float
    unit: str
    context: ContextOut
    observed_at: datetime = Field(description='Observation instant; for interval statistics, the end of the interval')
    registered_at: Optional[datetime] = None
    age_seconds: float


class LayerQueryMeta(BaseModel):
    variable: VariableOut
    at: datetime
    max_age_seconds: float
    scope: AvailabilityScope


class LayerFeatureCollection(GeoJSONFeatureCollection[LayerFeatureProperties]):
    meta: LayerQueryMeta
