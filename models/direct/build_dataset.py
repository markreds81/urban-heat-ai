"""Build direct SUHI labels and complete multisensor predictors from normalized DB."""

import argparse, math, time, shutil, importlib.metadata
from pathlib import Path
from datetime import timedelta
import pandas as pd
import numpy as np
from models.shared.common import source_file, connection, log, readonly, save_json, sha
from models.direct.contract import (
    CORE,
    POLICY,
    SIR,
    SPECTRAL,
    VERSION,
    complete,
    source_array,
)
from audit_suhi_thermal_coverage import WEIGHTS_SQL

LS_READ = '''SELECT o.fk_satellite_pixel,p.row,p.col,o.surface_temperature,o.uncertainty,
 o.qa_clear=1 AND o.qa_fill=0 AND o.qa_dilated_cloud=0 AND o.qa_cirrus=0 AND o.qa_cloud=0
 AND o.qa_cloud_shadow=0 AND o.qa_snow=0 AND o.qa_water=0 AS qa
 FROM uhai.landsat_observation o JOIN uhai.satellite_pixel p ON p.pkid=o.fk_satellite_pixel
 WHERE o.fk_satellite_extraction=%s ORDER BY o.pkid'''
S2_READ = '''SELECT p.row,p.col,o.b03,o.b04,o.b08,o.b11,o.b12,o.scl
 FROM uhai.sentinel2_observation o JOIN uhai.satellite_pixel p ON p.pkid=o.fk_satellite_pixel
 WHERE o.fk_satellite_extraction=%s AND o.qa_clear AND o.scl IN(4,5)
 AND o.b03_valid AND o.b04_valid AND o.b08_valid AND o.b11_valid AND o.b12_valid ORDER BY o.pkid'''
S3_READ = '''SELECT o.pkid,o.fk_satellite_extraction,o.row_reference_at,o.surface_temperature,o.uncertainty,
 ST_X(ST_Transform(o.geom,32632)),ST_Y(ST_Transform(o.geom,32632))
 FROM uhai.sentinel3_observation o
 WHERE o.fk_satellite_extraction=ANY(%s::bigint[]) AND o.flag_day AND o.flag_land
 AND NOT o.flag_ocean AND NOT o.flag_inland_water AND NOT o.flag_unfilled AND NOT o.flag_cosmetic
 AND NOT o.flag_duplicate AND NOT o.flag_twilight AND NOT o.flag_snow AND NOT o.flag_summary_cloud
 AND NOT o.flag_summary_pointing AND o.surface_temperature IS NOT NULL AND o.uncertainty<=3
 AND o.row_reference_at BETWEEN %s AND %s ORDER BY o.row_reference_at DESC,o.pkid'''
WEATHER_READ = '''SELECT st.pkid,st.code,src.code,n.code,c.code,pair.temp_id,pair.humidity_id,pair.observed_at,
 pair.air_temperature,pair.relative_humidity,ST_X(ST_Transform(st.geom,32632)),ST_Y(ST_Transform(st.geom,32632)),c.level_height
 FROM uhai.meteo_station st JOIN uhai.meteo_network n ON n.pkid=st.fk_meteo_network
 JOIN uhai.meteo_source src ON src.pkid=n.fk_meteo_source
 JOIN uhai.meteo_context c ON
 (src.code='CNR' AND n.code='AQ' AND c.code='INSTANT_4M') OR
 (src.code='ITIS' AND n.code='ITIS' AND c.code='INSTANT_UNKNOWN_LEVEL') OR
 (src.code='SKYTEL' AND n.code='STA' AND c.code='INSTANT_UNKNOWN_LEVEL') OR
 (src.code='MH' AND n.code='SIR' AND c.code='INSTANT_2M')
 JOIN LATERAL (
  SELECT t.pkid temp_id,h.pkid humidity_id,t.observed_at,t.value air_temperature,h.value relative_humidity
  FROM uhai.meteo_observation t JOIN uhai.meteo_observation h ON h.fk_meteo_station=t.fk_meteo_station
   AND h.observed_at=t.observed_at AND h.fk_meteo_context=t.fk_meteo_context
  WHERE t.fk_meteo_station=st.pkid AND t.fk_meteo_context=c.pkid
   AND t.fk_meteo_variable=(SELECT pkid FROM uhai.meteo_variable WHERE code='AIR_TEMP')
   AND h.fk_meteo_variable=(SELECT pkid FROM uhai.meteo_variable WHERE code='REL_HUMIDITY')
   AND t.observed_at BETWEEN %s AND %s
  ORDER BY t.observed_at DESC LIMIT 1
 ) pair ON true
 WHERE ST_DWithin(st.geom::geography,ST_SetSRID(ST_MakePoint(11.88068,43.46276),4326)::geography,70000)
 ORDER BY st.pkid'''


def closest(frame, points, xcol, ycol, max_distance):
    if not points:
        return np.zeros(len(frame), dtype=int), np.full(len(frame), np.inf)
    xy = np.array([[p[xcol], p[ycol]] for p in points], dtype=float)
    distance = (frame.x.to_numpy()[:, None] - xy[:, 0]) ** 2 + (
        frame.y.to_numpy()[:, None] - xy[:, 1]
    ) ** 2
    indices = distance.argmin(axis=1)
    return indices, np.sqrt(distance[np.arange(len(frame)), indices])


def weather_columns(frame, points, when, prefix=''):
    indices, distance = closest(frame, points, 10, 11, 5000 if not prefix else 30000)
    values = {
        prefix + 'air_temperature': np.full(len(frame), np.nan),
        prefix + 'relative_humidity': np.full(len(frame), np.nan),
        prefix + 'weather_age': np.full(len(frame), np.nan),
        prefix + 'weather_distance': distance,
    }
    if prefix:
        values = {k.replace('sir_weather_', 'sir_'): v for k, v in values.items()}
    for c in ['station_id', 'temperature_id', 'humidity_id']:
        frame[prefix + c] = pd.array([None] * len(frame), dtype='Int64')
    if not prefix:
        for c in ['aq', 'itis', 'skytel']:
            frame['network_' + c] = 0.0
        frame['weather_context'] = None
        frame['weather_network'] = None
    for i, index in enumerate(indices):
        if not points or distance[i] > (5000 if not prefix else 30000):
            continue
        p = points[index]
        values[prefix + 'air_temperature'][i] = p[8]
        values[prefix + 'relative_humidity'][i] = p[9]
        agekey = prefix + 'weather_age' if not prefix else 'sir_age'
        values[agekey][i] = (when - p[7]).total_seconds()
        frame.at[i, prefix + 'station_id'] = p[0]
        frame.at[i, prefix + 'temperature_id'] = p[5]
        frame.at[i, prefix + 'humidity_id'] = p[6]
        if not prefix:
            network = {
                ('CNR', 'AQ'): 'aq',
                ('ITIS', 'ITIS'): 'itis',
                ('SKYTEL', 'STA'): 'skytel',
            }[(p[2], p[3])]
            frame.at[i, 'network_' + network] = 1.0
            frame.at[i, 'weather_context'] = p[4]
            frame.at[i, 'weather_network'] = network
    for key, value in values.items():
        frame[key] = value
    return distance <= (5000 if not prefix else 30000)


def build(args):
    out = args.output
    if out.exists():
        raise ValueError('Output must be new')
    out.mkdir(parents=True)
    (out / 'scenes').mkdir()
    (out / 'rural_membership').mkdir()
    for code in Path(__file__).parent.glob('*.py'):
        shutil.copy2(code, out / code.name)
    shutil.copy2(source_file('common.py'), out / 'common.py')
    save_json(out / 'protocol.json', POLICY)
    report = dict(
        status='extracting',
        version=VERSION,
        policy_sha256=sha(out / 'protocol.json'),
        scenes=[],
        environment={
            x: importlib.metadata.version(x)
            for x in [
                'numpy',
                'pandas',
                'scikit-learn',
                'scipy',
                'joblib',
                'pyarrow',
                'matplotlib',
                'psycopg',
            ]
        },
    )
    with connection() as conn:
        readonly(conn)
        report['snapshot'] = conn.execute(
            "SELECT transaction_timestamp(),pg_current_snapshot()::text,current_setting('transaction_read_only'),postgis_full_version()"
        ).fetchone()
        statics = conn.execute(
            "SELECT pkid,metadata,source_sha256 FROM uhai.territorial_layer WHERE code='AREZZO_STATIC_COVARIATES_100M'"
        ).fetchall()
        if len(statics) != 1:
            raise ValueError('Select one static grid version')
        static_id, static_meta, static_hash = statics[0]
        bounds = static_meta['bounds']
        shape = static_meta['shape']
        base = pd.DataFrame(
            [
                p[0]
                for p in conn.execute(
                    'SELECT properties FROM uhai.territorial_feature WHERE fk_territorial_layer=%s ORDER BY source_feature_id',
                    (static_id,),
                ).fetchall()
            ]
        )
        base['iy'] = np.rint((bounds[3] - base.y) / 100 - 0.5).astype(int)
        base['ix'] = np.rint((base.x - bounds[0]) / 100 - 0.5).astype(int)
        report['static_layer_id'] = static_id
        report['static_hash'] = static_hash
        report['static_rows'] = len(base)
        source_rows = conn.execute(
            'SELECT pkid,code,source_sha256,project_sha256,metadata FROM uhai.territorial_layer ORDER BY pkid'
        ).fetchall()
        save_json(out / 'reference_sources.json', source_rows)
        regions = conn.execute(
            'SELECT ST_AsEWKB(geom),ST_Area(geom) FROM uhai.suhi_rural_reference'
        ).fetchall()
        rural_area = sum(r[1] for r in regions)
        if not rural_area > 0:
            raise ValueError('Empty rural reference')
        report['rural_area'] = rural_area
        inv = conn.execute(
            '''SELECT e.pkid,a.pkid,a.product_id,a.observed_at,p.mission,e.fk_satellite_grid,
   g.srid,g.origin_x,g.origin_y,g.resolution_x,g.resolution_y,e.validation_status,e.file_sha256
   FROM uhai.satellite_extraction e JOIN uhai.satellite_acquisition a ON a.pkid=e.fk_satellite_acquisition
   JOIN uhai.satellite_platform p ON p.pkid=a.fk_satellite_platform
   LEFT JOIN uhai.satellite_grid g ON g.pkid=e.fk_satellite_grid
   WHERE e.import_status='completed' AND e.validation_status<>'rejected' ORDER BY a.observed_at,e.pkid'''
        ).fetchall()
        identities = [(r[1], r[5]) for r in inv]
        if len(identities) != len(set(identities)):
            raise ValueError('Ambiguous repeated delivery versions')
        save_json(out / 'satellite_inventory.json', inv)
        weights_cache = {}
        s2_cache = {}
        auxiliary_sources = {}
        landsat = [e for e in inv if e[4] == 'LANDSAT']
        for number, e in enumerate(landsat):
            ex, acq, product, when, _, grid, srid, ox, oy, rx, ry, status, filehash = e
            start = time.monotonic()
            log(f'SUHI {number+1}/{len(landsat)} {product}')
            record = dict(
                extraction_id=ex,
                product_id=product,
                observed_at=when,
                status='excluded',
                reason=None,
            )
            # Resolve preceding predictors independently of the target temperature values.
            candidates = [
                s
                for s in inv
                if s[4] == 'SENTINEL_2'
                and s[9] == 20
                and 0 <= (when - s[3]).total_seconds() <= POLICY['s2_max_age']
            ]
            if not candidates:
                record['reason'] = 'no_preceding_sentinel2'
            else:
                latest = max(s[3] for s in candidates)
                chosen = [s for s in candidates if s[3] == latest]
                if len(chosen) != 1:
                    raise ValueError('Resolve ambiguous latest S2 acquisition')
                s2 = chosen[0]
                if s2[6] != 32632 or s2[9:11] != (20.0, 20.0):
                    raise ValueError('Unsupported S2 grid')
            s3_ids = [
                s[0]
                for s in inv
                if s[4] == 'SENTINEL_3'
                and 0 <= (when - s[3]).total_seconds() <= POLICY['slstr_max_age']
            ]
            if not s3_ids:
                record['reason'] = record['reason'] or 'no_preceding_slstr'
            weather = conn.execute(
                WEATHER_READ, (when - timedelta(seconds=1800), when)
            ).fetchall()
            urban = [w for w in weather if w[2] != 'MH']
            sir = [w for w in weather if w[2] == 'MH']
            if not urban:
                record['reason'] = record['reason'] or 'no_paired_urban_weather'
            if record['reason']:
                report['scenes'].append(record)
                save_json(out / 'extraction.json', report)
                continue
            slstr = conn.execute(
                S3_READ,
                (s3_ids, when - timedelta(seconds=3600), when - timedelta(seconds=60)),
            ).fetchall()
            if not slstr:
                record['reason'] = 'no_valid_preceding_slstr'
                report['scenes'].append(record)
                save_json(out / 'extraction.json', report)
                continue
            raw = conn.execute(LS_READ, (ex,)).fetchall()
            ids = {r[0]: i for i, r in enumerate(raw)}
            temp = np.array([r[3] for r in raw], dtype=float)
            unc = np.array([r[4] for r in raw], dtype=float)
            good = (
                np.array([r[5] for r in raw], dtype=bool)
                & np.isfinite(temp)
                & np.isfinite(unc)
                & (unc <= 3)
            )
            if grid not in weights_cache:
                if (rx, ry) != (30.0, 30.0):
                    raise ValueError('Unsupported Landsat resolution')
                weights_cache[grid] = conn.execute(
                    WEIGHTS_SQL,
                    (
                        ['rural'] * len(regions),
                        [bytes(r[0]) for r in regions],
                        grid,
                        ox,
                        oy,
                        ox,
                        oy,
                        srid,
                    ),
                ).fetchall()
            members = []
            for pixel, _, area, cell, centre in weights_cache[grid]:
                idx = ids.get(pixel)
                if idx is not None and good[idx] and area / cell >= 0.8:
                    members.append((pixel, area, temp[idx], unc[idx]))
            covered = sum(m[1] for m in members)
            record['rural_coverage'] = covered / rural_area
            record['rural_pixels'] = len(members)
            if covered / rural_area < 0.8:
                record['reason'] = 'insufficient_rural_reference'
                report['scenes'].append(record)
                save_json(out / 'extraction.json', report)
                continue
            reference = sum(m[1] * m[2] for m in members) / covered
            record['rural_temperature'] = reference
            record['rural_uncertainty_max'] = max(m[3] for m in members)
            pd.DataFrame(
                members,
                columns=[
                    'pixel_id',
                    'overlap_area',
                    'surface_temperature',
                    'uncertainty',
                ],
            ).to_parquet(
                out / 'rural_membership' / f'{ex}.parquet',
                index=False,
                compression='zstd',
            )
            values = np.where(good, temp, np.nan)
            native_indices = [(r[1], r[2]) for r in raw]
            labels, label_coverage = source_array(
                native_indices, values, 30, (ox, oy), srid, bounds, shape
            )
            data = base.copy()
            iy = data.iy.to_numpy()
            ix = data.ix.to_numpy()
            data['landsat_temperature'] = labels[iy, ix]
            data['target_coverage'] = label_coverage[iy, ix]
            data['rural_temperature'] = reference
            data['target_suhi'] = data.landsat_temperature - reference
            data['rural_coverage'] = covered / rural_area
            data = data[
                (data.target_coverage >= 0.8) & np.isfinite(data.target_suhi)
            ].reset_index(drop=True)
            record['target_rows'] = len(data)
            if data.empty:
                record['reason'] = 'no_quality_target_cells'
                report['scenes'].append(record)
                save_json(out / 'extraction.json', report)
                continue
            if s2[0] not in s2_cache:
                spectral = conn.execute(S2_READ, (s2[0],)).fetchall()
                if not spectral:
                    record['reason'] = 'no_quality_sentinel2'
                    report['scenes'].append(record)
                    save_json(out / 'extraction.json', report)
                    continue
                indices = [s[:2] for s in spectral]
                spectral_fields = {}
                for i, band in enumerate(['b03', 'b04', 'b08', 'b11', 'b12']):
                    result, coverage = source_array(
                        indices,
                        [s[i + 2] for s in spectral],
                        20,
                        (s2[7], s2[8]),
                        32632,
                        bounds,
                        shape,
                    )
                    spectral_fields[band] = result
                vegetation, _ = source_array(
                    indices,
                    [float(s[7] == 4) for s in spectral],
                    20,
                    (s2[7], s2[8]),
                    32632,
                    bounds,
                    shape,
                )
                spectral_fields['vegetation_fraction'] = vegetation
                spectral_fields['coverage'] = coverage
                for key, a, b in [('ndvi', 'b08', 'b04'), ('ndmi', 'b08', 'b11')]:
                    denominator = spectral_fields[a] + spectral_fields[b]
                    spectral_fields[key] = np.divide(
                        spectral_fields[a] - spectral_fields[b],
                        denominator,
                        out=np.full(shape, np.nan, dtype='float32'),
                        where=denominator != 0,
                    )
                s2_cache[s2[0]] = spectral_fields
            spectral = s2_cache[s2[0]]
            iy = data.iy.to_numpy()
            ix = data.ix.to_numpy()
            for f in SPECTRAL:
                data[f] = spectral[f][iy, ix]
            data['s2_coverage'] = spectral['coverage'][iy, ix]
            data['s2_extraction_id'] = s2[0]
            data['s2_age'] = (when - s2[3]).total_seconds()
            data = data[
                (data.s2_coverage >= 0.8) & np.isfinite(data[SPECTRAL]).all(axis=1)
            ].reset_index(drop=True)
            record['spectral_rows'] = len(data)
            if data.empty:
                record['reason'] = 'no_complete_spectral_cells'
                report['scenes'].append(record)
                save_json(out / 'extraction.json', report)
                continue
            indices, distance = closest(data, slstr, 5, 6, 1500)
            data['slstr_distance'] = distance
            data['slstr_temperature'] = [slstr[j][3] for j in indices]
            data['slstr_age'] = [(when - slstr[j][2]).total_seconds() for j in indices]
            data['slstr_observation_id'] = [slstr[j][0] for j in indices]
            data['slstr_extraction_id'] = [slstr[j][1] for j in indices]
            data = data[data.slstr_distance <= 1500].reset_index(drop=True)
            record['slstr_rows'] = len(data)
            if data.empty:
                record['reason'] = 'no_local_slstr'
                report['scenes'].append(record)
                save_json(out / 'extraction.json', report)
                continue
            available = weather_columns(data, urban, when)
            data = data[available].reset_index(drop=True)
            record['urban_rows'] = len(data)
            if data.empty:
                record['reason'] = 'no_local_paired_urban_weather'
                report['scenes'].append(record)
                save_json(out / 'extraction.json', report)
                continue
            weather_columns(data, sir, when, 'sir_')
            day = when.timetuple().tm_yday
            data['season_sin'] = math.sin(2 * math.pi * (day - 1) / 365.2425)
            data['season_cos'] = math.cos(2 * math.pi * (day - 1) / 365.2425)
            data['observed_at'] = when
            data['date'] = when.date().isoformat()
            data['landsat_extraction_id'] = ex
            if not complete(data, CORE).all():
                raise ValueError('Incomplete input escaped rejection')
            if data.duplicated(['cell_row', 'cell_col']).any():
                raise ValueError('Duplicate cell')
            data['sir_complete'] = complete(data, CORE + SIR)
            path = out / 'scenes' / f'{ex}.parquet'
            data.drop(columns=['iy', 'ix']).to_parquet(
                path, index=False, compression='zstd'
            )
            record.update(
                status='complete',
                rows=len(data),
                sir_rows=int(data.sir_complete.sum()),
                path=str(path.relative_to(out)),
                sha256=sha(path),
                seconds=round(time.monotonic() - start, 3),
            )
            auxiliary_sources[str(ex)] = {
                'weather_candidates': weather,
                'slstr_candidates': slstr,
            }
            save_json(out / 'auxiliary_sources.json', auxiliary_sources)
            report['scenes'].append(record)
            save_json(out / 'extraction.json', report)
            log(
                f'  {len(data)} complete-input SUHI cells; rural mean {reference:.3f} Celsius, support {covered/rural_area:.1%}'
            )
    report['status'] = 'complete'
    report['artifacts'] = {
        str(f.relative_to(out)): sha(f)
        for f in sorted(out.rglob('*'))
        if f.is_file() and f.name != 'extraction.json'
    }
    save_json(out / 'extraction.json', report)
    log('SUHI DATASET COMPLETE')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    build(p.parse_args())
