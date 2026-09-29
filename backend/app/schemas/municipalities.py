"""RFC 7946 display geometry and imported municipal attributes."""
from typing import Literal
from pydantic import BaseModel


class MunicipalityProperties(BaseModel):
    codcom: str
    display_name: str
    cadastral_code: str | None
    province_code: str | None
    province: str | None
    health_district: str | None
    health_authority: str | None
    source_part_count: int


class MultiPolygon(BaseModel):
    type: Literal['MultiPolygon']
    coordinates: list[list[list[tuple[float, float]]]]


class MunicipalityFeature(BaseModel):
    type: Literal['Feature']
    id: str
    geometry: MultiPolygon
    properties: MunicipalityProperties


class MunicipalityMetadata(BaseModel):
    source_table: str
    source_crs: str
    output_crs: str
    simplification_metres: int


class MunicipalityCollection(BaseModel):
    type: Literal['FeatureCollection']
    features: list[MunicipalityFeature]
    metadata: MunicipalityMetadata
