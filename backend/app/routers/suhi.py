"""HTTP layer for /api/v1/suhi/*: exported spatial-test layers, read-only, no database."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from ..dependencies import get_settings
from ..schemas.suhi import LayerKey, SuhiTestLayersOut
from ..services import suhi as services

router = APIRouter(prefix='/api/v1/suhi', tags=['suhi'])

_IMAGE_PATH = '/api/v1/suhi/test-layers/{layer}/image'


@router.get('/test-layers', response_model=SuhiTestLayersOut)
def test_layers(settings=Depends(get_settings)) -> SuhiTestLayersOut:
    """Metadata of the single-scene SUHI experiment's spatial-test layers (observed, predicted, error)."""
    return services.load_test_layers(settings.suhi_layers_dir, _IMAGE_PATH)


@router.get('/test-layers/{layer}/image', response_class=FileResponse)
def test_layer_image(layer: LayerKey, settings=Depends(get_settings)) -> FileResponse:
    """RGBA PNG in EPSG:3857, transparent outside test pixels; colour rendering only, not analytic values."""
    return FileResponse(services.layer_image(settings.suhi_layers_dir, layer), media_type='image/png',
                        headers={'Cache-Control': 'no-cache'})
