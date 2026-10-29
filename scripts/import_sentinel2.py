#!/usr/bin/env python3
"""Stream delivered Sentinel-2 CSVs into uhai; atomic per file, no staging tables."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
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

VERSION = '1.0.0'
BANDS = ('B03', 'B04', 'B08', 'B11', 'B12')
INDICES = {'NDVI': ('B08', 'B04'), 'NDMI': ('B08', 'B11'), 'NDBI': ('B11', 'B08')}
IDENTITY = ['observation_id','item_id','time_utc','crs','resolution_m','row','col',
            'x','y','longitude','latitude']
ROOT = Path(__file__).resolve().parents[1]


def integer(v, label, minimum=0):
    if isinstance(v, bool) or not re.fullmatch(r'[+-]?[0-9]+', str(v)):
        raise ValueError(f'{label}: expected an integer')
    n = int(v)
    if not minimum <= n <= 2147483647:
        raise ValueError(f'{label}: integer outside supported range')
    return n


def finite(v, label):
    if isinstance(v, bool):
        raise ValueError(f'{label}: expected a finite number')
    n = float(v)
    if not math.isfinite(n):
        raise ValueError(f'{label}: expected a finite number')
    return n


def stamp(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('time_utc must include an offset')
    return result.astimezone(timezone.utc)


def prepare(metadata_path, csv_path=None):
    """Validate the supported delivery contract, deriving a stable source-grid origin."""
    metadata_path = Path(metadata_path)
    m = json.loads(metadata_path.read_text(encoding='utf-8'))
    if not isinstance(m, dict):
        raise ValueError('metadata must be a JSON object')
    for key in ('sha256','request_sha256'):
        if not re.fullmatch('[0-9a-f]{64}', m[key]):
            raise ValueError(f'invalid {key}')
    for key in ('bytes','rows','qa_clear_rows','source_row_offset','source_col_offset'):
        integer(m[key], key)
    if m['rows'] < m['qa_clear_rows']:
        raise ValueError('qa_clear_rows exceeds rows')
    res = integer(m['resolution_m'], 'resolution_m')
    if res not in (10,20) or m['crs'] != 'EPSG:32632':
        raise ValueError('currently supports only Sentinel-2 10/20 m EPSG:32632 deliveries')
    if not re.fullmatch(r'S2[ABC]_MSIL2A_.+', m['item_id']):
        raise ValueError('expected a Sentinel-2 A/B/C L2A item_id')
    stamp(m['time_utc'])
    if m['pixel_convention'] != 'center' or m['boundary_rule'] != 'pixel center inside municipality':
        raise ValueError('unsupported pixel or municipal boundary convention')
    if m['raw_rows_cloud_filtered'] is not False or m['indices_cloud_filtered'] is not True:
        raise ValueError('unsupported quality-filtering contract')
    if m['qa_clear_scl_classes'] != [4,5,6]:
        raise ValueError('unsupported qa_clear SCL classes')
    if m['reflectance_validation'] != 'contratto engine: finita e compresa fra 0 e 1.5':
        raise ValueError('unsupported reflectance validity contract')
    for key,unit in {'B03/B04/B08/B11/B12':'riflettanza BOA adimensionale',
                     'NDVI/NDMI/NDBI':'adimensionale','longitude/latitude':'gradi WGS84',
                     'x/y':'metri nel CRS dichiarato','SCL':'classe ESA'}.items():
        if m['units'].get(key)!=unit:
            raise ValueError(f'{key}: unsupported or missing declared unit')
    transform = m['transform']
    if len(transform) != 6 or tuple(finite(v,'transform') for v in transform)[0:2] != (res,0):
        raise ValueError('invalid affine transform')
    if transform[3] != 0 or transform[4] != -res:
        raise ValueError('only unrotated north-up grids are supported')
    if len(m['shape']) != 2:
        raise ValueError('shape must contain height and width')
    for n in m['shape']:
        integer(n, 'shape', 1)
    if m['rows'] > m['shape'][0]*m['shape'][1]:
        raise ValueError('rows exceed crop size')
    if m['shape'][0]*m['shape'][1] > 200000000:
        raise ValueError('crop exceeds supported 200-million-cell duplicate bitmap')
    active = BANDS if res == 20 else BANDS[:3]
    for b in active:
        c = m['calibration'][b]
        if c['state'] != 'raw' or c['categorical'] is not False:
            raise ValueError(f'{b}: unsupported calibration state')
        for k in ('scale','offset','nodata'):
            finite(c[k],f'{b}.{k}')
        if c['scale'] <= 0 or c['item_id'] != m['item_id']:
            raise ValueError(f'{b}: invalid calibration provenance')
        expected_native = 20 if b in ('B11','B12') else 10
        if m['native_resolution_m'][b] != expected_native:
            raise ValueError(f'{b}: unexpected native resolution')
        expected_method = 'nearest' if res == 20 and b in BANDS[:3] else 'native'
        if m['resampling'][b] != expected_method:
            raise ValueError(f'{b}: unsupported resampling policy')
    if m['native_resolution_m']['SCL'] != 20 or m['resampling']['SCL'] != ('nearest' if res == 10 else 'native'):
        raise ValueError('unsupported SCL sampling')
    expected_indices = ['NDVI'] if res == 10 else list(INDICES)
    if set(m['valid_indices']) != set(expected_indices):
        raise ValueError('unexpected index counters')
    for key in expected_indices:
        n=integer(m['valid_indices'][key],key)
        if n > m['qa_clear_rows']:
            raise ValueError('index count exceeds clear pixels')
    # Dimensions deliberately excluded: crop shape is not full-tile shape.
    grid = dict(srid=32632, resolution_x=res, resolution_y=res,
                origin_x=float(transform[2]-m['source_col_offset']*res),
                origin_y=float(transform[5]+m['source_row_offset']*res),
                rotation_x=0, rotation_y=0)
    fingerprint = hashlib.sha256(json.dumps(grid,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    declared = Path(m['file'])
    if declared.name != m['file']:
        raise ValueError('metadata file must be a basename')
    canonical = metadata_path.parent / declared
    path = Path(csv_path) if csv_path else canonical
    if not path.is_file():
        raise ValueError(f'delivered file not found: {path}')
    if path.name != declared.name:
        # Hash is defined over the gzip, not its plain CSV sibling.
        if declared.suffix == '.gz' and path.name == declared.with_suffix('').name and canonical.is_file():
            path = canonical
        else:
            raise ValueError('file does not match metadata; supply the original declared file (including gzip)')
    if path.stat().st_size != m['bytes']:
        raise ValueError('delivered byte size disagrees with metadata')
    header = IDENTITY + [field for b in active for field in (b+'_dn', b, b+'_valid')]
    header += ['SCL','qa_clear'] + expected_indices
    return dict(path=path,metadata=m,grid=grid,fingerprint=fingerprint,active=active,header=header)


def discover(path, metadata=None, resolutions=(10,20)):
    path=Path(path)
    if metadata:
        if not path.is_file():
            raise ValueError('--metadata requires a single input file')
        candidates=[(Path(metadata),path)]
    elif path.is_dir():
        candidates=[(p,None) for p in sorted(path.rglob('samples_*.json'))]
    elif path.is_file():
        base=path.with_suffix('') if path.suffix=='.gz' else path
        candidates=[(base.with_suffix('.json'),path)]
    else:
        raise ValueError('input path does not exist')
    jobs=[];seen=set()
    for meta,data in candidates:
        job=prepare(meta,data)
        if job['metadata']['resolution_m'] not in resolutions:
            continue
        key=job['path'].resolve()
        if key not in seen:
            jobs.append(job);seen.add(key)
    if not jobs:
        raise ValueError('no matching deliveries found')
    return jobs


class HashReader(io.RawIOBase):
    def __init__(self, raw):
        self.raw=raw; self.digest=hashlib.sha256(); self.count=0

    def readable(self):
        return True

    def readinto(self, buffer):
        n=self.raw.readinto(buffer)
        if n:
            self.digest.update(memoryview(buffer)[:n]);self.count+=n
        return n


def parse_row(row, job):
    m=job['metadata'];res=m['resolution_m']
    if None in row or any(v is None for v in row.values()):
        raise ValueError('wrong CSV field count')
    for key in ('observation_id','item_id','time_utc','crs'):
        if row[key]!=m[key]:
            raise ValueError(f'{key} differs from metadata')
    if integer(row['resolution_m'],'resolution_m') != res:
        raise ValueError('resolution differs from metadata')
    r=integer(row['row'],'row');c=integer(row['col'],'col')
    rr=r-m['source_row_offset'];cc=c-m['source_col_offset']
    if not (0<=rr<m['shape'][0] and 0<=cc<m['shape'][1]):
        raise ValueError('pixel outside declared crop')
    expected_x=m['transform'][2]+(cc+.5)*res
    expected_y=m['transform'][5]-(rr+.5)*res
    if abs(finite(row['x'],'x')-expected_x)>.001 or abs(finite(row['y'],'y')-expected_y)>.001:
        raise ValueError('pixel coordinate differs from grid')
    lon=finite(row['longitude'],'longitude');lat=finite(row['latitude'],'latitude')
    if not (-180<=lon<=180 and -90<=lat<=90):
        raise ValueError('invalid WGS84 coordinates')
    values=[];reflectance={};validity={}
    for b in BANDS:
        if b not in job['active']:
            values.extend((None,None,None));continue
        dn=integer(row[b+'_dn'],b+'_dn') if row[b+'_dn']!='' else None
        val=finite(row[b],b) if row[b]!='' else None
        flag=integer(row[b+'_valid'],b+'_valid')
        if flag not in (0,1):
            raise ValueError('validity flag must be 0 or 1')
        cal=m['calibration'][b]
        expected=None if dn is None else dn*cal['scale']+cal['offset']
        valid=dn is not None and dn!=cal['nodata'] and math.isfinite(expected) and 0<=expected<=1.5
        if bool(flag)!=valid or (val is not None)!=valid:
            raise ValueError(f'{b}: inconsistent validity or missing value')
        if valid and abs(val-expected)>1e-6:
            raise ValueError(f'{b}: calibration mismatch')
        values.extend((dn,val,bool(flag)));reflectance[b]=val;validity[b]=valid
    scl=integer(row['SCL'],'SCL');qa=integer(row['qa_clear'],'qa_clear')
    if scl>11 or qa not in (0,1) or bool(qa)!=(scl in m['qa_clear_scl_classes']):
        raise ValueError('invalid SCL or clear flag')
    idx=[]
    for key,(u,v) in INDICES.items():
        val=finite(row[key],key) if row.get(key,'')!='' else None
        available=qa and validity.get(u,False) and validity.get(v,False)
        denominator=(reflectance[u]+reflectance[v]) if available else 0
        # Exact zero is undefined; near-zero suppression is provider-specific.
        if val is not None:
            if not available or denominator==0 or abs(val-(reflectance[u]-reflectance[v])/denominator)>1e-6:
                raise ValueError(f'{key}: formula/quality mismatch')
        idx.append(val)
    return r,c,tuple(values)+(scl,bool(qa),*idx)


def stream(job, batch_size, consume=None):
    """Single pass over delivered bytes: parse, hash and consume bounded batches."""
    m=job['metadata'];counts=Counter();batch=[]
    # One bit per crop cell: <1 MB for the delivered 10 m window. CSV block
    # traversal need not follow global row-major ordering.
    seen=bytearray((m['shape'][0]*m['shape'][1]+7)//8)
    with job['path'].open('rb') as raw:
        hashing=HashReader(raw)
        buffered=io.BufferedReader(hashing)
        content=gzip.GzipFile(fileobj=buffered) if job['path'].suffix=='.gz' else buffered
        with io.TextIOWrapper(content,encoding='utf-8',newline='') as text:
            reader=csv.DictReader(text)
            if reader.fieldnames!=job['header']:
                raise ValueError('CSV header differs from supported schema')
            for line,row in enumerate(reader,2):
                try:
                    r,c,values=parse_row(row,job)
                    offset=(r-m['source_row_offset'])*m['shape'][1]+c-m['source_col_offset']
                    byte,bit=divmod(offset,8)
                    if seen[byte] & (1<<bit):
                        raise ValueError('duplicate pixel')
                    seen[byte] |= 1<<bit
                except (ValueError,KeyError,TypeError) as exc:
                    raise ValueError(f'{job["path"]}:{line}: {exc}') from exc
                counts['rows']+=1;counts['qa_clear_rows']+=int(values[16])
                if counts['rows'] % 500000 == 0:
                    print(f'{job["path"].parent.name}/{job["path"].name}: {counts["rows"]} rows',
                          file=sys.stderr,flush=True)
                for i,key in enumerate(INDICES):
                    counts[key]+=int(values[17+i] is not None)
                batch.append((r,c,values))
                if len(batch)>=batch_size:
                    if consume:consume(batch)
                    batch=[]
            if batch and consume:consume(batch)
        if hashing.digest.hexdigest()!=m['sha256'] or hashing.count!=m['bytes']:
            raise ValueError('delivered SHA-256 or byte count mismatch')
    if counts['rows']!=m['rows'] or counts['qa_clear_rows']!=m['qa_clear_rows']:
        raise ValueError('actual row/quality counts differ from metadata')
    if any(counts[key]!=n for key,n in m['valid_indices'].items()):
        raise ValueError('actual index counts differ from metadata')
    return dict(counts)


def register(conn,job,provider,collection):
    from psycopg.types.json import Jsonb
    m=job['metadata'];g=job['grid']
    platform=conn.execute('SELECT pkid FROM uhai.satellite_platform WHERE code=%s',(m['item_id'][:3],)).fetchone()
    if platform is None:
        raise ValueError('platform catalog entry is missing')
    # Upserts are followed by definition checks; never overwrite source metadata.
    conn.execute('''INSERT INTO uhai.satellite_acquisition
        (fk_satellite_platform,source_collection,product_id,provider_item_id,provider_observation_id,
         observed_at,processing_level,tile_code,relative_orbit,source_metadata)
        VALUES(%s,%s,%s,%s,%s,%s,'L2A',%s,%s,%s)
        ON CONFLICT(source_collection,product_id) DO NOTHING''',
        (platform[0],collection,m['item_id'],m['item_id'],m['observation_id'],stamp(m['time_utc']),
         re.search(r'_T([^_]+)',m['item_id']).group(1),int(re.search(r'_R([0-9]+)',m['item_id']).group(1)),
         Jsonb({'delivered_item_id':m['item_id'],'product_identifier_status':'as_delivered'})))
    acq=conn.execute('''SELECT pkid,fk_satellite_platform,observed_at,provider_item_id,provider_observation_id
        FROM uhai.satellite_acquisition WHERE source_collection=%s AND product_id=%s''',(collection,m['item_id'])).fetchone()
    if tuple(acq[1:])!=(platform[0],stamp(m['time_utc']),m['item_id'],m['observation_id']):
        raise ValueError('existing acquisition conflicts with metadata')
    fp=job['fingerprint']
    conn.execute('''INSERT INTO uhai.satellite_grid
        (code,srid,resolution_x,resolution_y,origin_x,origin_y,rotation_x,rotation_y,definition_sha256)
        VALUES(%s,%s,%s,%s,%s,%s,0,0,%s) ON CONFLICT DO NOTHING''',
        ('S2_'+fp, g['srid'],g['resolution_x'],g['resolution_y'],g['origin_x'],g['origin_y'],fp))
    grid=conn.execute('''SELECT pkid FROM uhai.satellite_grid WHERE srid=%s AND resolution_x=%s
        AND resolution_y=%s AND origin_x=%s AND origin_y=%s AND rotation_x=0 AND rotation_y=0''',
        (g['srid'],g['resolution_x'],g['resolution_y'],g['origin_x'],g['origin_y'])).fetchone()
    if grid is None:raise ValueError('grid registration failed')
    note=('Declared 10-to-20 m nearest sampling requires provider clarification; '
          '2 August delivery comparison did not reproduce it.') if m['resolution_m']==20 else None
    extraction=conn.execute('''INSERT INTO uhai.satellite_extraction
        (fk_satellite_acquisition,fk_satellite_grid,provider,request_sha256,file_sha256,file_name,
         file_bytes,expected_rows,metadata,validation_status,validation_notes,import_status,started_at,importer_version)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'running',clock_timestamp(),%s) RETURNING pkid''',
        (acq[0],grid[0],provider,m['request_sha256'],m['sha256'],m['file'],m['bytes'],m['rows'],Jsonb(m),
         'flagged' if note else 'pending',note,VERSION)).fetchone()[0]
    return extraction,grid[0]


def write_batch(conn,extraction,grid,batch):
    rows=[r for r,c,v in batch];cols=[c for r,c,v in batch]
    conn.execute('''INSERT INTO uhai.satellite_pixel(fk_satellite_grid,row,col)
        SELECT %s,r,c FROM unnest(%s::int4[],%s::int4[]) AS p(r,c)
        WHERE NOT EXISTS (SELECT 1 FROM uhai.satellite_pixel old
            WHERE old.fk_satellite_grid=%s AND old.row=p.r AND old.col=p.c)
        ON CONFLICT(fk_satellite_grid,row,col) DO NOTHING''',(grid,rows,cols,grid))
    ids={(r,c):pk for pk,r,c in conn.execute('''SELECT p.pkid,p.row,p.col FROM
        unnest(%s::int4[],%s::int4[]) AS b(r,c) JOIN uhai.satellite_pixel p
        ON p.fk_satellite_grid=%s AND p.row=b.r AND p.col=b.c''',(rows,cols,grid))}
    if len(ids)!=len(batch):raise ValueError('pixel mapping incomplete')
    fields=['fk_satellite_extraction','fk_satellite_pixel','fk_satellite_grid']
    fields += [f for b in BANDS for f in (b.lower()+'_dn',b.lower(),b.lower()+'_valid')]
    fields += ['scl','qa_clear','ndvi','ndmi','ndbi']
    with conn.cursor().copy('COPY uhai.sentinel2_observation ('+','.join(fields)+') FROM STDIN') as copy:
        for r,c,values in batch:
            copy.write_row((extraction,ids[r,c],grid,*values))


def import_job(conn,job,provider,collection,batch_size):
    """Caller may wrap this in an outer rollback-only test transaction."""
    m=job['metadata']
    with conn.transaction():
        conn.execute('SET LOCAL TIME ZONE \'UTC\'')
        # Serialize imports to avoid deadlocks while creating shared pixel maps.
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('uhai.sentinel2.import',0))")
        existing=conn.execute('''SELECT e.pkid,e.import_status,e.metadata,a.source_collection
            FROM uhai.satellite_extraction e JOIN uhai.satellite_acquisition a
            ON a.pkid=e.fk_satellite_acquisition WHERE e.provider=%s AND e.file_sha256=%s''',
            (provider,m['sha256'])).fetchone()
        if existing:
            if existing[2]!=m or existing[3]!=collection:
                raise ValueError('same file hash has conflicting metadata or source collection')
            if existing[1]!='completed':
                raise ValueError('existing extraction is incomplete; inspect it before retrying')
            # Even skipped input is verified: a modified same-size local file must not pass.
            counts=stream(job,batch_size)
            return dict(status='skipped',extraction_id=existing[0],**counts)
        extraction,grid=register(conn,job,provider,collection)
        counts=stream(job,batch_size,lambda batch:write_batch(conn,extraction,grid,batch))
        actual=conn.execute('SELECT count(*) FROM uhai.sentinel2_observation WHERE fk_satellite_extraction=%s',
                            (extraction,)).fetchone()[0]
        if actual!=m['rows']:raise ValueError('persisted observation count mismatch')
        conn.execute('''UPDATE uhai.satellite_extraction SET import_status='completed',imported_rows=%s,
            completed_at=clock_timestamp() WHERE pkid=%s''',(actual,extraction))
        return dict(status='imported',extraction_id=extraction,**counts)


def load_env(path):
    """Same simple KEY=VALUE convention as the existing CLI; process env wins."""
    if path.exists():
        for line in path.read_text().splitlines():
            line=line.strip()
            if line and not line.startswith('#') and '=' in line:
                k,v=line.split('=',1)
                os.environ.setdefault(k.strip(),v.strip().strip('"\''))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True,type=Path)
    parser.add_argument('--provider',required=True)
    parser.add_argument('--source-collection',help='Stable source namespace; default PROVIDER/SENTINEL2_L2A')
    parser.add_argument('--metadata',type=Path)
    parser.add_argument('--resolution',nargs='+',type=int,choices=(10,20),default=[10,20])
    parser.add_argument('--batch-size',type=int,default=100000)
    parser.add_argument('--check-only',action='store_true',help='Full offline validation; no database access')
    parser.add_argument('--env-file',type=Path,default=ROOT/'.env')
    parser.add_argument('--report',type=Path,help='Write a new JSON report; never overwrite')
    args=parser.parse_args(argv)
    if args.batch_size<1 or args.batch_size>1000000:parser.error('batch-size must be 1..1000000')
    if not args.provider.strip():parser.error('provider cannot be blank')
    if args.report and args.report.exists():parser.error('report already exists')
    results=[];conn=None;exit_code=0
    try:
        jobs=discover(args.input,args.metadata,args.resolution)
        if not args.check_only:
            import psycopg
            load_env(args.env_file)
            conn=psycopg.connect(host=os.getenv('PGHOST','127.0.0.1'),
                port=os.getenv('PGPORT',os.getenv('UHAI_DB_PORT','5432')),
                dbname=os.getenv('PGDATABASE','uhai'),user=os.getenv('PGUSER','uhai'),
                password=os.getenv('PGPASSWORD',os.getenv('UHAI_DB_PASSWORD','uhai_dev_only')),
                connect_timeout=10,autocommit=True)
        for job in jobs:
            print(f'Processing {job["path"]}',file=sys.stderr,flush=True)
            result=(dict(status='checked',**stream(job,args.batch_size)) if args.check_only else
                    import_job(conn,job,args.provider,args.source_collection or args.provider+'/SENTINEL2_L2A',args.batch_size))
            results.append(dict(file=str(job['path']),**result))
            print(json.dumps(results[-1]),flush=True)
    except Exception as exc:
        exit_code=1
        # Never echo connection errors, which may contain credentials/connection info.
        message=str(exc) if isinstance(exc,(ValueError,KeyError,TypeError,OSError)) else type(exc).__name__
        results.append(dict(status='failed',error=message))
        print(json.dumps(results[-1]),file=sys.stderr)
    finally:
        if conn is not None:conn.close()
    if args.report:
        with args.report.open('x',encoding='utf-8') as f:
            json.dump(dict(importer_version=VERSION,check_only=args.check_only,results=results),f,indent=2)
    return exit_code


if __name__=='__main__':
    raise SystemExit(main())
