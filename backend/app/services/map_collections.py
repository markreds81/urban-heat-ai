"""Map collections: several file-based map exports served through one contract.

* ``lst-sentinel3`` (main): LST and SUHI estimated by model M1 of Hypothesis 2, written by
  models/lst_fusion/export_lst_maps.py in the collection format.
* ``suhi-ab`` (exploratory): the A + B maps of the 33 Landsat dates, written by models/ab/export_maps.py
  in its original format and adapted here, so that export stays unchanged.

Files are read through ``suhi_maps.MapStore``: every file is checked against its export manifest (SHA-256).
Nothing is read from or written to the database.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..config import Settings
from ..errors import NotFoundError
from .suhi_maps import MapStore, MapsUnavailable, get_store

_SEASONS = {12: 'winter', 1: 'winter', 2: 'winter', 3: 'spring', 4: 'spring', 5: 'spring',
            6: 'summer', 7: 'summer', 8: 'summer', 9: 'autumn', 10: 'autumn', 11: 'autumn'}


@dataclass(frozen=True)
class CollectionSpec:
    id: str
    title: str
    role: str
    setting: str  # Settings attribute holding the export directory
    legacy_suhi_ab: bool


COLLECTIONS = [
    CollectionSpec('lst-sentinel3', 'Estimated from Sentinel-3 (main model M1)', 'main', 'lst_maps_dir', False),
    CollectionSpec('suhi-ab', 'Landsat dates: A + B analysis (exploratory)', 'exploratory', 'suhi_maps_dir', True),
]
_BY_ID = {c.id: c for c in COLLECTIONS}

_LEGACY_NOTES = {
    'observed': 'Satellite observation (Landsat, daytime overpass).',
    'derived': 'Computed from Landsat observations; no model involved.',
    'model': 'Model output: this date was held out of training (the same places on other dates were not).',
    'explanation': ('SHAP contribution of this feature group to the predicted anomaly A. '
                    'Associations, not causal effects.'),
}
_LEGACY_VALUES = [
    ('municipal_median', 'Municipal median LST', False),
    ('rural_temperature', 'Rural reference LST', False),
    ('b_observed', 'Scene intensity B (observed)', True),
    ('b_predicted', 'Scene intensity B (model)', True),
    ('urban_suhi_observed', 'Urban-polygon SUHI (observed)', True),
    ('a_mae', 'Error of model A on this date (MAE)', False),
]


def spec(collection_id: str) -> CollectionSpec:
    if collection_id not in _BY_ID:
        raise NotFoundError(f'Unknown map collection {collection_id}')
    return _BY_ID[collection_id]


def store(settings: Settings, collection_id: str) -> MapStore:
    """Verified store of a collection; raises MapsUnavailable when it cannot be served."""
    c = spec(collection_id)
    configured = getattr(settings, c.setting)
    if not configured:
        raise MapsUnavailable(f'Map collection {collection_id} is not configured')
    return get_store(configured)


def summaries(settings: Settings) -> list[dict]:
    out = []
    for c in COLLECTIONS:
        try:
            store(settings, c.id)
            out.append(dict(id=c.id, title=c.title, role=c.role, available=True, detail=None))
        except MapsUnavailable as exc:
            out.append(dict(id=c.id, title=c.title, role=c.role, available=False, detail=str(exc)))
    return out


def _legacy_index(c: CollectionSpec, index: dict) -> dict:
    dates = []
    for d in index['dates']:
        dates.append(dict(
            date=d['date'], observed_at=d['observed_at'], landsat_observed=True,
            season=_SEASONS[int(d['date'][5:7])], cells=d['cells'], layers=d['layers'], warnings=[],
            values=[dict(id=key, label=label, unit='°C', value=d.get(key), signed=signed)
                    for key, label, signed in _LEGACY_VALUES]))
    return dict(
        id=c.id, title=c.title, role=c.role,
        description=(f"{index['target']}. Model maps: {index['model_maps']} Scene intensity B: {index['b_model']}. "
                     f"Rural reference: {index['rural_reference']}."),
        created_at=index['created_at'], value_scale=index['value_scale'], layers=index['layers'], dates=dates,
        kind_notes=_LEGACY_NOTES, limits=index['limits'])


def collection_index(settings: Settings, collection_id: str) -> dict:
    c = spec(collection_id)
    summary = store(settings, collection_id).summary()
    if c.legacy_suhi_ab:
        return _legacy_index(c, summary)
    if summary.get('collection') != c.id:
        raise MapsUnavailable(f'The export configured for {c.id} is a different collection')
    return dict(id=c.id, title=summary['title'], role=summary['role'], description=summary['description'],
                created_at=summary['created_at'], value_scale=summary['value_scale'], layers=summary['layers'],
                dates=summary['dates'], kind_notes=summary['kind_notes'], limits=summary['limits'])
