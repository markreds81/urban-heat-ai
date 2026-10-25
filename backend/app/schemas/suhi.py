"""SUHI spatial-test layer contract. Plain pydantic models, no FastAPI import.

`ExportMetadata` validates the subset of ml/export_suhi_test_layers.py's
metadata.json this API relies on (extra keys are ignored); `SuhiTestLayersOut`
is the response, which never carries local file paths.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

LayerKey = Literal['observed', 'predicted', 'error']
LAYER_KEYS: tuple[LayerKey, ...] = ('observed', 'predicted', 'error')
DataKind = Literal['derived_observation', 'model_output', 'model_error']
DATA_KINDS: dict[str, DataKind] = {
    'observed': 'derived_observation', 'predicted': 'model_output', 'error': 'model_error'}


class Metrics(BaseModel):
    mae: float
    rmse: float
    r2: float


class Statistics(BaseModel):
    min: float
    max: float
    mean: float


class ColourScale(BaseModel):
    kind: Literal['sequential', 'diverging']
    stops: list[str] = Field(min_length=2)
    min: float
    max: float
    percentile: float
    saturated_below: int
    saturated_above: int


class Experiment(BaseModel):
    run: str
    scene_product_id: str
    scene_date: str
    acquired_at: str
    model: str
    split: str
    rural_reference: float
    rural_reference_unit: str
    test_pixel_count: int
    metrics_spatial_test: dict[str, Metrics]
    limitations: list[str]


class AnalyticGrid(BaseModel):
    crs: str
    shape: tuple[int, int]
    bounds: tuple[float, float, float, float]
    bounds_epsg4326: tuple[float, float, float, float]


class Display(BaseModel):
    crs: Literal['EPSG:3857']
    extent: tuple[float, float, float, float]
    width: int
    height: int
    resampling: str


class ExportLayer(BaseModel):
    png_sha256: str
    unit: str
    pixel_count: int
    statistics: Statistics
    colour_scale: ColourScale


class Parameters(BaseModel):
    saturation_percentile: float
    colour_limits: str


class ExportMetadata(BaseModel):
    schema_version: Literal[1]
    status: Literal['completed']
    created_at: str
    experiment: Experiment
    definitions: dict[LayerKey, str]
    analytic_grid: AnalyticGrid
    display: Display
    layers: dict[LayerKey, ExportLayer]
    parameters: Parameters


class SuhiLayerOut(BaseModel):
    key: LayerKey
    data_kind: DataKind
    definition: str
    unit: str
    pixel_count: int
    statistics: Statistics
    colour_scale: ColourScale
    image_url: str


class SuhiTestLayersOut(BaseModel):
    created_at: str
    experiment: Experiment
    analytic_grid: AnalyticGrid
    display: Display
    parameters: Parameters
    layers: list[SuhiLayerOut]
