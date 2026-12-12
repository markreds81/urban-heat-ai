"""Synthetic parser fixtures and rollback-only integration checks."""

import copy
import csv
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import import_sentinel2 as imp


def fixture(directory, res=10):
    active = imp.BANDS if res == 20 else imp.BANDS[:3]
    indices = list(imp.INDICES) if res == 20 else ['NDVI']
    item = 'S2C_MSIL2A_20260802T100031_R122_T32TQP_20260802T152012'
    m = dict(
        file=f'samples_{res}m.csv.gz',
        item_id=item,
        observation_id='synthetic',
        time_utc='2026-08-02T10:00:31+00:00',
        request_sha256='a' * 64,
        resolution_m=res,
        crs='EPSG:32632',
        transform=[res, 0, 612345.125, 0, -res, 4987654.375],
        shape=[2, 2],
        source_row_offset=0,
        source_col_offset=0,
        pixel_convention='center',
        boundary_rule='pixel center inside municipality',
        qa_clear_scl_classes=[4, 5, 6],
        raw_rows_cloud_filtered=False,
        indices_cloud_filtered=True,
        reflectance_validation='contratto engine: finita e compresa fra 0 e 1.5',
        units={
            'B03/B04/B08/B11/B12': 'riflettanza BOA adimensionale',
            'NDVI/NDMI/NDBI': 'adimensionale',
            'longitude/latitude': 'gradi WGS84',
            'x/y': 'metri nel CRS dichiarato',
            'SCL': 'classe ESA',
        },
        calibration={
            b: dict(
                state='raw',
                categorical=False,
                scale=0.0001,
                offset=-0.1,
                nodata=0,
                item_id=item,
            )
            for b in active
        },
        native_resolution_m={b: (20 if b in ('B11', 'B12') else 10) for b in active},
        resampling={
            b: ('nearest' if res == 20 and b in imp.BANDS[:3] else 'native')
            for b in active
        },
        rows=2,
        qa_clear_rows=1,
        valid_indices={i: 1 for i in indices},
    )
    m['native_resolution_m']['SCL'] = 20
    m['resampling']['SCL'] = 'native' if res == 20 else 'nearest'
    header = (
        imp.IDENTITY
        + [k for b in active for k in (b + '_dn', b, b + '_valid')]
        + ['SCL', 'qa_clear']
        + indices
    )
    rows = []
    for col in [0, 1]:
        r = dict(
            observation_id=m['observation_id'],
            item_id=item,
            time_utc=m['time_utc'],
            crs=m['crs'],
            resolution_m=res,
            row=0,
            col=col,
            x=612345.125 + (col + 0.5) * res,
            y=4987654.375 - 0.5 * res,
            longitude=11.5,
            latitude=44,
            scl=None,
        )
        r.pop('scl')
        for b in active:
            dn = {'B03': 1000, 'B04': 2000, 'B08': 3000, 'B11': 4000, 'B12': 5000}[b]
            r.update({b + '_dn': dn, b: round(dn * 0.0001 - 0.1, 6), b + '_valid': 1})
        r['SCL'] = 4 if col == 0 else 2
        r['qa_clear'] = int(col == 0)
        for idx in indices:
            u, v = imp.INDICES[idx]
            r[idx] = (r[u] - r[v]) / (r[u] + r[v]) if col == 0 else ''
        rows.append(r)
    return save(directory, m, header, rows)


def save(directory, m, header, rows):
    text = io.StringIO(newline='')
    w = csv.DictWriter(text, fieldnames=header)
    w.writeheader()
    w.writerows(rows)
    raw = gzip.compress(text.getvalue().encode(), mtime=0)
    m['sha256'] = hashlib.sha256(raw).hexdigest()
    m['bytes'] = len(raw)
    p = Path(directory) / m['file']
    p.write_bytes(raw)
    p.with_suffix('').write_text(text.getvalue())
    meta = Path(directory) / m['file'].replace('.csv.gz', '.json')
    meta.write_text(json.dumps(m))
    return meta, m, header, rows


def catalog_fixture(directory):
    """Catalog delivery: one JSON for every file, files in a renamed subfolder."""
    entries = []
    files = {}
    for res in (10, 20):
        meta, m, header, rows = fixture(directory, res)
        data = Path(directory) / m['file']
        raw = data.read_bytes()
        meta.unlink()
        data.unlink()
        data.with_suffix('').unlink()
        entry = {
            k: m[k]
            for k in (
                'item_id',
                'time_utc',
                'rows',
                'qa_clear_rows',
                'valid_indices',
                'resolution_m',
                'crs',
                'transform',
                'shape',
                'source_row_offset',
                'source_col_offset',
            )
        }
        entry.update(
            calibration={
                b: {k: c[k] for k in ('scale', 'offset', 'nodata')}
                for b, c in m['calibration'].items()
            },
            provider='planetary-s2',
            platform='Sentinel-2C',
            file=f'arezzo_s2/20260802_S2C_{res}m.csv.gz',
        )
        entry['calibration']['SCL'] = dict(scale=1.0, offset=0.0, nodata=0.0)
        entries.append(entry)
        files[Path(entry['file']).name] = raw
        product = {
            k: m[k]
            for k in (
                'pixel_convention',
                'boundary_rule',
                'units',
                'qa_clear_scl_classes',
                'raw_rows_cloud_filtered',
                'indices_cloud_filtered',
                'reflectance_validation',
            )
        }
    product['native_resolution_m'] = dict(per='resolution_m', valori={})
    product['resampling'] = dict(per='resolution_m', valori={})
    for res in (10, 20):
        _, m, _, _ = fixture(directory, res)
        product['native_resolution_m']['valori'][str(res)] = m['native_resolution_m']
        product['resampling']['valori'][str(res)] = m['resampling']
    for f in Path(directory).iterdir():
        f.unlink()
    product.update(resampling_source='native', nearest_tie='right-below')
    catalog = dict(
        product=product,
        acquisitions=entries,
        sources=[
            dict(
                provider='auto-s2',
                superseded_processing=[
                    dict(item_id='S2C_OLD', replaced_by=entries[0]['item_id'])
                ],
            )
        ],
    )
    folder = Path(directory) / 'sentinel 2'
    folder.mkdir()
    for name, raw in files.items():
        (folder / name).write_bytes(raw)
    path = Path(directory) / 'arezzo_sentinel2_metadati.json'
    path.write_text(json.dumps(catalog))
    return path, catalog


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path, self.catalog = catalog_fixture(self.temp.name)

    def test_renamed_folder_local_hash_and_observation_id(self):
        jobs, missing = imp.discover(self.temp.name)
        self.assertEqual((len(jobs), missing), (2, []))
        job = jobs[0]
        self.assertIsNone(job['sha256'])
        self.assertEqual(job['original'], self.catalog)
        self.assertEqual(job['metadata']['native_resolution_m']['SCL'], 20)
        counts = imp.stream(job, 1)
        self.assertEqual(counts['sha256'], imp.digest(job['path']))
        self.assertEqual(counts['observation_id'], 'synthetic')
        imp.preflight(job)
        with job['path'].open('ab') as f:
            f.write(b'\0')
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            imp.stream(job, 1)

    def test_missing_resolution_filter_single_file_and_foreign_catalog(self):
        (self.path.parent / 'sentinel 2' / '20260802_S2C_20m.csv.gz').unlink()
        jobs, missing = imp.discover(self.temp.name)
        self.assertEqual(
            (len(jobs), missing), (1, ['arezzo_s2/20260802_S2C_20m.csv.gz'])
        )
        filtered, missing = imp.discover(self.temp.name, resolutions=(10,))
        self.assertEqual((len(filtered), missing), (1, []))
        single = self.path.parent / 'sentinel 2' / '20260802_S2C_10m.csv.gz'
        self.assertEqual(imp.discover(single, self.path)[0][0]['path'], single)
        (self.path.parent / 'arezzo_landsat_metadati.json').write_text(
            json.dumps(dict(product={'qa_bitfields': []}, acquisitions=[]))
        )
        self.assertEqual(len(imp.discover(self.temp.name)[0]), 1)

    def test_element84_offset_platform_case_and_rejections(self):
        e = self.catalog['acquisitions'][0]
        e.update(
            item_id='S2C_32TQP_20260802_0_L2A',
            platform='sentinel-2c',
            provider='element84-s2',
        )
        self.path.write_text(json.dumps(self.catalog))
        self.assertEqual(imp.item_location(e['item_id']), ('32TQP', None))
        self.assertEqual(
            imp.item_location('S2B_MSIL2A_20251001T100029_R122_T32TQP_20251001T154531'),
            ('32TQP', 122),
        )
        job = imp.discover(self.temp.name, resolutions=(10,))[0][0]
        with self.assertRaisesRegex(ValueError, 'item_id differs'):
            imp.stream(job, 1)
        for mutate, message in [
            (lambda a: a.update(platform='Sentinel-2A'), 'platform'),
            (lambda a: a.update(item_id='S2C_OLD'), 'item_id|superseded'),
        ]:
            c = copy.deepcopy(self.catalog)
            mutate(c['acquisitions'][0])
            with (
                self.subTest(message=message),
                self.assertRaisesRegex(ValueError, message),
            ):
                imp.prepare_catalog(self.path, c, c['acquisitions'][0], job['path'])
        c = copy.deepcopy(self.catalog)
        c['product']['nearest_tie'] = 'left-above'
        with self.assertRaisesRegex(ValueError, 'tie'):
            imp.prepare_catalog(self.path, c, c['acquisitions'][1], job['path'])

    def test_observation_id_must_be_constant(self):
        job = imp.discover(self.temp.name, resolutions=(10,))[0][0]
        text = gzip.decompress(job['path'].read_bytes()).decode().splitlines()
        text[-1] = text[-1].replace('synthetic', 'other', 1)
        job['path'].write_bytes(gzip.compress(('\n'.join(text) + '\n').encode()))
        with self.assertRaisesRegex(ValueError, 'observation_id'):
            imp.stream(job, 1)


class ParserTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.meta, self.m, self.header, self.rows = fixture(self.temp.name)

    def test_stream_hash_counts_zero_and_gzip_preference(self):
        job = imp.prepare(self.meta)
        batches = []
        counts = imp.stream(job, 1, lambda b: batches.extend(b))
        self.assertEqual(counts['rows'], 2)
        self.assertEqual(counts['NDVI'], 1)
        self.assertEqual(batches[0][2][1], 0)
        self.assertEqual(imp.discover(self.temp.name)[0][0]['path'].suffix, '.gz')
        self.assertEqual(
            imp.discover(job['path'].with_suffix(''))[0][0]['path'], job['path']
        )

    def test_unknown_dimensions_and_stable_grid_across_crops(self):
        a = imp.prepare(self.meta)
        self.m['source_col_offset'] = 1
        self.m['transform'][2] += 10
        self.meta.write_text(json.dumps(self.m))
        b = imp.prepare(self.meta)
        self.assertEqual(a['fingerprint'], b['fingerprint'])
        self.assertNotIn('width', a['grid'])

    def test_quality_nulls_and_calibration_errors(self):
        job = imp.prepare(self.meta)
        r = {k: str(v) for k, v in self.rows[0].items()}
        for field, value in [
            ('B03', 'NaN'),
            ('B04', '0.9'),
            ('qa_clear', '0'),
            ('row', '2'),
            ('x', '0'),
            ('NDVI', '0'),
        ]:
            with self.subTest(field=field):
                rr = r.copy()
                rr[field] = value
                with self.assertRaises(ValueError):
                    imp.parse_row(rr, job)
        rr = r.copy()
        rr.update(B03_dn='0', B03='', B03_valid='0')
        self.assertIsNone(imp.parse_row(rr, job)[2][1])

    def test_duplicate_across_batches_and_hash_mismatch(self):
        self.rows[1] = copy.deepcopy(self.rows[0])
        save(self.temp.name, self.m, self.header, self.rows)
        with self.assertRaisesRegex(ValueError, 'duplicate pixel'):
            imp.stream(imp.prepare(self.meta), 1)
        fixture(self.temp.name)
        m = json.loads(self.meta.read_text())
        m['sha256'] = '0' * 64
        self.meta.write_text(json.dumps(m))
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            imp.stream(imp.prepare(self.meta), 1)

    def test_20m_and_bad_header_counts(self):
        meta, m, header, rows = fixture(self.temp.name, 20)
        self.assertEqual(imp.stream(imp.prepare(meta), 1)['NDMI'], 1)
        m['valid_indices']['NDVI'] = 0
        meta.write_text(json.dumps(m))
        with self.assertRaisesRegex(ValueError, 'index counts'):
            imp.stream(imp.prepare(meta), 1)
        save(self.temp.name, m, list(reversed(header)), rows)
        with self.assertRaisesRegex(ValueError, 'header'):
            imp.stream(imp.prepare(meta), 1)

    def test_unordered_unique_pixels_are_supported(self):
        save(self.temp.name, self.m, self.header, list(reversed(self.rows)))
        self.assertEqual(imp.stream(imp.prepare(self.meta), 1)['rows'], 2)


@unittest.skipUnless(
    os.getenv('UHAI_TEST_DB'), 'set UHAI_TEST_DB=1 for rollback-only PostgreSQL tests'
)
class DatabaseTests(unittest.TestCase):
    def test_import_idempotency_failed_file_rollback_and_nullable_grid(self):
        import psycopg

        with psycopg.connect(
            host=os.getenv('PGHOST', '127.0.0.1'),
            port=os.getenv('PGPORT', os.getenv('UHAI_DB_PORT', '5432')),
            dbname=os.getenv('PGDATABASE', 'uhai'),
            user=os.getenv('PGUSER', 'uhai'),
            password=os.getenv(
                'PGPASSWORD', os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only')
            ),
            autocommit=True,
        ) as conn:
            with conn.transaction():
                with tempfile.TemporaryDirectory() as tmp:
                    meta, m, header, rows = fixture(tmp)
                    provider = 'TEST_' + uuid.uuid4().hex
                    collection = provider + '/S2'
                    job = imp.prepare(meta)
                    first = imp.import_job(conn, job, provider, collection, 1)
                    self.assertEqual(first['rows'], 2)
                    self.assertEqual(
                        imp.import_job(conn, job, provider, collection, 2)['status'],
                        'skipped',
                    )
                    grid = conn.execute(
                        'SELECT width,height FROM uhai.satellite_grid WHERE definition_sha256=%s',
                        (job['fingerprint'],),
                    ).fetchone()
                    self.assertEqual(grid, (None, None))
                    e = first['extraction_id']
                    self.assertEqual(
                        conn.execute(
                            'SELECT count(*) FROM uhai.sentinel2_observation_accepted WHERE fk_satellite_extraction=%s',
                            (e,),
                        ).fetchone()[0],
                        0,
                    )
                    # Hash fails after at least one COPY; all file writes must roll back.
                    job['sha256'] = '0' * 64
                    before = conn.execute(
                        'SELECT count(*) FROM uhai.satellite_extraction'
                    ).fetchone()[0]
                    with self.assertRaisesRegex(ValueError, 'SHA-256'):
                        imp.import_job(conn, job, provider + 'BAD', collection, 1)
                    self.assertEqual(
                        conn.execute(
                            'SELECT count(*) FROM uhai.satellite_extraction'
                        ).fetchone()[0],
                        before,
                    )
                    self.assertEqual(
                        conn.execute(
                            'SELECT count(*) FROM uhai.sentinel2_observation WHERE fk_satellite_extraction=%s',
                            (e,),
                        ).fetchone()[0],
                        2,
                    )
                    # Known bounds may be filled later, but must include every pixel.
                    gid = conn.execute(
                        'SELECT pkid FROM uhai.satellite_grid WHERE definition_sha256=%s',
                        (job['fingerprint'],),
                    ).fetchone()[0]
                    with self.assertRaises(psycopg.errors.CheckViolation):
                        with conn.transaction():
                            conn.execute(
                                'UPDATE uhai.satellite_grid SET width=1 WHERE pkid=%s',
                                (gid,),
                            )
                    conn.execute(
                        'UPDATE uhai.satellite_grid SET width=2,height=2 WHERE pkid=%s',
                        (gid,),
                    )
                    meta20, _, _, _ = fixture(tmp, 20)
                    second = imp.import_job(
                        conn, imp.prepare(meta20), provider, collection, 1
                    )
                    state = conn.execute(
                        'SELECT import_status,validation_status FROM uhai.satellite_extraction WHERE pkid=%s',
                        (second['extraction_id'],),
                    ).fetchone()
                    self.assertEqual(state, ('completed', 'flagged'))
                    self.assertEqual(
                        conn.execute(
                            'SELECT count(*) FROM uhai.sentinel2_observation_completed WHERE fk_satellite_extraction=%s',
                            (second['extraction_id'],),
                        ).fetchone()[0],
                        2,
                    )
                with tempfile.TemporaryDirectory() as tmp:
                    # Catalog delivery: undeclared hash, observation_id learned from the CSV.
                    # Same synthetic bytes as above: a distinct provider avoids the delivery-hash match.
                    path, catalog = catalog_fixture(tmp)
                    provider += '_CATALOG'
                    collection = provider + '/S2'
                    jobs, _ = imp.discover(tmp)
                    reports = [
                        imp.import_job(conn, job, provider, collection, 1)
                        for job in jobs
                    ]
                    self.assertEqual(
                        [r['status'] for r in reports], ['imported', 'imported']
                    )
                    self.assertEqual(
                        imp.import_job(
                            conn, imp.discover(tmp)[0][0], provider, collection, 1
                        )['status'],
                        'skipped',
                    )
                    row = conn.execute(
                        '''SELECT a.provider_observation_id,a.relative_orbit,e.request_sha256,e.file_name,
                        e.metadata=%s::jsonb,e.validation_notes FROM uhai.satellite_extraction e JOIN uhai.satellite_acquisition a
                        ON a.pkid=e.fk_satellite_acquisition WHERE e.pkid=%s''',
                        (json.dumps(catalog), reports[1]['extraction_id']),
                    ).fetchone()
                    self.assertEqual(
                        row[:5],
                        (
                            'synthetic',
                            122,
                            None,
                            'arezzo_s2/20260802_S2C_20m.csv.gz',
                            True,
                        ),
                    )
                    self.assertIn('local integrity baseline', row[5])
                    self.assertIn('right-below', row[5])
                raise psycopg.Rollback()


if __name__ == '__main__':
    unittest.main()
