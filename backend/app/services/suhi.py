"""Read-only access to the exported SUHI spatial-test layers.

Reads files written by ml/export_suhi_test_layers.py from one server-configured
directory; never runs ML, never reads the run's Parquet/Joblib, never accepts
a path from the client. File names are fixed here, not taken from metadata.
"""
from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError as PydanticValidationError

from ..errors import ArtifactError, NotFoundError
from ..schemas.suhi import DATA_KINDS, LAYER_KEYS, ExportMetadata, LayerKey, SuhiLayerOut, SuhiTestLayersOut

PNG_NAMES: dict[str, str] = {key: f'{key}_3857.png' for key in LAYER_KEYS}
_MISSING = ('SUHI test layers have not been exported. Run ml/export_suhi_test_layers.py '
            '(see ml/README.md) and check UHAI_SUHI_LAYERS_DIR.')


def load_test_layers(directory: Path, image_path: str) -> SuhiTestLayersOut:
    """`image_path` is a format string with `{layer}`, e.g. '/api/v1/suhi/test-layers/{layer}/image'."""
    metadata_file = directory / 'metadata.json'
    if not metadata_file.is_file():
        raise NotFoundError(_MISSING)
    try:
        metadata = ExportMetadata.model_validate(json.loads(metadata_file.read_text(encoding='utf-8')))
    except (OSError, ValueError, PydanticValidationError) as exc:
        # Pydantic errors would echo file contents; report only the class of problem.
        raise ArtifactError('SUHI layer metadata is unreadable or does not match the expected format.') from exc
    west, south, east, north = metadata.display.extent
    if not (west < east and south < north):
        raise ArtifactError('SUHI layer display extent is invalid.')
    layers = []
    for key in LAYER_KEYS:
        if key not in metadata.layers or key not in metadata.definitions:
            raise ArtifactError(f'SUHI layer export lacks the {key} layer.')
        if not (directory / PNG_NAMES[key]).is_file():
            raise ArtifactError(f'SUHI layer export is incomplete: the {key} image is missing.')
        layer = metadata.layers[key]
        layers.append(SuhiLayerOut(
            key=key, data_kind=DATA_KINDS[key], definition=metadata.definitions[key], unit=layer.unit,
            pixel_count=layer.pixel_count, statistics=layer.statistics, colour_scale=layer.colour_scale,
            # The content hash changes the URL whenever the export is regenerated.
            image_url=image_path.format(layer=key) + f'?v={layer.png_sha256[:16]}'))
    return SuhiTestLayersOut(created_at=metadata.created_at, experiment=metadata.experiment,
                             analytic_grid=metadata.analytic_grid, display=metadata.display,
                             parameters=metadata.parameters, layers=layers)


def layer_image(directory: Path, layer: LayerKey) -> Path:
    path = directory / PNG_NAMES[layer]
    if not path.is_file():
        raise NotFoundError(_MISSING)
    return path
