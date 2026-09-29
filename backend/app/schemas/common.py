"""Generic GeoJSON (RFC 7946) response shapes shared by every layer/collection.

Plain pydantic models, no FastAPI import: safe to reuse from a future non-web
module. Coordinates are always [longitude, latitude] in EPSG:4326; consumers
(e.g. an OpenLayers map using EPSG:3857) must reproject explicitly.
"""
from __future__ import annotations

from typing import Generic, Literal, TypeVar

from pydantic import BaseModel

PropsT = TypeVar('PropsT', bound=BaseModel)


class GeoJSONPoint(BaseModel):
    type: Literal['Point'] = 'Point'
    coordinates: tuple[float, float]


class GeoJSONFeature(BaseModel, Generic[PropsT]):
    type: Literal['Feature'] = 'Feature'
    geometry: GeoJSONPoint
    properties: PropsT


class GeoJSONFeatureCollection(BaseModel, Generic[PropsT]):
    type: Literal['FeatureCollection'] = 'FeatureCollection'
    features: list[GeoJSONFeature[PropsT]]


class PaginationMeta(BaseModel):
    limit: int
    offset: int
    returned: int
    has_more: bool
