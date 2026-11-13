"""Read-only map collections API over file-based exports (see services/map_collections.py)."""
from fastapi import APIRouter, Depends, HTTPException

from ..config import Settings
from ..dependencies import get_settings
from ..schemas.maps import CollectionIndex, CollectionSummary
from ..schemas.suhi import MapGrid, MapLayerValues
from ..services import map_collections
from ..services.suhi_maps import MapsUnavailable

router = APIRouter(prefix='/api/v1/maps', tags=['maps'])


def _guard(call):
    try:
        return call()
    except MapsUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


# Plain `def` endpoints: file reads run in FastAPI's thread pool.
@router.get('', response_model=list[CollectionSummary])
def collections(settings: Settings = Depends(get_settings)):
    return map_collections.summaries(settings)


@router.get('/{collection_id}', response_model=CollectionIndex)
def collection_index(collection_id: str, settings: Settings = Depends(get_settings)):
    return _guard(lambda: map_collections.collection_index(settings, collection_id))


@router.get('/{collection_id}/grid', response_model=MapGrid)
def collection_grid(collection_id: str, settings: Settings = Depends(get_settings)):
    return _guard(lambda: map_collections.store(settings, collection_id).grid())


@router.get('/{collection_id}/{date}/{layer_id}', response_model=MapLayerValues)
def collection_layer(collection_id: str, date: str, layer_id: str, settings: Settings = Depends(get_settings)):
    return _guard(lambda: map_collections.store(settings, collection_id).layer(date, layer_id))
