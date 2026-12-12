#!/usr/bin/env python3
"""Independent consistency verification of the read-only SUHI thermal coverage audit."""
import argparse, csv, hashlib, json
from pathlib import Path


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify(out):
    report = json.loads((out / 'report.json').read_text())
    require(
        report['status'] == 'complete' and report['snapshot'][2] == 'on',
        'Incomplete/non-read-only audit',
    )
    for name, h in report['artifacts'].items():
        require(
            hashlib.sha256((out / name).read_bytes()).hexdigest() == h,
            'Hash mismatch ' + name,
        )
    ls = read(out / 'landsat_coverage.csv')
    s3 = read(out / 'sentinel3_centres.csv')
    monthly = read(out / 'landsat_monthly.csv')
    require(len(ls) == report['landsat_scenes'] * 2 * 3, 'Missing Landsat records')
    require(len(s3) == report['sentinel3_granules'] * 3, 'Missing SLSTR records')
    by = {}
    for r in ls:
        key = (r['extraction_id'], r['region'], r['scenario'])
        require(key not in by, 'Repeated Landsat row')
        by[key] = r
        full = float(r['reference_area'])
        delivered = float(r['covered_area'])
        valid = float(r['valid_area'])
        pure = float(r['pure80_valid_area'])
        require(
            -1e-7
            <= pure
            <= valid + 1e-6
            <= delivered + 2e-6
            <= full * (1 + 1e-7) + 2e-6,
            'Area ordering',
        )
        for a, b in [
            ('valid_area', 'valid_fraction'),
            ('covered_area', 'delivered_fraction'),
            ('pure80_valid_area', 'pure80_valid_fraction'),
        ]:
            require(abs(float(r[a]) / full - float(r[b])) < 1e-12, 'Fraction mismatch')
    for e in {r['extraction_id'] for r in ls}:
        for region in ['rural', 'urban']:
            v = [by[e, region, k] for k in ['qa_u2', 'qa_u3', 'qa']]
            require(
                float(v[0]['valid_fraction'])
                <= float(v[1]['valid_fraction']) + 1e-12
                <= float(v[2]['valid_fraction']) + 2e-12,
                'Uncertainty monotonicity',
            )
    for row in monthly:
        selected = [
            r
            for r in ls
            if r['region'] == 'rural'
            and r['scenario'] == row['scenario']
            and (
                row['period_month'] == 'ALL' or r['period_month'] == row['period_month']
            )
        ]
        require(len(selected) == int(row['scenes']), 'Monthly scene total')
        require(
            sum(int(r['valid_pixels']) > 0 for r in selected) == int(row['rural_any']),
            'Any-rural count',
        )
        for label, threshold in [('50', 0.5), ('80', 0.8), ('90', 0.9)]:
            rural = sum(float(r['valid_fraction']) >= threshold for r in selected)
            both = sum(
                min(
                    float(r['valid_fraction']),
                    float(
                        by[r['extraction_id'], 'urban', r['scenario']]['valid_fraction']
                    ),
                )
                >= threshold
                for r in selected
            )
            require(
                rural == int(row['rural_' + label])
                and both == int(row['both_' + label]),
                'Monthly threshold count',
            )
        pure = sum(
            min(
                float(r['pure80_valid_fraction']),
                float(by[r['extraction_id'], 'urban', r['scenario']]['valid_fraction']),
            )
            >= 0.8
            for r in selected
        )
        require(pure == int(row['both_80_pure80']), 'Purity summary')
    for period, summary in report['sentinel3_summary'].items():
        rows = [x for x in s3 if x['period'] == period]
        require(
            sum(int(x['qa_u3_centres']) > 0 for x in rows)
            == summary['granules_with_qa_u3'],
            'SLSTR granule total',
        )
        require(
            len({x['date'] for x in rows if int(x['qa_u3_centres']) > 0})
            == summary['dates_with_qa_u3'],
            'SLSTR date total',
        )
        for x in rows:
            require(
                int(x['qa_u2_centres'])
                <= int(x['qa_u3_centres'])
                <= int(x['qa_centres'])
                <= int(x['nonmissing_centres'])
                <= int(x['delivered_centres']),
                'SLSTR QA ordering',
            )
    return dict(
        status='verified',
        landsat_scenes=report['landsat_scenes'],
        sentinel3_granules=report['sentinel3_granules'],
        artifact_hashes=len(report['artifacts']),
        checks=[
            'hashes',
            'area/fraction arithmetic',
            'uncertainty monotonicity',
            'monthly scenario totals',
            'SLSTR day/night counts',
        ],
    )


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('run', type=Path)
    a = p.parse_args()
    print(json.dumps(verify(a.run), indent=2))
