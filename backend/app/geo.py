"""Bounding box parsing. No FastAPI import.

Bounding box query parameter format: ``minLon,minLat,maxLon,maxLat`` in
EPSG:4326 degrees, matching the frontend's AOI bounding box convention.

Antimeridian: a box with ``minLon > maxLon`` (wrapping across +/-180) is
rejected rather than silently reinterpreted. The current dataset (Tuscany)
never needs one; a caller who does should issue two requests, one per side.
"""
from __future__ import annotations

from .errors import ValidationError


def parse_bbox(raw: str) -> tuple[float, float, float, float]:
    parts = raw.split(',')
    if len(parts) != 4:
        raise ValidationError('bbox: expected minLon,minLat,maxLon,maxLat')
    try:
        min_lon, min_lat, max_lon, max_lat = (float(part) for part in parts)
    except ValueError as exc:
        raise ValidationError('bbox: expected 4 numeric values') from exc
    if not (-180 <= min_lon <= 180 and -180 <= max_lon <= 180):
        raise ValidationError('bbox: longitude out of EPSG:4326 range')
    if not (-90 <= min_lat <= 90 and -90 <= max_lat <= 90):
        raise ValidationError('bbox: latitude out of EPSG:4326 range')
    if min_lon >= max_lon:
        raise ValidationError(
            'bbox: minLon must be < maxLon; boxes crossing the antimeridian '
            'are not supported, issue two requests instead')
    if min_lat >= max_lat:
        raise ValidationError('bbox: minLat must be < maxLat')
    return min_lon, min_lat, max_lon, max_lat
