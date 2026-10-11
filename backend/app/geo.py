"""Geographic scope parsing and SQL predicates. No FastAPI import.

A request has at most one geographic scope, chosen explicitly by its
parameters (never by precedence):

- neither ``bbox`` nor ``radius_km``: the entire network;
- ``bbox``: ``minLon,minLat,maxLon,maxLat`` in EPSG:4326 degrees, matching the
  frontend's AOI bounding box convention;
- ``radius_km``: stations within that geodesic distance (kilometres, border
  included) of the conventional centre of Arezzo, ``AREZZO_CENTER_LON_LAT``;
- both together: rejected.

Antimeridian: a box with ``minLon > maxLon`` (wrapping across +/-180) is
rejected rather than silently reinterpreted. The current dataset (Tuscany)
never needs one; a caller who does should issue two requests, one per side.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

from .errors import ValidationError

BoundingBox = tuple[float, float, float, float]

# Conventional centre of the "Around Arezzo" filter, agreed with the
# maintainer: [longitude, latitude] in EPSG:4326. It is a fixed reference,
# not the map view, the browser position or a municipality centroid. Mirrored
# by frontend/src/map/config.ts; responses echo it in `scope.circle`.
AREZZO_CENTER_LON_LAT: tuple[float, float] = (11.88068, 43.46276)

# Upper bound of `radius_km`. The filter is meant for the surroundings of one
# city; 1000 km already covers all of Italy, far beyond the current Tuscan
# dataset, while still rejecting absurd values (the Earth's half
# circumference is about 20,000 km, past which every station matches).
# Mirrored by frontend/src/api/meteoClient.ts (MAX_RADIUS_KM).
MAX_RADIUS_KM = 1000.0


@dataclass(frozen=True)
class SpatialScope:
    """The geographic scope of one request: at most one of `bbox` and
    `radius_km` is set (enforced by `parse_spatial_scope`)."""
    bbox: BoundingBox | None = None
    radius_km: float | None = None

    @property
    def mode(self) -> str:
        if self.bbox is not None:
            return 'bbox'
        if self.radius_km is not None:
            return 'circle'
        return 'none'


ENTIRE_NETWORK = SpatialScope()


def parse_bbox(raw: str) -> BoundingBox:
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


def validate_radius_km(radius_km: float) -> float:
    """A positive, finite radius in kilometres, at most `MAX_RADIUS_KM`."""
    if not math.isfinite(radius_km):
        raise ValidationError('radius_km must be a finite number (NaN/Infinity are not supported)')
    if not 0 < radius_km <= MAX_RADIUS_KM:
        raise ValidationError(f'radius_km must be greater than 0 and at most {MAX_RADIUS_KM:g}')
    return radius_km


def parse_spatial_scope(bbox: str | None, radius_km: float | None) -> SpatialScope:
    """The scope selected by a request's `bbox`/`radius_km` parameters."""
    if bbox is not None and radius_km is not None:
        raise ValidationError('bbox and radius_km are mutually exclusive: send at most one of them')
    if bbox is not None:
        return SpatialScope(bbox=parse_bbox(bbox))
    if radius_km is not None:
        return SpatialScope(radius_km=validate_radius_km(radius_km))
    return ENTIRE_NETWORK


def spatial_predicates(params: list, scope: SpatialScope, geom: str = 's.geom') -> list[str]:
    """SQL predicates on the EPSG:4326 point column `geom` for `scope`,
    appending their bound parameters to `params` in order.

    The circle is computed on the WGS84 spheroid (`geography`), in metres:
    never in degrees or Web Mercator units, and never approximated by its
    bounding box. `ST_DWithin` includes the border (distance <= radius)."""
    if scope.bbox is not None:
        params.extend(scope.bbox)
        return [f'{geom} && ST_MakeEnvelope(%s, %s, %s, %s, 4326)']
    if scope.radius_km is not None:
        params.extend([*AREZZO_CENTER_LON_LAT, scope.radius_km * 1000])
        return [f'ST_DWithin({geom}::geography, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography, %s)']
    return []
