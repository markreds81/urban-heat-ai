#!/usr/bin/env python3
"""Read-only audit of contemporaneous urban/rural thermal data availability; no SUHI/model."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

# load_env is shared with the importers (same .env and PG* conventions).
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'importers'))
from import_sentinel2 import load_env
import psycopg

REGIONS_SQL = """WITH boundary AS (
 SELECT ST_UnaryUnion(ST_Collect(f.geom)) geom
 FROM uhai.territorial_feature f JOIN uhai.territorial_layer l ON l.pkid=f.fk_territorial_layer
 WHERE l.code='AREZZO_MUNICIPAL_BOUNDARY_QGIS'
), urban AS (
 SELECT ST_UnaryUnion(ST_Collect(f.geom)) geom
 FROM uhai.territorial_feature f JOIN uhai.territorial_layer l ON l.pkid=f.fk_territorial_layer
 WHERE l.code='AREZZO_URBAN_AREA_QGIS'
)
SELECT 'rural' region,ST_AsEWKB(geom) geom,ST_Area(geom) area FROM uhai.suhi_rural_reference
UNION ALL
SELECT 'urban',ST_AsEWKB(ST_Intersection(u.geom,b.geom)),ST_Area(ST_Intersection(u.geom,b.geom))
FROM urban u CROSS JOIN boundary b"""
WEIGHTS_SQL = """WITH regions AS MATERIALIZED (
 SELECT * FROM unnest(%s::text[],%s::bytea[]) AS t(region,wkb)
), pieces AS MATERIALIZED (
 SELECT region,ST_GeomFromEWKB(wkb) geom,ST_Transform(ST_GeomFromEWKB(wkb),32632) search_geom FROM regions
), area_parts AS (
 SELECT p.pkid pixel_id,r.region,ST_Area(ST_Intersection(r.geom,box.geom)) overlap_area,
  ST_Area(box.geom) cell_area,ST_Covers(r.geom,ST_Transform(p.geom,3003)) centre_inside
 FROM pieces r JOIN uhai.satellite_pixel p ON p.fk_satellite_grid=%s
  AND p.geom && ST_Expand(r.search_geom,45) AND ST_DWithin(p.geom,r.search_geom,45)
 CROSS JOIN LATERAL (SELECT ST_Transform(ST_MakeEnvelope(
  %s+p.col*30,%s-(p.row+1)*30,%s+(p.col+1)*30,%s-p.row*30,%s),3003) geom) box
 WHERE ST_Intersects(r.geom,box.geom)
)
SELECT pixel_id,region,sum(overlap_area) overlap_area,max(cell_area) cell_area,bool_or(centre_inside) centre_inside
FROM area_parts WHERE overlap_area>0 GROUP BY 1,2 ORDER BY 1,2"""
LS_SQL = """SELECT fk_satellite_pixel,surface_temperature IS NOT NULL has_lst,uncertainty,
 qa_clear=1 AND qa_fill=0 AND qa_dilated_cloud=0 AND qa_cirrus=0 AND qa_cloud=0
 AND qa_cloud_shadow=0 AND qa_snow=0 AND qa_water=0 qa
 FROM uhai.landsat_observation
 WHERE fk_satellite_extraction=%s AND fk_satellite_pixel=ANY(%s::bigint[])"""
S3_SQL = """WITH rural AS MATERIALIZED (
 SELECT ST_Transform(ST_UnaryUnion(ST_Collect(geom)),4326) geom FROM uhai.suhi_rural_reference
), matches AS (
 SELECT o.*,ST_Covers(r.geom,o.geom) centre_inside FROM uhai.sentinel3_observation o
 CROSS JOIN rural r WHERE o.geom && ST_Envelope(r.geom)
)
SELECT fk_satellite_extraction,flag_day,flag_twilight,count(*) delivered_centres,
 count(*) FILTER(WHERE surface_temperature IS NOT NULL) nonmissing,
 count(*) FILTER(WHERE surface_temperature IS NOT NULL AND flag_land AND NOT flag_ocean AND NOT flag_inland_water
  AND NOT flag_unfilled AND NOT flag_cosmetic AND NOT flag_duplicate AND NOT flag_twilight
  AND NOT flag_snow AND NOT flag_summary_cloud AND NOT flag_summary_pointing) qa_centres,
 count(*) FILTER(WHERE surface_temperature IS NOT NULL AND flag_land AND NOT flag_ocean AND NOT flag_inland_water
  AND NOT flag_unfilled AND NOT flag_cosmetic AND NOT flag_duplicate AND NOT flag_twilight
  AND NOT flag_snow AND NOT flag_summary_cloud AND NOT flag_summary_pointing AND uncertainty<=2) qa_u2_centres,
 count(*) FILTER(WHERE surface_temperature IS NOT NULL AND flag_land AND NOT flag_ocean AND NOT flag_inland_water
  AND NOT flag_unfilled AND NOT flag_cosmetic AND NOT flag_duplicate AND NOT flag_twilight
  AND NOT flag_snow AND NOT flag_summary_cloud AND NOT flag_summary_pointing AND uncertainty<=3) qa_u3_centres
FROM matches WHERE centre_inside GROUP BY 1,2,3 ORDER BY 1,2,3"""


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, default=str, allow_nan=False) + '\n')


def write_csv(path, rows):
    if not rows:
        return
    with path.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    out = args.output
    if out.exists():
        raise ValueError('Output must be a new directory')
    out.mkdir(parents=True)
    shutil.copy2(__file__, out / 'audit_source.py')
    load_env(Path(__file__).resolve().parents[1] / '.env')
    with psycopg.connect(
        host=os.getenv('PGHOST', '127.0.0.1'),
        port=os.getenv('PGPORT', os.getenv('UHAI_DB_PORT', '5432')),
        dbname=os.getenv('PGDATABASE', 'uhai'),
        user=os.getenv('PGUSER', 'uhai'),
        password=os.getenv(
            'PGPASSWORD', os.getenv('UHAI_DB_PASSWORD', 'uhai_dev_only')
        ),
    ) as conn:
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        conn.execute("SET LOCAL TIME ZONE 'UTC'")
        conn.execute("SET LOCAL statement_timeout='180s'")
        conn.execute("SET LOCAL temp_file_limit='512MB'")
        snapshot = conn.execute(
            "SELECT transaction_timestamp(),pg_current_snapshot()::text,current_setting('transaction_read_only'),postgis_full_version()"
        ).fetchone()
        # Ambiguous geographic versions must not be combined.
        versions = conn.execute(
            "SELECT code,count(*) FROM uhai.territorial_layer WHERE code IN ('AREZZO_RURAL_MASK_QGIS','AREZZO_MUNICIPAL_BOUNDARY_QGIS','AREZZO_URBAN_AREA_QGIS') GROUP BY code"
        ).fetchall()
        if len(versions) != 3 or any(n != 1 for _, n in versions):
            raise ValueError('Resolve geographic versions before audit')
        regions = conn.execute(REGIONS_SQL).fetchall()
        areas = defaultdict(float)
        for region, wkb, area in regions:
            areas[region] += area
        if any(areas[k] <= 0 for k in ['urban', 'rural']):
            raise ValueError('Empty region')
        source_layers = conn.execute(
            'SELECT pkid,code,source_sha256,project_sha256,metadata FROM uhai.territorial_layer ORDER BY pkid'
        ).fetchall()
        write_json(out / 'reference_sources.json', source_layers)
        inventory = conn.execute(
            """SELECT e.pkid,a.pkid,a.product_id,a.observed_at,p.mission,e.fk_satellite_grid,
    g.srid,g.origin_x,g.origin_y,g.resolution_x,g.resolution_y,e.validation_status,e.file_sha256
    FROM uhai.satellite_extraction e JOIN uhai.satellite_acquisition a ON a.pkid=e.fk_satellite_acquisition
    JOIN uhai.satellite_platform p ON p.pkid=a.fk_satellite_platform
    LEFT JOIN uhai.satellite_grid g ON g.pkid=e.fk_satellite_grid
    WHERE p.mission IN ('LANDSAT','SENTINEL_3') AND e.import_status='completed' AND e.validation_status<>'rejected'
    ORDER BY a.observed_at,e.pkid"""
        ).fetchall()
        identities = [(r[1], r[5]) for r in inventory]
        if len(set(identities)) != len(identities):
            raise ValueError('Resolve repeated delivery versions')
        write_json(out / 'satellite_inventory.json', inventory)
        cache = {}
        grid_audit = []
        ls_rows = []
        scene_summary = []
        landsat = [r for r in inventory if r[4] == 'LANDSAT']
        for n, e in enumerate(landsat):
            (
                extraction,
                acq,
                product,
                when,
                mission,
                grid,
                srid,
                ox,
                oy,
                rx,
                ry,
                status,
                filehash,
            ) = e
            if (rx, ry) != (30, 30) or srid not in [32632, 32633]:
                raise ValueError('Unsupported grid')
            start = time.monotonic()
            if grid not in cache:
                weights = conn.execute(
                    WEIGHTS_SQL,
                    (
                        [x[0] for x in regions],
                        [bytes(x[1]) for x in regions],
                        grid,
                        ox,
                        oy,
                        ox,
                        oy,
                        srid,
                    ),
                ).fetchall()
                mapping = defaultdict(list)
                for pixel, region, area, cell, centre in weights:
                    if area > cell + 1e-5:
                        raise ValueError('Overlapping reference pieces')
                    mapping[pixel].append((region, area, cell, centre))
                cache[grid] = mapping
                grid_audit.append(
                    dict(
                        grid_id=grid,
                        srid=srid,
                        pixels=len(mapping),
                        weights_sha256=hashlib.sha256(
                            json.dumps(weights, default=str).encode()
                        ).hexdigest(),
                    )
                )
            mapping = cache[grid]
            observed = conn.execute(LS_SQL, (extraction, list(mapping))).fetchall()
            metrics = {
                (region, scenario): dict(
                    delivered_pixels=0,
                    nonmissing_pixels=0,
                    qa_pixels=0,
                    covered_area=0.0,
                    valid_area=0.0,
                    valid_pixels=0,
                    pure80_valid_area=0.0,
                    pure80_valid_pixels=0,
                    valid_centres=0,
                    missing_uncertainty_pixels=0,
                )
                for region in areas
                for scenario in ['qa', 'qa_u2', 'qa_u3']
            }
            for pixel, has_lst, uncertainty, qa in observed:
                for region, area, cell, centre in mapping[pixel]:
                    for scenario, limit in [('qa', None), ('qa_u2', 2), ('qa_u3', 3)]:
                        m = metrics[region, scenario]
                        m['delivered_pixels'] += 1
                        m['nonmissing_pixels'] += int(has_lst)
                        m['qa_pixels'] += int(qa and has_lst)
                        m['covered_area'] += area
                        m['missing_uncertainty_pixels'] += int(uncertainty is None)
                        valid = (
                            qa
                            and has_lst
                            and (
                                limit is None
                                or (uncertainty is not None and uncertainty <= limit)
                            )
                        )
                        if valid:
                            m['valid_pixels'] += 1
                            m['valid_area'] += area
                            m['valid_centres'] += int(centre)
                            if area / cell >= 0.8:
                                m['pure80_valid_area'] += area
                                m['pure80_valid_pixels'] += 1
            for (region, scenario), m in metrics.items():
                if m['covered_area'] > areas[region] * (1 + 1e-7):
                    raise ValueError('Coverage exceeds region')
                ls_rows.append(
                    dict(
                        extraction_id=extraction,
                        acquisition_id=acq,
                        product_id=product,
                        observed_at=when,
                        date=when.date(),
                        period_month=when.strftime('%Y-%m'),
                        grid_id=grid,
                        source_srid=srid,
                        validation_status=status,
                        region=region,
                        scenario=scenario,
                        reference_area=areas[region],
                        **m,
                        delivered_fraction=m['covered_area'] / areas[region],
                        valid_fraction=m['valid_area'] / areas[region],
                        pure80_valid_fraction=m['pure80_valid_area'] / areas[region],
                    )
                )
            scene_summary.append(
                dict(
                    extraction_id=extraction,
                    product_id=product,
                    date=when.date(),
                    seconds=round(time.monotonic() - start, 3),
                    rural_qa_fraction=metrics['rural', 'qa']['valid_area']
                    / areas['rural'],
                    rural_u3_fraction=metrics['rural', 'qa_u3']['valid_area']
                    / areas['rural'],
                )
            )
            print(
                f'{n+1}/{len(landsat)} {product}: rural QA={scene_summary[-1]["rural_qa_fraction"]:.1%}, <=3K={scene_summary[-1]["rural_u3_fraction"]:.1%}, {scene_summary[-1]["seconds"]}s',
                flush=True,
            )
            write_csv(out / 'landsat_coverage.csv', ls_rows)
        write_json(out / 'grid_weights.json', grid_audit)
        write_csv(out / 'scene_timings.csv', scene_summary)
        slstr_matches = conn.execute(S3_SQL).fetchall()
        match = defaultdict(list)
        for extraction, day, twilight, *counts in slstr_matches:
            match[extraction].append((day, twilight, counts))
        s3_rows = []
        for e in inventory:
            if e[4] != 'SENTINEL_3':
                continue
            for period in ['day', 'night', 'twilight']:
                vals = [
                    x[2]
                    for x in match[e[0]]
                    if ('twilight' if x[1] else 'day' if x[0] else 'night') == period
                ]
                sums = [sum(x[i] for x in vals) for i in range(5)]
                s3_rows.append(
                    dict(
                        extraction_id=e[0],
                        acquisition_id=e[1],
                        product_id=e[2],
                        observed_at=e[3],
                        date=e[3].date(),
                        period_month=e[3].strftime('%Y-%m'),
                        period=period,
                        delivered_centres=sums[0],
                        nonmissing_centres=sums[1],
                        qa_centres=sums[2],
                        qa_u2_centres=sums[3],
                        qa_u3_centres=sums[4],
                    )
                )
        write_csv(out / 'sentinel3_centres.csv', s3_rows)
        report = dict(
            status='complete',
            snapshot=snapshot,
            reference_areas=dict(areas),
            landsat_scenes=len(landsat),
            sentinel3_granules=sum(e[4] == 'SENTINEL_3' for e in inventory),
            method='Availability audit only. Landsat exact footprint intersection in EPSG:3003; S3 centre membership only, no areal coverage claim.',
            uncertainty_scenarios=[
                'source QA only',
                'source QA and uncertainty <=2 K',
                'source QA and uncertainty <=3 K',
            ],
            scientific_status='Sensitivity scenarios, not accepted final thresholds. Pending/flagged deliveries audited explicitly; no acceptance mutation.',
        )
        summaries = []
        for scenario in ['qa', 'qa_u2', 'qa_u3']:
            by = defaultdict(dict)
            for row in ls_rows:
                if row['scenario'] == scenario:
                    by[row['extraction_id']][row['region']] = row
            for month in ['ALL'] + sorted({row['period_month'] for row in ls_rows}):
                selected = [
                    v
                    for v in by.values()
                    if month == 'ALL' or v['rural']['period_month'] == month
                ]
                entry = dict(
                    period_month=month,
                    scenario=scenario,
                    scenes=len(selected),
                    rural_any=sum(v['rural']['valid_pixels'] > 0 for v in selected),
                    rural_50=sum(v['rural']['valid_fraction'] >= 0.5 for v in selected),
                    rural_80=sum(v['rural']['valid_fraction'] >= 0.8 for v in selected),
                    rural_90=sum(v['rural']['valid_fraction'] >= 0.9 for v in selected),
                    both_50=sum(
                        min(v['rural']['valid_fraction'], v['urban']['valid_fraction'])
                        >= 0.5
                        for v in selected
                    ),
                    both_80=sum(
                        min(v['rural']['valid_fraction'], v['urban']['valid_fraction'])
                        >= 0.8
                        for v in selected
                    ),
                    both_90=sum(
                        min(v['rural']['valid_fraction'], v['urban']['valid_fraction'])
                        >= 0.9
                        for v in selected
                    ),
                    both_80_pure80=sum(
                        min(
                            v['rural']['pure80_valid_fraction'],
                            v['urban']['valid_fraction'],
                        )
                        >= 0.8
                        for v in selected
                    ),
                )
                summaries.append(entry)
        write_csv(out / 'landsat_monthly.csv', summaries)
        report['landsat_summary'] = [x for x in summaries if x['period_month'] == 'ALL']
        report['sentinel3_summary'] = {
            period: dict(
                granules_with_rural_centres=sum(
                    x['delivered_centres'] > 0 for x in s3_rows if x['period'] == period
                ),
                granules_with_qa=sum(
                    x['qa_centres'] > 0 for x in s3_rows if x['period'] == period
                ),
                granules_with_qa_u3=sum(
                    x['qa_u3_centres'] > 0 for x in s3_rows if x['period'] == period
                ),
                dates_with_qa_u3=len(
                    {
                        x['date']
                        for x in s3_rows
                        if x['period'] == period and x['qa_u3_centres'] > 0
                    }
                ),
            )
            for period in ['day', 'night', 'twilight']
        }
    report['artifacts'] = {p.name: sha(p) for p in sorted(out.iterdir()) if p.is_file()}
    write_json(out / 'report.json', report)
    print(json.dumps(report, indent=2, default=str), flush=True)


if __name__ == '__main__':
    main()
