"""Response models for the meteo read API, over the operational model
``uhai.meteo_source -> meteo_network -> meteo_station -> meteo_observation``
(see database/init/01-schema.sql).

Values are returned exactly as stored: ``temperature`` is air temperature in
degrees Celsius and ``humidity`` is relative humidity in percent, both
already normalized at import. This layer never converts or relabels them.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .common import GeoJSONFeatureCollection, PaginationMeta


class VariableOut(BaseModel):
    """One entry of the small static catalog of operational quantities
    (``temperature``, ``humidity``) - not a database table."""
    code: str
    name: str
    unit: str = Field(description="Unit symbol: '°C' for temperature, '%' for relative humidity")


class VariablesOut(BaseModel):
    variables: list[VariableOut]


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
    observed_at: datetime
    registered_at: Optional[datetime] = Field(
        None, description='When the source system registered the observation; null when not supplied. '
                          'Never the UHAI ingestion time.')
    value: float = Field(description="Value of the requested variable, in the variable's unit")


class ObservationSeriesOut(BaseModel):
    station: StationRef
    variable: VariableOut
    start: datetime
    end: datetime
    pagination: PaginationMeta
    observations: list[ObservationOut]


class AvailabilityScope(BaseModel):
    """Geographic/station scope actually applied to a request - echoed back
    so a client can never mistake a stale scope selection for the one that
    produced these particular numbers. ``source``/``network`` are codes."""
    network: Optional[str] = None
    source: Optional[str] = None
    bbox: Optional[tuple[float, float, float, float]] = None


class AvailabilityFilters(AvailabilityScope):
    station: Optional[int] = None


class AvailabilityOut(BaseModel):
    """Overall extent of the requested variable: only observations whose
    value for that variable is not NULL are counted. ``first_observed_at``/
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
    variable_name: str
    value: float
    unit: str
    observed_at: datetime
    registered_at: Optional[datetime] = None
    age_seconds: float


class LayerQueryMeta(BaseModel):
    variable: VariableOut
    at: datetime
    max_age_seconds: float
    scope: AvailabilityScope


class LayerFeatureCollection(GeoJSONFeatureCollection[LayerFeatureProperties]):
    meta: LayerQueryMeta
