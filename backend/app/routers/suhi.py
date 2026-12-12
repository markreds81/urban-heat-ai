"""Read-only SUHI map API over the files exported by models/ab/export_maps.py."""
from fastapi import APIRouter, Depends, HTTPException

from ..config import Settings
from ..dependencies import get_settings
from ..schemas.suhi import MapGrid, MapLayerValues, MapsIndex
from ..services.suhi_maps import MapStore, MapsUnavailable, get_store

router = APIRouter(prefix='/api/v1/suhi/maps', tags=['suhi'])


def store(settings: Settings = Depends(get_settings)) -> MapStore:
    try:
        return get_store(settings.suhi_maps_dir)
    except MapsUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


def _guard(call):
    try:
        return call()
    except MapsUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


# Plain `def` endpoints: file reads run in FastAPI's thread pool.
@router.get('', response_model=MapsIndex)
def maps_index(maps: MapStore = Depends(store)):
    return maps.summary()


@router.get('/grid', response_model=MapGrid)
def maps_grid(maps: MapStore = Depends(store)):
    return _guard(maps.grid)


@router.get('/{date}/{layer_id}', response_model=MapLayerValues)
def map_layer(date: str, layer_id: str, maps: MapStore = Depends(store)):
    return _guard(lambda: maps.layer(date, layer_id))
