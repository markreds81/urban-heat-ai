"""Contracts of the map collections API (several file-based map exports). No FastAPI import."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from .suhi import MapLayer

CollectionRole = Literal['main', 'exploratory']


class CollectionSummary(BaseModel):
    id: str
    title: str
    role: CollectionRole
    available: bool
    # Why the collection cannot be served (not configured, missing or modified files); None when available.
    detail: str | None


class DateValue(BaseModel):
    id: str
    label: str
    unit: str
    value: float | None
    # True when the sign is meaningful (shown with + or −).
    signed: bool


class CollectionDate(BaseModel):
    date: str
    observed_at: str
    # True when a Landsat observation exists for this date; False: model estimates only.
    landsat_observed: bool
    season: Literal['winter', 'spring', 'summer', 'autumn']
    cells: int
    layers: list[str]
    warnings: list[str]
    values: list[DateValue]


class CollectionIndex(BaseModel):
    id: str
    title: str
    role: CollectionRole
    description: str
    created_at: str
    value_scale: float
    layers: list[MapLayer]
    dates: list[CollectionDate]
    # Explanation shown next to a layer of each kind (observed, derived, model, explanation).
    kind_notes: dict[str, str]
    limits: list[str]
