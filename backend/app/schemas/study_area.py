"""Study area outline (RFC 7946, EPSG:4326) with the provenance of its source layer."""
from typing import Literal

from pydantic import BaseModel


class StudyAreaProperties(BaseModel):
    display_name: str
    municipality_code: str | None


class MultiPolygon(BaseModel):
    type: Literal['MultiPolygon']
    coordinates: list[list[list[tuple[float, float]]]]


class StudyAreaFeature(BaseModel):
    type: Literal['Feature']
    id: str
    geometry: MultiPolygon
    properties: StudyAreaProperties


class StudyAreaMetadata(BaseModel):
    source_layer: str
    source_sha256: str
    source_crs: str
    output_crs: str
    simplification_metres: int


class StudyAreaCollection(BaseModel):
    type: Literal['FeatureCollection']
    features: list[StudyAreaFeature]
    metadata: StudyAreaMetadata
