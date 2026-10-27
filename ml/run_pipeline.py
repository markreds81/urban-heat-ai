"""Acquire one exact-date Landsat scene and export a reproducible local dataset."""
from __future__ import annotations
import argparse
import copy
from datetime import date, datetime, timezone
import json
from pathlib import Path
import shutil
import sys
from urllib.parse import urlencode, urlparse
from urllib.request import urlopen

import rasterio as rio
from rasterio.warp import transform_bounds
from suhi_ml import digest, load_config, metadata, preflight, run
from summarize_suhii_scene import run as summarize_run

ROOT = Path(__file__).resolve().parents[1]
ROLES = {'st_b10': 'lwir11', 'qa_pixel': 'qa_pixel', 'qa_radsat': 'qa_radsat',
         'st_qa': 'qa', 'mtl': 'mtl.txt'}
TERRAIN = ['worldcover', 'dtm', 'distance_to_builtup', 'rural_mask']
ENDPOINT = 'https://planetarycomputer.microsoft.com/api/stac/v1/search'


def get_json(url):
    with urlopen(url, timeout=60) as response:
        return json.load(response)


def select_scene(features, day, scene_id=None, bbox=None):
    candidates = [f for f in features
                  if f.get('properties', {}).get('platform') in ['landsat-8', 'landsat-9']
                  and f['properties'].get('datetime', '')[:10] == day
                  and '_L2SP_' in f['id']
                  and all(key in f.get('assets', {}) for key in ROLES.values())]
    if scene_id:
        candidates = [f for f in candidates if f['id'] == scene_id]
    if bbox is not None:
        candidates = [f for f in candidates if len(f.get('bbox', [])) == 4
                      and f['bbox'][0] <= bbox[0] and f['bbox'][1] <= bbox[1]
                      and f['bbox'][2] >= bbox[2] and f['bbox'][3] >= bbox[3]]
    if not candidates:
        raise ValueError('No usable exact-date scene covers the study bounding box')
    def rank(item):
        cloud = item.get('properties', {}).get('eo:cloud_cover')
        return (float(cloud) if isinstance(cloud, (int, float)) and 0 <= cloud <= 100 else 101, item['id'])
    return sorted(candidates, key=rank)[0]


def local_inventory(config_path, cfg, day):
    """Reuse only assets whose hash is recorded by an earlier completed run."""
    roots = {ROOT/'data/reports', config_path.resolve().parent.parent/'data/reports'}
    found = {}
    for root in sorted(roots):
        if not root.exists():
            continue
        for path in sorted(root.rglob('report.json')):
            try:
                report = json.loads(path.read_text())
                if report.get('status') != 'completed' or report.get('config', {}).get('scene_date') != day:
                    continue
                for role in ROLES:
                    asset = report.get('inputs', {}).get(role, {})
                    source = Path(asset.get('path', ''))
                    if source.is_file() and digest(source) == asset.get('sha256'):
                        found.setdefault(source.name, dict(asset, role=role,
                            metadata=report['config']['assets'][role]))
            except (OSError, ValueError, KeyError):
                continue
    # Also recover downloads from interrupted runs, including a missing band.
    for root in {ROOT/'data', config_path.resolve().parent.parent/'data'}:
        if not root.exists():
            continue
        for receipt_path in sorted(root.rglob('download-receipt.json')):
            try:
                receipt = json.loads(receipt_path.read_text())
                assets = receipt.get('assets', {})
                entries = assets.values() if isinstance(assets, dict) else assets
                for asset in entries:
                    source = Path(asset.get('path', ''))
                    if day.replace('-', '') not in source.name.split('_'):
                        continue
                    if source.is_file() and digest(source) == asset.get('sha256'):
                        found.setdefault(source.name, asset)
            except (OSError, ValueError, KeyError):
                continue
    return found


def reuse_complete(cfg, inventory, day, scene_id=None):
    products = {}
    for asset in inventory.values():
        if 'metadata' not in asset:
            continue
        meta = asset['metadata']
        product = meta['product_id']
        products.setdefault(product, {})[asset['role']] = asset
    for product, assets in sorted(products.items()):
        # STAC IDs omit the processing date present in the original product ID.
        parts = product.split('_')
        item_id = '_'.join(parts[:4] + parts[5:]) if len(parts) == 7 else product
        if scene_id and scene_id != item_id:
            continue
        if set(assets) != set(ROLES):
            continue
        with rio.open(cfg['assets']['worldcover']['path']) as wc, rio.open(assets['st_b10']['path']) as st:
            b = transform_bounds(wc.crs, st.crs, *wc.bounds, densify_pts=21)
            if not (st.bounds.left <= b[0] and st.bounds.bottom <= b[1] and st.bounds.right >= b[2] and st.bounds.top >= b[3]):
                continue
        if metadata(assets['mtl']['path']).get('DATE_ACQUIRED') != day:
            continue
        for role, asset in assets.items():
            cfg['assets'][role] = dict(asset['metadata'], path=asset['path'])
        return product
    return None



def acquire(cfg, day, output, scene_id=None, inventory=None):
    inventory = inventory or {}
    with rio.open(cfg['assets']['worldcover']['path']) as src:
        bbox = transform_bounds(src.crs, 'EPSG:4326', *src.bounds, densify_pts=21)
    query = {'collections': 'landsat-c2-l2', 'bbox': ','.join(map(str, bbox)),
             'datetime': f'{day}T00:00:00Z/{day}T23:59:59.999999Z', 'limit': 100}
    url = ENDPOINT + '?' + urlencode(query)
    pages, features = [], []
    while url:
        if not url.startswith('https://planetarycomputer.microsoft.com/api/stac/v1/'):
            raise ValueError('Unexpected pagination endpoint')
        page = get_json(url)
        pages.append({'request_url': url, 'response': page})
        features.extend(page.get('features', []))
        links = [link for link in page.get('links', []) if link['rel'] == 'next']
        if links and links[0].get('method', 'GET') != 'GET':
            raise ValueError('Unsupported pagination method')
        next_url = links[0]['href'] if links else None
        if next_url and any(p['request_url'] == next_url for p in pages):
            raise ValueError('Repeated catalog page')
        url = next_url
    (output/'catalog-search.json').write_text(json.dumps(pages, indent=2)+'\n')
    scene = select_scene(features, day, scene_id, bbox)
    raw = output/'raw'
    raw.mkdir()
    receipts = {}
    for role, key in ROLES.items():
        href = scene['assets'][key]['href']
        if not href.startswith('https://'):
            raise ValueError('Expected HTTPS asset')
        filename = Path(urlparse(href).path).name
        if not filename:
            raise ValueError('Missing asset filename')
        cached = inventory.get(filename)
        if cached:
            receipts[role] = {'path': cached['path'], 'source': href,
                              'sha256': cached['sha256'], 'action': 'reused'}
            (output/'download-receipt.json').write_text(json.dumps({'scene_id': scene['id'], 'assets': receipts}, indent=2)+'\n')
            continue
        destination = raw/filename
        if destination.exists():
            raise ValueError('Duplicate asset filename')
        signed = get_json('https://planetarycomputer.microsoft.com/api/sas/v1/sign?' + urlencode({'href': href}))['href']
        if not signed.startswith('https://'):
            raise ValueError('Expected HTTPS signed URL')
        temp = destination.with_suffix(destination.suffix+'.part')
        with urlopen(signed, timeout=120) as response, temp.open('xb') as stream:
            shutil.copyfileobj(response, stream)
        if temp.stat().st_size == 0:
            raise ValueError('Empty downloaded asset')
        temp.rename(destination)
        receipts[role] = {'path': str(destination), 'source': href, 'sha256': digest(destination), 'action': 'downloaded'}
        (output/'download-receipt.json').write_text(json.dumps({'scene_id': scene['id'], 'assets': receipts}, indent=2)+'\n')
    mtl = metadata(receipts['mtl']['path'])
    for role, receipt in receipts.items():
        cfg['assets'][role] = {'path': receipt['path'], 'source': receipt['source'],
            'product_id': mtl['LANDSAT_PRODUCT_ID'],
            'acquired_at': day+'T'+mtl['SCENE_CENTER_TIME'],
            'licence': 'USGS Landsat public domain',
            'units': 'metadata' if role == 'mtl' else 'bitmask' if role in ['qa_pixel','qa_radsat'] else 'DN'}
    return scene['id']


def execute(args):
    day = date.fromisoformat(args.date).isoformat()
    if day > datetime.now(timezone.utc).date().isoformat():
        raise ValueError('Future acquisition date is not available')
    cfg = copy.deepcopy(load_config(args.config))
    cfg['scene_date'] = day
    for role in TERRAIN:
        if not Path(cfg['assets'][role]['path']).is_file():
            raise ValueError(f'Missing territorial input: {role}')
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    manifest = {'status': 'running', 'requested_date': day, 'train': args.train,
                'script_sha256': digest(__file__), 'config_sha256': digest(args.config),
                'created_at': datetime.now(timezone.utc).isoformat()}
    try:
        if args.reuse_run:
            old = json.loads((args.reuse_run/'report.json').read_text())
            if old['status'] != 'completed' or old['config']['scene_date'] != day:
                raise ValueError('Reuse run must be completed and match the exact requested date')
            for role in ROLES:
                asset = old['inputs'][role]
                if digest(asset['path']) != asset['sha256']:
                    raise ValueError(f'Reused input fingerprint mismatch: {role}')
                cfg['assets'][role] = dict(old['config']['assets'][role], path=asset['path'])
            manifest['acquisition'] = {'mode': 'verified_local_reuse',
                'report': str(args.reuse_run.resolve()), 'sha256': digest(args.reuse_run/'report.json')}
        else:
            inventory = local_inventory(args.config, cfg, day)
            product = reuse_complete(cfg, inventory, day, args.scene_id)
            if product:
                manifest['acquisition'] = {'mode': 'automatic_verified_local_reuse', 'product_id': product}
                print('Reusing verified local scene: '+product, flush=True)
            else:
                manifest['acquisition'] = {'mode': 'catalog_download_or_partial_reuse',
                    'scene_id': acquire(cfg, day, output, args.scene_id, inventory)}
        issues = preflight(cfg)
        if issues:
            raise ValueError('; '.join(issues))
        # Require the single scene to cover the complete territorial rectangle.
        with rio.open(cfg['assets']['worldcover']['path']) as wc, rio.open(cfg['assets']['st_b10']['path']) as st:
            b = transform_bounds(wc.crs, st.crs, *wc.bounds, densify_pts=21)
            if not (st.bounds.left <= b[0] and st.bounds.bottom <= b[1]
                    and st.bounds.right >= b[2] and st.bounds.top >= b[3]):
                raise ValueError('Scene raster does not cover the whole study extent; mosaics are not implemented')
        (output/'config.json').write_text(json.dumps(cfg, indent=2)+'\n')
        print('Preparing dataset...', flush=True)
        report = run(cfg, output/'dataset', train=args.train)
        print('Computing observed mean contrast...', flush=True)
        contrast = summarize_run(output/'dataset', output/'suhii')
        manifest.update(status='completed', counts=report['counts'], suhii=contrast['primary']['suhii'],
                        outputs={str(p.relative_to(output)): digest(p) for p in output.rglob('*') if p.is_file()})
    except Exception as exc:
        manifest.update(status='blocked', error=str(exc))
        raise
    finally:
        (output/'pipeline-report.json').write_text(json.dumps(manifest, indent=2)+'\n')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--date', required=True, help='Exact UTC acquisition date, YYYY-MM-DD')
    parser.add_argument('--config', type=Path, default=ROOT/'ml/suhi-scene.local.json')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--scene-id', help='Optional override of automatic scene selection')
    parser.add_argument('--reuse-run', type=Path, help='Reuse hash-verified original assets from a completed run, offline')
    parser.add_argument('--train', action='store_true', help='Also fit baseline and Random Forest with spatial holdout')
    args = parser.parse_args()
    if args.scene_id and args.reuse_run:
        parser.error('--scene-id and --reuse-run are mutually exclusive')
    if args.output is None:
        args.output = ROOT/'data/reports'/('pipeline-'+args.date+'-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    try:
        result = execute(args)
    except (ValueError, OSError, KeyError) as exc:
        print(json.dumps({'status': 'blocked', 'error': str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
