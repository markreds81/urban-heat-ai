"""Response models for the meteo read API. Values keep their original WMO
units exactly as imported (see scripts/catalogs/README.md); this layer never
converts or relabels them.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel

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
    name: str
    elevation_m: Optional[float] = None


class StationFeatureCollection(GeoJSONFeatureCollection[StationProperties]):
    pagination: PaginationMeta


class ObservationContext(BaseModel):
    """Full MeteoHub measurement context: both vertical level pairs and the
    3-element ``timerange`` indicator. See database/init/30-meteo-context.sql.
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
    name: str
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


class AvailabilityOut(BaseModel):
    variable: VariableRef
    filters: AvailabilityFilters
    contexts: list[AvailabilityContextOut]


class LayerFeatureProperties(BaseModel):
    station_pkid: int
    station_name: str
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
