"""Read-only access to the SUHI maps exported by models/ab/export_maps.py.

Maps are files, not database tables: the export keeps model outputs outside
the operational database (see AGENTS.md). Every file is checked against the
export manifest (SHA-256) the first time it is read. Values are integer
hundredths of a degree Celsius on the fixed 100 m EPSG:32632 grid; `None`
means no value (no valid Landsat LST or an incomplete predictor).
"""
from __future__ import annotations

from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

from ..errors import NotFoundError

REPO_ROOT = Path(__file__).resolve().parents[3]
_DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


class MapsUnavailable(Exception):
    """The maps directory is not configured, missing or inconsistent."""


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


class MapStore:
    def __init__(self, directory: Path):
        self.directory = directory
        manifest_path = directory / 'manifest.json'
        if not manifest_path.is_file():
            raise MapsUnavailable(f'No SUHI map export found in {directory}')
        manifest = json.loads(manifest_path.read_text())
        if manifest.get('status') != 'complete':
            raise MapsUnavailable('The SUHI map export is incomplete')
        self._hashes: dict[str, str] = manifest['artifacts']
        self.index = self._read_json('index.json')
        self._dates = {d['date']: d for d in self.index['dates']}
        self._layers = {layer['id']: layer for layer in self.index['layers']}

    def _read_json(self, relative: str) -> dict:
        path = self.directory / relative
        expected = self._hashes.get(relative)
        if expected is None or not path.is_file() or _sha(path) != expected:
            raise MapsUnavailable(f'SUHI map file missing or modified: {relative}')
        return json.loads(path.read_text())

    def summary(self) -> dict:
        """Index without internal file paths."""
        dates = [{k: v for k, v in d.items() if k != 'file'} for d in self.index['dates']]
        return {**self.index, 'dates': dates}

    @lru_cache(maxsize=1)
    def grid(self) -> dict:
        return self._read_json('grid.json')

    @lru_cache(maxsize=8)
    def _date_payload(self, date: str) -> dict:
        return self._read_json(self._dates[date]['file'])

    def layer(self, date: str, layer_id: str) -> dict:
        if not _DATE.match(date) or date not in self._dates:
            raise NotFoundError(f'No SUHI map for date {date}')
        if layer_id not in self._layers:
            raise NotFoundError(f'Unknown SUHI map layer {layer_id}')
        payload = self._date_payload(date)
        if layer_id not in payload['layers']:
            raise NotFoundError(f'Layer {layer_id} is not available for {date}')
        return {'date': date, 'layer': self._layers[layer_id], 'scale': payload['scale'],
                'values': payload['layers'][layer_id]}


@lru_cache(maxsize=4)
def _store_for(directory: str) -> MapStore:
    return MapStore(Path(directory))


def get_store(configured: str | None) -> MapStore:
    if not configured:
        raise MapsUnavailable('UHAI_SUHI_MAPS_DIR is not configured')
    path = Path(configured)
    if not path.is_absolute():
        path = REPO_ROOT / path
    return _store_for(str(path.resolve()))
