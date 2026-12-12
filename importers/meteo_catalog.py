"""Small, offline WMO Table B catalog boundary; no value conversion or inference."""

from dataclasses import dataclass
from datetime import date
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re

DEFAULT_CATALOG = Path(__file__).resolve().parent / 'catalogs' / 'wmo-bufr-table-b.json'


@dataclass(frozen=True)
class Unit:
    code: str
    name: str
    wmo_uri: str


@dataclass(frozen=True)
class Descriptor:
    code: str
    fxy: str
    name: str
    unit: Unit
    source: str


@dataclass(frozen=True)
class Catalog:
    descriptors: dict[str, Descriptor]
    sha256: str
    retrieved_on: str

    def require(self, code: str) -> Descriptor:
        try:
            return self.descriptors[code]
        except KeyError:
            raise ValueError(
                f'{code}: unsupported WMO descriptor; extend the verified catalog first'
            ) from None


def nonempty(value: object, label: str, maximum: int = 255) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError(f'catalog: invalid {label}')
    return value


def unique_object(pairs: list[tuple]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'catalog: duplicate key {key}')
        result[key] = value
    return result


def load_catalog(path: Path = DEFAULT_CATALOG) -> Catalog:
    raw = path.read_bytes()
    data = json.loads(raw, object_pairs_hook=unique_object)
    if data['schema_version'] != 1 or data['source'] != 'https://codes.wmo.int/bufr4/b':
        raise ValueError('catalog: unsupported schema or source')
    date.fromisoformat(data['retrieved_on'])
    units = {}
    uris = set()
    for code, item in data['units'].items():
        nonempty(code, 'unit code', 50)
        name = nonempty(item['name'], 'unit name')
        uri = nonempty(item['wmo_uri'], 'unit URI', 2048)
        if not re.fullmatch(r'https?://codes\.wmo\.int/common/unit/[^\s/?#]+', uri):
            raise ValueError(f'catalog: invalid WMO unit URI for {code}')
        if uri in uris:
            raise ValueError('catalog: one WMO unit URI must have one unit code')
        uris.add(uri)
        units[code] = Unit(code, name, uri)
    descriptors = {}
    for code, item in data['descriptors'].items():
        if (
            not re.fullmatch(r'B[0-9]{5}', code)
            or int(code[1:3]) > 63
            or int(code[3:]) > 255
        ):
            raise ValueError(f'catalog: invalid Table B descriptor {code}')
        if item['fxy'] != '0' + code[1:]:
            raise ValueError(f'catalog: FXY mismatch for {code}')
        source = f'https://codes.wmo.int/bufr4/b/{code[1:3]}/{code[3:]}'
        if item['source'] != source or item['unit'] not in units:
            raise ValueError(f'catalog: invalid source/unit for {code}')
        descriptors[code] = Descriptor(
            code,
            item['fxy'],
            nonempty(item['name'], 'descriptor name'),
            units[item['unit']],
            source,
        )
    if not descriptors:
        raise ValueError('catalog: no descriptors')
    return Catalog(descriptors, hashlib.sha256(raw).hexdigest(), data['retrieved_on'])


@lru_cache(maxsize=1)
def default_catalog() -> Catalog:
    return load_catalog()


def ensure_variables(conn, codes: list[str], catalog: Catalog) -> dict[str, int]:
    """Caller owns the transaction and table locks. Only requested codes are created."""
    counts = dict(units_inserted=0, variables_inserted=0, variables_updated=0)
    descriptors = [catalog.require(code) for code in sorted(set(codes))]
    for descriptor in descriptors:
        unit = descriptor.unit
        existing = conn.execute(
            '''SELECT v.pkid, v.name, v.fk_sir_unit, u.code
            FROM staging.sir_variable v LEFT JOIN staging.sir_unit u ON u.pkid=v.fk_sir_unit
            WHERE v.code=%s''',
            (descriptor.code,),
        ).fetchone()
        if existing and existing[2] is not None and existing[3] != unit.code:
            raise ValueError(
                f'{descriptor.code}: existing unit {existing[3]!r} conflicts with WMO {unit.code!r}; no conversion performed'
            )
        row = conn.execute(
            'SELECT pkid, wmo_uri FROM staging.sir_unit WHERE code=%s', (unit.code,)
        ).fetchone()
        if row:
            unit_id, uri = row
            if uri is not None and uri != unit.wmo_uri:
                raise ValueError(
                    f'{unit.code}: existing WMO unit URI conflicts with catalog'
                )
            if uri is None:
                conn.execute(
                    'UPDATE staging.sir_unit SET name=%s,wmo_uri=%s WHERE pkid=%s',
                    (unit.name, unit.wmo_uri, unit_id),
                )
        else:
            unit_id = conn.execute(
                '''INSERT INTO staging.sir_unit (code,name,wmo_uri)
                VALUES (%s,%s,%s) RETURNING pkid''',
                (unit.code, unit.name, unit.wmo_uri),
            ).fetchone()[0]
            counts['units_inserted'] += 1
        if existing:
            pkid, name, previous_unit_id, _ = existing
            if previous_unit_id is None or name is None:
                conn.execute(
                    '''UPDATE staging.sir_variable SET name=COALESCE(name,%s),fk_sir_unit=%s
                    WHERE pkid=%s''',
                    (descriptor.name, unit_id, pkid),
                )
                counts['variables_updated'] += 1
        else:
            conn.execute(
                '''INSERT INTO staging.sir_variable (code,name,fk_sir_unit)
                VALUES (%s,%s,%s)''',
                (descriptor.code, descriptor.name, unit_id),
            )
            counts['variables_inserted'] += 1
    return counts


def sync_existing_variables(conn, catalog: Catalog) -> dict:
    """Backfill existing metadata only, without reading or modifying observations."""
    with conn.transaction():
        conn.execute(
            'LOCK TABLE staging.sir_unit, staging.sir_variable IN SHARE ROW EXCLUSIVE MODE'
        )
        codes = [
            row[0] for row in conn.execute('SELECT code FROM staging.sir_variable')
        ]
        counts = ensure_variables(conn, codes, catalog)
    return dict(
        action='sync_existing_variables',
        catalog_sha256=catalog.sha256,
        catalog_retrieved_on=catalog.retrieved_on,
        **counts,
    )
