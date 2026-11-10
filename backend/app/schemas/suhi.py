"""SUHI map contracts (component A, B, SUHI and SHAP layers). No FastAPI import."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class MapLayer(BaseModel):
    id: str
    label: str
    # observed: satellite measurement; derived: computed from observations;
    # model: prediction; explanation: SHAP contribution to the prediction.
    kind: Literal['observed', 'derived', 'model', 'explanation']
    palette: Literal['diverging', 'sequential']
    description: str
    unit: str
    range: tuple[float, float]


class MapDate(BaseModel):
    date: str
    observed_at: str
    landsat_extraction_id: int
    cells: int
    municipal_median: float
    rural_temperature: float | None
    b_observed: float | None
    b_predicted: float | None
    urban_suhi_observed: float | None
    a_mae: float
    layers: list[str]


class MapsIndex(BaseModel):
    version: str
    created_at: str
    target: str
    rural_reference: str
    model_maps: str
    b_model: str
    value_scale: float
    layers: list[MapLayer]
    dates: list[MapDate]
    limits: list[str]


class MapGrid(BaseModel):
    srid: Literal[32632]
    cell_size: float
    bounds: tuple[float, float, float, float]
    shape: tuple[int, int]
    row_origin: Literal['north']
    iy: list[int]
    ix: list[int]
    cell_row: list[int]
    cell_col: list[int]


class MapLayerValues(BaseModel):
    date: str
    layer: MapLayer
    scale: float
    # One entry per grid cell (MapGrid order); None = no value.
    values: list[int | None]
