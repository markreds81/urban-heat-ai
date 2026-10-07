"""Response models for the meteo read API. Values keep their original WMO
units exactly as imported (see scripts/catalogs/README.md); this layer never
converts or relabels them.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .common import GeoJSONFeatureCollection, PaginationMeta


class UnitOut(BaseModel):
    pkid: int
    code: str
    name: str
    wmo_uri: Optional[str] = None


class VariableOut(BaseModel):
    pkid: int
    code: str
    wmo_fxy: Optional[str] = None
    name: Optional[str] = None
    unit: Optional[UnitOut] = None


class VariablesOut(BaseModel):
    variables: list[VariableOut]


class StationProperties(BaseModel):
    pkid: int
    source: str
    network: str
    external_id: Optional[str] = None
    display_name: str
    elevation: Optional[float] = Field(None, description="Station elevation in metres")


class StationFeatureCollection(GeoJSONFeatureCollection[StationProperties]):
    pagination: PaginationMeta


class ObservationContext(BaseModel):
    """Full MeteoHub measurement context: both vertical level pairs and the
    3-element ``timerange`` indicator. See database/init/20-sir-staging.sql.
    Any field, and any individual element of ``timerange``, may legitimately
    be ``null`` in the data (e.g. ``[254, null, 0]``); that is different from
    a filter *omitting* the field, or from the whole ``timerange`` column
    being SQL NULL (see app/filters.py).
    """
    level_type: Optional[int] = None
    level_value: Optional[float] = None
    level_type2: Optional[int] = None
    level_value2: Optional[float] = None
    timerange: Optional[tuple[Optional[int], Optional[int], Optional[int]]] = None


class VariableRef(BaseModel):
    pkid: int
    code: str
    name: Optional[str] = None
    unit_code: Optional[str] = None
    unit_name: Optional[str] = None


class StationRef(BaseModel):
    pkid: int
    display_name: str
    source: str
    network: str


class ObservationOut(BaseModel):
    pkid: int
    observed_at: datetime
    value: float
    reliable: Optional[bool] = None
    context: ObservationContext


class ObservationSeriesOut(BaseModel):
    station: StationRef
    variable: VariableRef
    start: datetime
    end: datetime
    pagination: PaginationMeta
    observations: list[ObservationOut]


class AvailabilityContextOut(BaseModel):
    context: ObservationContext
    count: int
    first_observed_at: datetime
    last_observed_at: datetime


class AvailabilityFilters(BaseModel):
    station: Optional[int] = None
    network: Optional[str] = None
    bbox: Optional[tuple[float, float, float, float]] = None


class AvailabilityOut(BaseModel):
    variable: VariableRef
    filters: AvailabilityFilters
    contexts: list[AvailabilityContextOut]


class AvailabilityScope(BaseModel):
    """Geographic/station scope actually applied to a request - echoed back
    so a client can never mistake a stale scope selection for the one that
    produced these particular numbers (same reasoning as `LayerQueryMeta`
    echoing the resolved context/at/max_age_seconds below)."""
    network: Optional[str] = None
    source: Optional[str] = None
    bbox: Optional[tuple[float, float, float, float]] = None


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
    variable: VariableRef
    context: ObservationContext
    granularity: Literal['day', 'hour']
    start: datetime
    end: datetime
    scope: AvailabilityScope
    buckets: list[TimeBucketOut]


class InstantAvailabilityOut(BaseModel):
    """Companion to `LayerQueryMeta`/`/layers/observations`: the same
    `at`/`max_age_seconds`/context/scope, but reporting *how many distinct
    stations* would be selected, without fetching every feature. See
    backend/README.md, "Instant availability summary" for the exact/window
    distinction: `window_station_count` always includes every station
    counted by `exact_station_count` (a match at exactly `at` is also inside
    `[at - max_age_seconds, at]`)."""
    variable: VariableRef
    at: datetime
    max_age_seconds: float
    context: ObservationContext
    scope: AvailabilityScope
    exact_station_count: int
    window_station_count: int


class LayerFeatureProperties(BaseModel):
    station_pkid: int
    station_display_name: str
    source: str
    network: str
    observation_pkid: int
    variable_code: str
    variable_name: Optional[str] = None
    value: float
    unit_code: Optional[str] = None
    unit_name: Optional[str] = None
    observed_at: datetime
    age_seconds: float
    reliable: Optional[bool] = None
    context: ObservationContext


class LayerQueryMeta(BaseModel):
    variable: VariableRef
    at: datetime
    max_age_seconds: float
    context: ObservationContext


class LayerFeatureCollection(GeoJSONFeatureCollection[LayerFeatureProperties]):
    meta: LayerQueryMeta
