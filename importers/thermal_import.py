"""Shared streaming engine for delivered Landsat and SLSTR tables, not ML."""

from __future__ import annotations

import argparse
from collections import Counter
import csv
import gzip
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import sys

from import_sentinel2 import HashReader, ROOT, digest, finite, load_env, stamp

VERSION = '1.1.0'
# Verified projected CRSs (metres): Landsat path 191 scenes arrive in UTM 33N.
LS_CRS = {'EPSG:32632': 32632, 'EPSG:32633': 32633}
LS_BITS = [
    ('fill', 0, 1),
    ('dilated_cloud', 1, 1),
    ('cirrus', 2, 1),
    ('cloud', 3, 1),
    ('cloud_shadow', 4, 1),
    ('snow', 5, 1),
    ('clear', 6, 1),
    ('water', 7, 1),
    ('cloud_confidence', 8, 2),
    ('cloud_shadow_confidence', 10, 2),
    ('snow_confidence', 12, 2),
    ('cirrus_confidence', 14, 2),
]
S3_FLAGS = {
    'coastline': 1,
    'ocean': 2,
    'tidal': 4,
    'land': 8,
    'inland_water': 16,
    'unfilled': 32,
    'cosmetic': 256,
    'duplicate': 512,
    'day': 1024,
    'twilight': 2048,
    'sun_glint': 4096,
    'snow': 8192,
    'summary_cloud': 16384,
    'summary_pointing': 32768,
}
LS_HEADER = [
    'observation_id',
    'item_id',
    'time_utc',
    'crs',
    'resolution_m',
    'row',
    'col',
    'x',
    'y',
    'longitude',
    'latitude',
    'ST_B10_dn',
    'LST_K',
    'LST_C',
    'ST_QA_dn',
    'LST_uncertainty_K',
    'QA_PIXEL',
] + ['qa_' + k for k, _, _ in LS_BITS]
S3_HEADER = [
    'observation_id',
    'item_id',
    'time_utc',
    'row_time_utc',
    'row',
    'col',
    'longitude',
    'latitude',
    'LST_dn',
    'LST_K',
    'LST_C',
    'LST_uncertainty_dn',
    'LST_uncertainty_K',
    'confidence_in',
] + ['flag_' + k for k in S3_FLAGS]


def integer(value, label, lo=0, hi=2147483647):
    if isinstance(value, bool) or not re.fullmatch(r'[+-]?[0-9]+', str(value)):
        raise ValueError(f'{label}: expected an integer')
    result = int(value)
    if not lo <= result <= hi:
        raise ValueError(f'{label}: outside supported range')
    return result


def delivery_stem(path):
    """'x.csv' and 'x.csv.gz' share the stem 'x' and the sidecar 'x_metadati.json'."""
    name = path.name.removesuffix('.gz')
    if not name.endswith('.csv'):
        raise ValueError('expected a .csv or .csv.gz input')
    return name.removesuffix('.csv')


PRODUCT_MARKER = {'landsat': 'qa_bitfields', 'sentinel3': 'confidence_flags'}


def discover(path, kind):
    """A directory yields its CSV/CSV.gz deliveries; gzip wins over a plain sibling.

    Deliveries whose sidecar declares another product are skipped, so a folder
    holding both Landsat and SLSTR deliveries can be passed to either CLI.
    """
    path = Path(path)
    if not path.is_dir():
        return [path]
    chosen = {}
    for p in sorted([*path.glob('*.csv'), *path.glob('*.csv.gz')]):
        stem = delivery_stem(p)
        if stem not in chosen or p.suffix == '.gz':
            chosen[stem] = p
    selected = []
    for stem in sorted(chosen):
        meta = chosen[stem].with_name(stem + '_metadati.json')
        if meta.is_file():
            product = json.loads(meta.read_text(encoding='utf-8')).get('product', {})
            if PRODUCT_MARKER[kind] not in product and any(
                v in product for v in PRODUCT_MARKER.values()
            ):
                continue
        selected.append(chosen[stem])
    return selected


def slstr_encodings(p):
    """Flat encodings (one baseline) or {'per': 'processing_baseline', 'valori': {...}}."""
    e = p['encodings']
    if 'per' not in e:
        return {None: e}
    if (
        e['per'] != 'processing_baseline'
        or not isinstance(e['valori'], dict)
        or not e['valori']
    ):
        raise ValueError('unsupported SLSTR encoding selector')
    return dict(e['valori'])


def encoding_for(job, a):
    e = job['encodings']
    return e[None] if None in e else e[a['processing_baseline']]


def prepare(path, kind, metadata=None, checksum_file=None):
    path = Path(path)
    meta = (
        Path(metadata)
        if metadata
        else path.with_name(delivery_stem(path) + '_metadati.json')
    )
    m = json.loads(meta.read_text(encoding='utf-8'))
    p = m['product']
    if not isinstance(m, dict) or not isinstance(p, dict):
        raise ValueError('invalid metadata object')
    start = stamp(m['period']['start'])
    end = stamp(m['period']['end'])
    if start > end:
        raise ValueError('invalid period')
    if not m['acquisitions']:
        raise ValueError('empty acquisition catalog')
    for key, unit in [
        ('LST_K/LST_uncertainty_K', 'kelvin'),
        ('LST_C', 'gradi Celsius'),
        ('longitude/latitude', 'gradi WGS84'),
    ]:
        if p['units'].get(key) != unit:
            raise ValueError(f'unsupported unit: {key}')
    if kind == 'landsat':
        if p['resolution_m'] != 30 or p['sensor_resolution_m'].get('ST_B10') != 100:
            raise ValueError('expected 30 m Landsat grid with 100 m thermal sampling')
        if (
            p['pixel_convention'] != 'center'
            or p['boundary_rule'] != 'pixel center inside municipality'
        ):
            raise ValueError('unsupported Landsat boundary convention')
        if p['qa_bitfields'] != [
            dict(name=k, offset=o, length=l) for k, o, l in LS_BITS
        ]:
            raise ValueError('unsupported QA bit definition')
        for key, expected in [
            ('ST_B10', (0.00341802, 149.0, 0.0)),
            ('ST_QA', (0.01, 0.0, -9999.0)),
        ]:
            c = p['calibration'][key]
            if tuple(c.get(k) for k in ('scale', 'offset', 'nodata')) != expected:
                raise ValueError(f'unsupported {key} encoding')
        encodings = {}
    elif kind == 'sentinel3':
        if p['nominal_resolution_m'] != 1000 or p['confidence_flags'] != S3_FLAGS:
            raise ValueError('unsupported SLSTR sampling or flags')
        if (
            p['boundary_rule']
            != 'centro del pixel dichiarato dal prodotto dentro il comune'
        ):
            raise ValueError('unsupported SLSTR boundary convention')
        encodings = slstr_encodings(p)
        for baseline, enc in encodings.items():
            for key, expected in [
                ('LST', (0.002, 290.0, -32768)),
                ('LST_uncertainty', (0.002, 0.0, -32768)),
            ]:
                c = enc[key]
                if (
                    c['data_type'] != 'int16'
                    or tuple(c.get(k) for k in ('scale', 'offset', 'nodata'))
                    != expected
                ):
                    raise ValueError(f'{baseline}: unsupported {key} encoding')
            for axis in ['longitude_in', 'latitude_in']:
                c = enc[axis]
                if c['scale'] != 1e-6 or c['offset'] != 0 or c['nodata'] != -2147483648:
                    raise ValueError(f'{baseline}: unsupported geolocation encoding')
            # Baseline 004 declares no confidence nodata; raw codes are preserved either way.
            if enc['confidence_in'] not in (
                {'data_type': 'uint16', 'nodata': 32},
                {'data_type': 'uint16'},
            ):
                raise ValueError(f'{baseline}: unsupported confidence encoding')
    else:
        raise ValueError('unknown product kind')
    superseded = {
        s['item_id']
        for source in m.get('sources', [])
        for s in source.get('superseded_processing', [])
    }
    acquisitions = {}
    grids = {}
    for a in m['acquisitions']:
        item = a['item_id']
        if item in acquisitions:
            raise ValueError('duplicate metadata acquisition')
        if item in superseded:
            raise ValueError(f'{item}: acquisition is declared superseded')
        if not start <= stamp(a['time_utc']) <= end:
            raise ValueError('acquisition outside requested period')
        integer(a['rows'], 'rows')
        integer(a['rows_with_lst'], 'rows_with_lst')
        if a['rows_with_lst'] > a['rows']:
            raise ValueError('invalid LST counts')
        if kind == 'landsat':
            match = re.fullmatch(r'LC0([89])_L2SP_\d{6}_\d{8}_02_T[12]', item)
            if not match or a['platform'] != 'landsat-' + match[1]:
                raise ValueError('unsupported Landsat product/platform')
            if a['crs'] not in LS_CRS:
                raise ValueError('currently supports Landsat EPSG:32632/32633 only')
            t = a['transform']
            if len(t) != 6 or [t[0], t[1], t[3], t[4]] != [30, 0, 0, -30]:
                raise ValueError('unsupported Landsat affine transform')
            for value in t:
                finite(value, 'affine transform')
            integer(a['source_row_offset'], 'source_row_offset')
            integer(a['source_col_offset'], 'source_col_offset')
            shape = a['shape']
            g = dict(
                srid=LS_CRS[a['crs']],
                resolution_x=30,
                resolution_y=30,
                origin_x=float(t[2] - 30 * a['source_col_offset']),
                origin_y=float(t[5] + 30 * a['source_row_offset']),
                rotation_x=0,
                rotation_y=0,
            )
            grids[item] = g
            for k in ('rows_qa_clear', 'rows_fill'):
                integer(a[k], k)
        else:
            if not item.startswith(('S3A_SL_2_LST_', 'S3B_SL_2_LST_')):
                raise ValueError('unsupported SLSTR item')
            # Providers spell the platform 'Sentinel-3A' or 'sentinel-3a'.
            if a['platform'].lower() != 'sentinel-3' + item[2].lower() or not a[
                'product_name'
            ].startswith(item[:3] + '_SL_2_LST_'):
                raise ValueError('platform/product mismatch')
            if not stamp(a['start_utc']) <= stamp(a['time_utc']) <= stamp(a['end_utc']):
                raise ValueError('invalid granule midpoint')
            if None not in encodings and a['processing_baseline'] not in encodings:
                raise ValueError(f'{item}: no encoding for processing baseline')
            # Swath height varies by granule (1200-1203 rows); older deliveries declare one product shape.
            shape = a.get('swath_shape', p.get('swath_shape'))
            if shape is None:
                raise ValueError(f'{item}: missing swath shape')
            a = dict(a, swath_shape=shape)
            for k in ('rows_day', 'rows_cosmetic', 'rows_summary_cloud'):
                integer(a[k], k)
        if (
            len(shape) != 2
            or any(integer(n, 'shape', 1) > 200000000 for n in shape)
            or shape[0] * shape[1] > 200000000
        ):
            raise ValueError('unsupported sampling dimensions')
        if a['rows'] > shape[0] * shape[1]:
            raise ValueError('too many rows for sampling dimensions')
        acquisitions[item] = a
    checksum = (
        Path(checksum_file) if checksum_file else path.parent / 'impronte_sha256.txt'
    )
    sha = digest(path)
    published = None
    if checksum_file and not checksum.exists():
        raise ValueError('specified checksum file not found')
    if checksum.exists():
        for line in checksum.read_text().splitlines():
            match = re.fullmatch(r'([0-9a-fA-F]{64})\s+\*?(.+)', line.strip())
            if match and Path(match[2]).name == path.name:
                if published is not None:
                    raise ValueError('duplicate published checksum')
                published = match[1].lower()
        if published is None:
            raise ValueError('CSV missing from published checksums')
        if published != sha:
            raise ValueError('published checksum mismatch')
    warnings = []
    if published is None:
        warnings.append(
            'Provider checksum not supplied; SHA-256 is a local integrity baseline only.'
        )
    if not (path.parent / 'confine_comune.geojson').exists():
        warnings.append(
            'Referenced boundary GeoJSON not supplied; municipal inclusion not independently verified.'
        )
    if kind == 'landsat':
        warnings.append(
            'QA_RADSAT, ST_EMIS and ST_CDIST are not delivered; no values are inferred.'
        )
    else:
        warnings.append(
            'Native footprints/view angles and exact pixel sensing times are not exported; no 1 km square grid is fabricated.'
        )
    return dict(
        path=path,
        metadata=m,
        acquisitions=acquisitions,
        grids=grids,
        encodings=encodings,
        kind=kind,
        sha256=sha,
        file_bytes=path.stat().st_size,
        published_checksum=published,
        warnings=warnings,
    )


def decoded(dn, encoding, label, extra_missing=()):
    if dn is None or dn == encoding['nodata'] or dn in extra_missing:
        return None
    return dn * encoding['scale'] + encoding['offset']


def checked_value(value, expected, label):
    if value == '':
        if expected is not None:
            raise ValueError(f'{label}: missing calibrated value')
        return None
    result = finite(value, label)
    if expected is None or abs(result - expected) > 1e-7:
        raise ValueError(f'{label}: calibration mismatch')
    return result


def parse_row(r, job):
    if None in r or any(v is None for v in r.values()):
        raise ValueError('wrong CSV field count')
    if r['item_id'] not in job['acquisitions']:
        raise ValueError('undeclared acquisition')
    a = job['acquisitions'][r['item_id']]
    p = job['metadata']['product']
    kind = job['kind']
    if r['time_utc'] != a['time_utc']:
        raise ValueError('acquisition timestamp mismatch')
    if not re.fullmatch('[0-9a-f]{64}', r['observation_id']):
        raise ValueError('invalid observation_id')
    row = integer(r['row'], 'row')
    col = integer(r['col'], 'col')
    lon = finite(r['longitude'], 'longitude')
    lat = finite(r['latitude'], 'latitude')
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError('invalid WGS84 centre')
    if kind == 'landsat':
        rr = row - a['source_row_offset']
        cc = col - a['source_col_offset']
        shape = a['shape']
        if not (0 <= rr < shape[0] and 0 <= cc < shape[1]):
            raise ValueError('pixel outside crop')
        if r['crs'] != a['crs'] or integer(r['resolution_m'], 'resolution_m') != 30:
            raise ValueError('grid mismatch')
        t = a['transform']
        if (
            abs(finite(r['x'], 'x') - (t[2] + (cc + 0.5) * 30)) > 0.001
            or abs(finite(r['y'], 'y') - (t[5] - (rr + 0.5) * 30)) > 0.001
        ):
            raise ValueError('pixel centre mismatch')
        dn = (
            integer(r['ST_B10_dn'], 'ST_B10_dn', -9999, 65535)
            if r['ST_B10_dn'] != ''
            else None
        )
        uq = (
            integer(r['ST_QA_dn'], 'ST_QA_dn', -9999, 65535)
            if r['ST_QA_dn'] != ''
            else None
        )
        if dn is not None and dn < 0 and dn != -9999:
            raise ValueError('invalid ST_B10 DN')
        if uq is not None and uq < 0 and uq != -9999:
            raise ValueError('invalid ST_QA DN')
        expected = decoded(dn, p['calibration']['ST_B10'], 'ST_B10', (-9999,))
        uncertainty = decoded(uq, p['calibration']['ST_QA'], 'ST_QA')
        qa = integer(r['QA_PIXEL'], 'QA_PIXEL', 0, 65535)
        stats = {'rows_qa_clear': (qa >> 6) & 1, 'rows_fill': qa & 1}
        for k, o, l in LS_BITS:
            if integer(r['qa_' + k], k, 0, (1 << l) - 1) != (
                (qa >> o) & ((1 << l) - 1)
            ):
                raise ValueError(f'QA bit mismatch: {k}')
        tail = [qa]
        values = [dn, uq]
    else:
        rr = row
        cc = col
        shape = a['swath_shape']
        enc = encoding_for(job, a)
        if not (row < shape[0] and col < shape[1]):
            raise ValueError('pixel outside granule shape')
        dn = (
            integer(r['LST_dn'], 'LST_dn', -32768, 32767) if r['LST_dn'] != '' else None
        )
        uq = (
            integer(r['LST_uncertainty_dn'], 'LST_uncertainty_dn', -32768, 32767)
            if r['LST_uncertainty_dn'] != ''
            else None
        )
        expected = decoded(dn, enc['LST'], 'LST')
        uncertainty = decoded(uq, enc['LST_uncertainty'], 'LST_uncertainty')
        qa = integer(r['confidence_in'], 'confidence_in', 0, 65535)
        for k, mask in S3_FLAGS.items():
            if integer(r['flag_' + k], k, 0, 1) != int(bool(qa & mask)):
                raise ValueError(f'confidence bit mismatch: {k}')
        # 32 is both a documented missing code and the unfilled bit. Preserve raw
        # confidence codes (including 40 = land + unfilled), never discard them.
        stats = {
            'rows_day': int(bool(qa & 1024)),
            'rows_cosmetic': int(bool(qa & 256)),
            'rows_summary_cloud': int(bool(qa & 16384)),
            'rows_unfilled': int(bool(qa & 32)),
            'rows_duplicate_flag': int(bool(qa & 512)),
        }
        tail = [qa]
        values = [stamp(r['row_time_utc']), f'SRID=4326;POINT({lon} {lat})', dn, uq]
    checked_value(r['LST_K'], expected, 'LST_K')
    celsius = checked_value(
        r['LST_C'], None if expected is None else expected - 273.15, 'LST_C'
    )
    unc = checked_value(r['LST_uncertainty_K'], uncertainty, 'LST_uncertainty_K')
    if unc is not None and unc < 0:
        raise ValueError('negative uncertainty')
    stats.update(rows=1, rows_with_lst=int(celsius is not None))
    return (
        r['item_id'],
        row,
        col,
        rr * shape[1] + cc,
        tuple(values + [celsius, unc] + tail),
        stats,
    )


def stream(job, batch_size, consume=None):
    counts = {item: Counter() for item in job['acquisitions']}
    ids = {}
    seen = {}
    batch = []
    # Landsat crops are dense: one bit per crop cell. SLSTR granules hold a few
    # hundred rows in ~1.8M swath cells, and a file has >1000 granules: a sparse
    # set avoids allocating hundreds of MB of mostly empty bitmaps.
    for item, a in job['acquisitions'].items():
        seen[item] = (
            bytearray((a['shape'][0] * a['shape'][1] + 7) // 8)
            if job['kind'] == 'landsat'
            else set()
        )
    with job['path'].open('rb') as raw:
        hashing = HashReader(raw)
        buffered = io.BufferedReader(hashing)
        # The hash covers delivered bytes (the gzip itself, when compressed).
        content = (
            gzip.GzipFile(fileobj=buffered) if job['path'].suffix == '.gz' else buffered
        )
        with io.TextIOWrapper(content, encoding='utf-8', newline='') as text:
            reader = csv.DictReader(text)
            if reader.fieldnames != (
                LS_HEADER if job['kind'] == 'landsat' else S3_HEADER
            ):
                raise ValueError('unexpected CSV schema/order')
            for line, r in enumerate(reader, 2):
                try:
                    item, row, col, position, payload, stats = parse_row(r, job)
                    if item in ids and ids[item] != r['observation_id']:
                        raise ValueError('observation_id changes within acquisition')
                    ids[item] = r['observation_id']
                    cells = seen[item]
                    if isinstance(cells, set):
                        if position in cells:
                            raise ValueError('duplicate acquisition/row/col')
                        cells.add(position)
                    else:
                        byte, bit = divmod(position, 8)
                        if cells[byte] & (1 << bit):
                            raise ValueError('duplicate acquisition/row/col')
                        cells[byte] |= 1 << bit
                    counts[item].update(stats)
                    batch.append((item, row, col, payload))
                    if len(batch) >= batch_size:
                        if consume:
                            consume(batch)
                        batch = []
                except (ValueError, KeyError, TypeError) as exc:
                    raise ValueError(f'{job["path"]}:{line}: {exc}') from exc
            if batch and consume:
                consume(batch)
        if (
            hashing.digest.hexdigest() != job['sha256']
            or hashing.count != job['file_bytes']
        ):
            raise ValueError('file changed since integrity preflight')
    for item, a in job['acquisitions'].items():
        for key in (
            'rows',
            'rows_with_lst',
            'rows_qa_clear',
            'rows_fill',
            'rows_day',
            'rows_cosmetic',
            'rows_summary_cloud',
        ):
            if key in a and counts[item][key] != a[key]:
                raise ValueError(f'{item}: metadata counter mismatch: {key}')
    return dict(
        rows=sum(c['rows'] for c in counts.values()),
        acquisitions=len(counts),
        counters={k: dict(v) for k, v in counts.items()},
        observation_ids=ids,
        warnings=job['warnings'],
    )


def register(conn, job, provider, collection):
    from psycopg.types.json import Jsonb

    mapping = {}
    for item, a in job['acquisitions'].items():
        code = 'LANDSAT_' + item[3] if job['kind'] == 'landsat' else item[:3]
        platform = conn.execute(
            'SELECT pkid FROM uhai.satellite_platform WHERE code=%s', (code,)
        ).fetchone()
        if platform is None:
            raise ValueError('platform catalog missing')
        product_id = a.get('product_name', item)
        # Crop extent and QA counts belong to an extraction, not product identity.
        stable_keys = (
            'platform',
            'product_name',
            'processing_baseline',
            'orbit_state',
            'start_utc',
            'end_utc',
            'collection_category',
            'wrs_path_row',
            'cloud_cover_scene_percent',
            'crs',
        )
        source_meta = {'provider_acquisition': {k: a[k] for k in stable_keys if k in a}}
        conn.execute(
            '''INSERT INTO uhai.satellite_acquisition(fk_satellite_platform,source_collection,product_id,
            provider_item_id,observed_at,processing_level,processing_baseline,source_metadata)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(source_collection,product_id) DO NOTHING''',
            (
                platform[0],
                collection,
                product_id,
                item,
                stamp(a['time_utc']),
                'L2SP' if job['kind'] == 'landsat' else 'L2_LST',
                a.get('processing_baseline'),
                Jsonb(source_meta),
            ),
        )
        stored = conn.execute(
            '''SELECT pkid,fk_satellite_platform,provider_item_id,observed_at,source_metadata
            FROM uhai.satellite_acquisition WHERE source_collection=%s AND product_id=%s''',
            (collection, product_id),
        ).fetchone()
        if stored[1:] != (platform[0], item, stamp(a['time_utc']), source_meta):
            raise ValueError('existing acquisition metadata conflict')
        grid = None
        if job['kind'] == 'landsat':
            g = job['grids'][item]
            fp = hashlib.sha256(
                json.dumps(g, sort_keys=True, separators=(',', ':')).encode()
            ).hexdigest()
            # Native scene CRS is kept; the pixel trigger transforms centres to EPSG:32632.
            conn.execute(
                '''INSERT INTO uhai.satellite_grid(code,srid,resolution_x,resolution_y,origin_x,origin_y,definition_sha256)
                VALUES(%s,%s,30,30,%s,%s,%s) ON CONFLICT DO NOTHING''',
                ('LS_' + fp, g['srid'], g['origin_x'], g['origin_y'], fp),
            )
            grid = conn.execute(
                '''SELECT pkid FROM uhai.satellite_grid WHERE srid=%s AND resolution_x=30 AND resolution_y=30
                AND origin_x=%s AND origin_y=%s AND rotation_x=0 AND rotation_y=0''',
                (g['srid'], g['origin_x'], g['origin_y']),
            ).fetchone()[0]
        extraction = conn.execute(
            '''INSERT INTO uhai.satellite_extraction(fk_satellite_acquisition,fk_satellite_grid,provider,
            file_sha256,file_name,file_bytes,expected_rows,metadata,validation_notes,import_status,started_at,importer_version)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,'running',clock_timestamp(),%s) RETURNING pkid''',
            (
                stored[0],
                grid,
                provider,
                job['sha256'],
                job['path'].name,
                job['file_bytes'],
                a['rows'],
                Jsonb(job['metadata']),
                '\n'.join(job['warnings']),
                VERSION,
            ),
        ).fetchone()[0]
        mapping[item] = (extraction, grid, stored[0])
    return mapping


def write_batch(conn, job, mapping, batch):
    grouped = {}
    for item, r, c, payload in batch:
        grouped.setdefault(item, []).append((r, c, payload))
    for item, rows in grouped.items():
        extraction, grid, _ = mapping[item]
        if job['kind'] == 'landsat':
            rr = [r for r, c, v in rows]
            cc = [c for r, c, v in rows]
            conn.execute(
                '''INSERT INTO uhai.satellite_pixel(fk_satellite_grid,row,col)
                SELECT %s,r,c FROM unnest(%s::int4[],%s::int4[]) b(r,c)
                WHERE NOT EXISTS(SELECT 1 FROM uhai.satellite_pixel p WHERE p.fk_satellite_grid=%s AND p.row=b.r AND p.col=b.c)
                ON CONFLICT(fk_satellite_grid,row,col) DO NOTHING''',
                (grid, rr, cc, grid),
            )
            pixels = {
                (r, c): pk
                for pk, r, c in conn.execute(
                    '''SELECT p.pkid,p.row,p.col FROM unnest(%s::int4[],%s::int4[]) b(r,c)
                JOIN uhai.satellite_pixel p ON p.fk_satellite_grid=%s AND p.row=b.r AND p.col=b.c''',
                    (rr, cc, grid),
                )
            }
            if len(pixels) != len(rows):
                raise ValueError('incomplete pixel map')
            query = 'COPY uhai.landsat_observation(fk_satellite_extraction,fk_satellite_pixel,fk_satellite_grid,st_b10_dn,st_qa_dn,surface_temperature,uncertainty,qa_pixel) FROM STDIN'
            data = ((extraction, pixels[r, c], grid, *v) for r, c, v in rows)
        else:
            query = 'COPY uhai.sentinel3_observation(fk_satellite_extraction,row,col,row_reference_at,geom,lst_dn,lst_uncertainty_dn,surface_temperature,uncertainty,confidence_in) FROM STDIN'
            data = ((extraction, r, c, *v) for r, c, v in rows)
        with conn.cursor().copy(query) as copy:
            for row in data:
                copy.write_row(row)


def import_job(conn, job, provider, collection, batch_size):
    table = (
        'landsat_observation' if job['kind'] == 'landsat' else 'sentinel3_observation'
    )
    with conn.transaction():
        conn.execute("SET LOCAL TIME ZONE 'UTC'")
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended('uhai.thermal.import',0))"
        )
        existing = conn.execute(
            '''SELECT e.pkid,e.import_status,e.metadata,a.provider_item_id,a.source_collection
            FROM uhai.satellite_extraction e JOIN uhai.satellite_acquisition a ON a.pkid=e.fk_satellite_acquisition
            WHERE e.provider=%s AND e.file_sha256=%s''',
            (provider, job['sha256']),
        ).fetchall()
        if existing:
            if {e[3] for e in existing} != set(job['acquisitions']) or len(
                existing
            ) != len(job['acquisitions']):
                raise ValueError(
                    'existing delivery has incomplete/conflicting acquisitions'
                )
            if any(
                e[1] != 'completed' or e[2] != job['metadata'] or e[4] != collection
                for e in existing
            ):
                raise ValueError('existing delivery metadata or state conflict')
            return dict(status='skipped', **stream(job, batch_size))
        mapping = register(conn, job, provider, collection)
        report = stream(
            job, batch_size, lambda batch: write_batch(conn, job, mapping, batch)
        )
        for item, (extraction, grid, acquisition) in mapping.items():
            actual = conn.execute(
                'SELECT count(*) FROM uhai.'
                + table
                + ' WHERE fk_satellite_extraction=%s',
                (extraction,),
            ).fetchone()[0]
            if actual != job['acquisitions'][item]['rows']:
                raise ValueError('persisted row count mismatch')
            observation_id = report['observation_ids'].get(item)
            stored = conn.execute(
                'SELECT provider_observation_id FROM uhai.satellite_acquisition WHERE pkid=%s',
                (acquisition,),
            ).fetchone()[0]
            if stored is not None and stored != observation_id:
                raise ValueError('stored observation identity conflict')
            if observation_id is not None:
                conn.execute(
                    'UPDATE uhai.satellite_acquisition SET provider_observation_id=%s WHERE pkid=%s',
                    (observation_id, acquisition),
                )
            conn.execute(
                '''UPDATE uhai.satellite_extraction SET imported_rows=%s,import_status='completed',completed_at=clock_timestamp()
                WHERE pkid=%s''',
                (actual, extraction),
            )
        return dict(
            status='imported', extraction_ids=[v[0] for v in mapping.values()], **report
        )


def main(kind, argv=None):
    parser = argparse.ArgumentParser(
        description=f'Direct {kind} CSV import into uhai, atomic per delivered file.'
    )
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--provider', required=True)
    parser.add_argument('--metadata', type=Path)
    parser.add_argument('--checksum-file', type=Path)
    parser.add_argument('--source-collection')
    parser.add_argument('--batch-size', type=int, default=50000)
    parser.add_argument('--check-only', action='store_true')
    parser.add_argument('--env-file', type=Path, default=ROOT / '.env')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args(argv)
    if not 1 <= args.batch_size <= 1000000:
        parser.error('batch-size must be 1..1000000')
    if not args.provider.strip():
        parser.error('provider cannot be blank')
    if args.report and args.report.exists():
        parser.error('report already exists')
    if args.input.is_dir() and args.metadata:
        parser.error('--metadata requires a single CSV')
    paths = discover(args.input, kind)
    if not paths:
        parser.error('no CSV inputs')
    results = []
    conn = None
    exit_code = 0
    try:
        if not args.check_only:
            import psycopg

            load_env(args.env_file)
            conn = psycopg.connect(
                host=os.getenv('PGHOST', '127.0.0.1'),
                port=os.getenv('PGPORT', os.getenv('UHAI_DB_PORT', '5432')),
                dbname=os.getenv('PGDATABASE', 'uhai'),
                user=os.getenv('PGUSER', 'uhai'),
                password=os.getenv(
                    'PGPASSWORD', os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only')
                ),
                connect_timeout=10,
                autocommit=True,
            )
        for path in paths:
            print(f'Checking {path}', file=sys.stderr, flush=True)
            job = prepare(path, kind, args.metadata, args.checksum_file)
            result = (
                dict(status='checked', **stream(job, args.batch_size))
                if args.check_only
                else import_job(
                    conn,
                    job,
                    args.provider,
                    args.source_collection
                    or args.provider
                    + '/'
                    + (
                        'LANDSAT_C2_L2SP'
                        if kind == 'landsat'
                        else 'SENTINEL3_SLSTR_L2_LST'
                    ),
                    args.batch_size,
                )
            )
            results.append(
                dict(
                    file=str(path),
                    sha256=job['sha256'],
                    published_checksum_verified=job['published_checksum'] is not None,
                    **result,
                )
            )
            print(json.dumps(results[-1]), flush=True)
    except Exception as exc:
        exit_code = 1
        message = (
            str(exc)
            if isinstance(exc, (ValueError, KeyError, TypeError, OSError))
            else type(exc).__name__
        )
        if hasattr(exc, 'diag') and exc.diag.constraint_name:
            message += ': ' + exc.diag.constraint_name
        results.append(dict(status='failed', error=message))
        print(json.dumps(results[-1]), file=sys.stderr)
    finally:
        if conn:
            conn.close()
    if args.report:
        with args.report.open('x', encoding='utf-8') as f:
            json.dump(
                dict(
                    importer_version=VERSION,
                    kind=kind,
                    check_only=args.check_only,
                    results=results,
                ),
                f,
                indent=2,
            )
    return exit_code
