"""Read-only meteorological alignment to one Landsat scene; no interpolation or model fitting."""
from __future__ import annotations
import argparse
from collections import defaultdict
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import html
import json
import math
import os
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
UTC = timezone.utc


def stamp(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00')) if isinstance(value, str) else value
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError('A timestamp must include an explicit UTC offset')
    return result.astimezone(UTC)


def iso(value):
    return stamp(value).isoformat() if value is not None else None


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def scene_definition(run):
    run = Path(run).resolve()
    report_path = run / 'report.json'
    report = json.loads(report_path.read_text())
    if report.get('status') != 'completed':
        raise ValueError('The Landsat run is not completed')
    mtl = Path(report['config']['assets']['mtl']['path'])
    if digest(mtl) != report['inputs']['mtl']['sha256']:
        raise ValueError('MTL SHA-256 differs from the saved run')
    values = {}
    for line in mtl.read_text().splitlines():
        match = re.match(r'\s*(\w+)\s*=\s*(.*?)\s*$', line)
        if match:
            values.setdefault(match[1], match[2].strip('"'))
    if values['LANDSAT_PRODUCT_ID'] != report['scene_product_id']:
        raise ValueError('MTL product differs from the saved run')
    if values['DATE_ACQUIRED'] != report['config']['scene_date']:
        raise ValueError('MTL date differs from the saved run')
    original = values['DATE_ACQUIRED'] + 'T' + values['SCENE_CENTER_TIME']
    target = stamp(original)
    a,b,c,d,e,f = report['target_grid']['transform'][:6]
    height,width = report['target_grid']['shape']
    crs = report['target_grid']['crs']
    if b or d or a <= 0 or e >= 0 or not re.fullmatch(r'EPSG:\d+', crs):
        raise ValueError('Expected a north-up metric EPSG target grid')
    return {'scene_product_id': report['scene_product_id'], 'target_at': iso(target),
            'target_at_rome': target.astimezone(ZoneInfo('Europe/Rome')).isoformat(),
            'mtl_acquisition_literal': original,
            'time_precision': 'Microseconds; original MTL literal retained (sub-microsecond digits truncated, never rounded to minutes).',
            'spatial_scope': {'kind': 'analysis_grid_rectangle', 'crs': crs,
                              'bounds': [c, f+height*e, c+width*a, f]},
            'report_sha256': digest(report_path), 'mtl_sha256': digest(mtl)}


def capture_snapshot(scene, window_minutes, env_file=None):
    import psycopg
    from psycopg.rows import dict_row
    if env_file:
        from dotenv import load_dotenv
        if not Path(env_file).is_file():
            raise ValueError('Requested environment file does not exist')
        load_dotenv(env_file, override=False)
    # Reuse the application's environment settings, without importing HTTP code.
    sys.path.insert(0, str(ROOT))
    from backend.app.config import Settings
    target = stamp(scene['target_at'])
    start, end = target-timedelta(minutes=window_minutes), target+timedelta(minutes=window_minutes)
    bounds = scene['spatial_scope']['bounds']
    epsg = int(scene['spatial_scope']['crs'].split(':')[1])
    with psycopg.connect(Settings().conninfo, connect_timeout=5,
                         options='-c default_transaction_read_only=on', row_factory=dict_row) as conn:
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        conn.execute("SET LOCAL TIME ZONE 'UTC'")
        conn.execute("SET LOCAL statement_timeout = '60s'")
        database = conn.execute('''SELECT current_setting('transaction_read_only') AS read_only,
            current_setting('transaction_isolation') AS isolation, current_setting('TimeZone') AS timezone,
            current_setting('server_version') AS server_version,
            transaction_timestamp() AS captured_at, pg_current_snapshot()::text AS snapshot''').fetchone()
        stations = conn.execute('''SELECT s.pkid,s.code,s.display_name,s.elevation,
            ST_X(s.geom) AS longitude,ST_Y(s.geom) AS latitude,n.code AS network,p.code AS source
            FROM uhai.meteo_station s JOIN uhai.meteo_network n ON n.pkid=s.fk_meteo_network
            JOIN uhai.meteo_source p ON p.pkid=n.fk_meteo_source
            WHERE ST_Covers(ST_MakeEnvelope(%s,%s,%s,%s,%s),ST_Transform(s.geom,%s))
            ORDER BY p.code,n.code,s.pkid''', (*bounds,epsg,epsg)).fetchall()
        variables = conn.execute('''SELECT pkid,code,unit,is_circular,description
            FROM uhai.meteo_variable ORDER BY pkid''').fetchall()
        contexts = conn.execute('''SELECT pkid,code,processing,period_seconds,level_type,level_height,description
            FROM uhai.meteo_context ORDER BY pkid''').fetchall()
        observations = conn.execute('''SELECT pkid,fk_meteo_station,fk_meteo_variable,fk_meteo_context,
            observed_at,registered_at,value FROM uhai.meteo_observation
            WHERE fk_meteo_station=ANY(%s) AND observed_at >= %s AND observed_at <= %s
            ORDER BY fk_meteo_station,fk_meteo_variable,fk_meteo_context,observed_at,pkid''',
            ([s['pkid'] for s in stations], start, end)).fetchall()
        for row in observations:
            row['observed_at'],row['registered_at'] = iso(row['observed_at']),iso(row['registered_at'])
            if not math.isfinite(row['value']):
                raise ValueError('Non-finite operational observation')
        database['captured_at'] = iso(database['captured_at'])
        database['driver_version'] = psycopg.__version__
    return {'schema_version': 1, 'scene': scene, 'window_start': iso(start), 'window_end': iso(end),
            'window_boundary': 'inclusive on both ends', 'database': database,
            'stations': stations, 'variables': variables, 'contexts': contexts, 'observations': observations}


def choose(observations, target, policy, tolerance):
    candidates = []
    for row in observations:
        offset = (stamp(row['observed_at'])-target).total_seconds()
        allowed = (offset == 0 if policy == 'exact' else
                   -tolerance <= offset <= 0 if policy == 'backward' else abs(offset) <= tolerance)
        if allowed:
            candidates.append((abs(offset), offset > 0, row['pkid'], row))
    return min(candidates, key=lambda item:item[:3])[3] if candidates else None


def align(snapshot, tolerances=(120,300,900), primary_tolerance=300):
    target = stamp(snapshot['scene']['target_at'])
    tolerances = tuple(sorted(set(tolerances)))
    if any(t <= 0 for t in tolerances) or primary_tolerance not in tolerances:
        raise ValueError('Positive tolerances required; the primary tolerance must be listed')
    if min((target-stamp(snapshot['window_start'])).total_seconds(),
           (stamp(snapshot['window_end'])-target).total_seconds()) < max(tolerances):
        raise ValueError('Snapshot window is smaller than the matching tolerance')
    grouped = defaultdict(list)
    identity = set()
    contexts = {c['pkid']:c for c in snapshot['contexts']}
    for row in snapshot['observations']:
        key = (row['fk_meteo_station'],row['fk_meteo_variable'],row['observed_at'])
        if key in identity:
            raise ValueError('Duplicate station/variable/instant in snapshot')
        identity.add(key)
        if not stamp(snapshot['window_start']) <= stamp(row['observed_at']) <= stamp(snapshot['window_end']):
            raise ValueError('Observation outside the declared snapshot window')
        grouped[(row['fk_meteo_station'],row['fk_meteo_variable'])].append(row)
    scenarios = [('exact',0)] + [(p,t) for p in ['backward','nearest'] for t in tolerances]
    matches, coverage = [], []
    for station in snapshot['stations']:
        for variable in snapshot['variables']:
            rows = grouped[(station['pkid'],variable['pkid'])]
            context_ids = sorted({r['fk_meteo_context'] for r in rows}) or [None]
            base = {'scene_product_id':snapshot['scene']['scene_product_id'], 'target_at':iso(target),
                'fk_meteo_station':station['pkid'],'station_code':station['code'],
                'display_name':station['display_name'],'source':station['source'],'network':station['network'],
                'longitude':station['longitude'],'latitude':station['latitude'],'elevation':station['elevation'],
                'fk_meteo_variable':variable['pkid'],'variable_code':variable['code'],'unit':variable['unit']}
            for cid in context_ids:
                ctx = contexts[cid] if cid is not None else {}
                series = [r for r in rows if r['fk_meteo_context']==cid]
                times = sorted(stamp(r['observed_at']) for r in series)
                gaps = [(b-a).total_seconds() for a,b in zip(times,times[1:])]
                definition = {**base,'fk_meteo_context':cid,'context_code':ctx.get('code'),
                    'processing':ctx.get('processing'),'period_seconds':ctx.get('period_seconds'),
                    'level_type':ctx.get('level_type'),'level_height':ctx.get('level_height'),
                    'context_conflict':len(context_ids)>1}
                coverage.append({**definition,'window_observations':len(series),
                    'first_at':iso(times[0]) if times else None,'last_at':iso(times[-1]) if times else None,
                    'maximum_observed_gap':max(gaps) if gaps else None})
                for policy,tolerance in scenarios:
                    picked = choose(series,target,policy,tolerance)
                    at = stamp(picked['observed_at']) if picked else None
                    offset = (at-target).total_seconds() if at else None
                    period = ctx.get('period_seconds')
                    start = at-timedelta(seconds=period) if at and period else None
                    matches.append({**definition,'policy':policy,'tolerance':tolerance,'matched':picked is not None,
                        'status':'matched' if picked else 'no_observation_within_tolerance' if series else 'no_observations_in_window',
                        'fk_meteo_observation':picked['pkid'] if picked else None,
                        'observed_at':iso(at),'registered_at':picked['registered_at'] if picked else None,
                        'value':picked['value'] if picked else None,'time_offset':offset,
                        'absolute_offset':abs(offset) if offset is not None else None,
                        'uses_future':offset>0 if offset is not None else None,
                        'instant_context':ctx.get('processing')=='instant',
                        'instant_eligible':bool(picked and ctx.get('processing')=='instant' and len(context_ids)==1),
                        'interval_start':iso(start), 'interval_end':iso(at) if start else None,
                        'interval_contains_overpass':start<target<=at if start else None,
                        'quality_status':'not supplied in operational observation schema'})
    summaries = []
    for source,network in sorted({(s['source'],s['network']) for s in snapshot['stations']}):
        station_ids = {s['pkid'] for s in snapshot['stations'] if (s['source'],s['network'])==(source,network)}
        for variable in snapshot['variables']:
            subset = [m for m in matches if m['fk_meteo_station'] in station_ids and m['fk_meteo_variable']==variable['pkid']]
            for policy,tolerance in scenarios:
                selected = [m for m in subset if m['policy']==policy and m['tolerance']==tolerance and m['instant_eligible']]
                ids = {m['fk_meteo_station'] for m in selected}
                summaries.append({'source':source,'network':network,'variable_code':variable['code'],'unit':variable['unit'],
                    'policy':policy,'tolerance':tolerance,'stations_in_scope':len(station_ids),
                    'matched_instant_stations':len(ids),'unmatched_stations':len(station_ids-ids),
                    'stations_using_future':len({m['fk_meteo_station'] for m in selected if m['uses_future']}),
                    'maximum_absolute_offset':max((m['absolute_offset'] for m in selected),default=None),
                    'context_codes':';'.join(sorted({m['context_code'] for m in selected}))})
    primary = [m for m in matches if m['policy']=='backward' and m['tolerance']==primary_tolerance and m['instant_eligible']]
    return {'matches':matches,'coverage':coverage,'summary':summaries,'primary':primary}


def write_csv(path, rows):
    if not rows:
        path.write_text('')
        return
    with path.open('w',newline='',encoding='utf-8') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader();writer.writerows(rows)


def export(snapshot, output, tolerances=(120,300,900), primary_tolerance=300):
    result = align(snapshot,tolerances,primary_tolerance)
    output=Path(output).resolve()
    output.mkdir(parents=True,exist_ok=False)
    (output/'input_snapshot.json').write_text(json.dumps(snapshot,indent=2,ensure_ascii=False,allow_nan=False)+'\n')
    for filename,key in [('matches.csv','matches'),('coverage.csv','coverage'),('summary.csv','summary'),('primary_backward.csv','primary')]:
        write_csv(output/filename,result[key])
    missing_variables = [v['code'] for v in snapshot['variables'] if not any(
        r['fk_meteo_variable']==v['pkid'] for r in snapshot['observations'])]
    report={'status':'completed','created_at':datetime.now(UTC).isoformat(),'scene':snapshot['scene'],
        'database':snapshot['database'],'window_start':snapshot['window_start'],'window_end':snapshot['window_end'],
        'stations_in_scope':len(snapshot['stations']),'snapshot_observations':len(snapshot['observations']),
        'variables_without_observations_in_window':missing_variables,
        'tolerances':list(tolerances),'primary_policy':'backward','primary_tolerance':primary_tolerance,
        'primary_matches':len(result['primary']),
        'source_snapshot_sha256':fingerprint(snapshot),'script_sha256':digest(__file__),
        'time_offset_unit':'seconds; observed_at minus overpass; positive means after the satellite',
        'maximum_observed_gap_unit':'seconds; descriptive within the extraction window, not a nominal cadence',
        'summary':result['summary'],
        'limitations':['Landsat scene-centre time is used, not a pixel-specific acquisition instant.',
            'Current station coordinates and metadata are used; historical positions are not available in this schema.',
            'Temporal matching does not establish measurement quality, representativeness, or air-temperature/LST equivalence.',
            'No interpolation, forward fill, station pooling, unit conversion, or database changes performed.',
            'Nearest matching can use future measurements and is retrospective; backward is the primary non-future policy.',
            'Non-instant contexts and context conflicts are retained for inspection but excluded from primary eligibility.',
            'Missing series describe this scope and extraction window, not the entire archive.']}
    rows=[s for s in result['summary'] if s['variable_code'] in ['AIR_TEMP','REL_HUMIDITY'] and s['tolerance']==primary_tolerance]
    body=''.join('<tr>'+''.join('<td>'+html.escape(str(r[k]))+'</td>' for k in
        ['source','network','variable_code','policy','matched_instant_stations','stations_in_scope','stations_using_future','maximum_absolute_offset','context_codes'])+'</tr>' for r in rows)
    page='''<!doctype html><html lang="it"><meta charset="utf-8"><title>Allineamento meteo–Landsat</title>
<style>body{font:16px system-ui;max-width:1200px;margin:40px auto;padding:0 20px;color:#172033}table{border-collapse:collapse;width:100%;font-size:14px}th,td{padding:9px;border-bottom:1px solid #ddd;text-align:left}th{background:#edf2f7}code{background:#edf2f7}li{margin:8px 0}</style>
<h1>Allineamento temporale meteo–Landsat</h1>'''
    page+=f'<p>Scena: <code>{html.escape(snapshot["scene"]["scene_product_id"])}</code></p>'
    page+=f'<p>Passaggio UTC: {snapshot["scene"]["target_at"]}; Europe/Rome: {snapshot["scene"]["target_at_rome"]}.</p>'
    page+=f'<p>{len(snapshot["stations"])} stazioni nel rettangolo di analisi del raster. Tolleranza della tabella: {primary_tolerance} secondi. Nessuna interpolazione.</p>'
    page+='<p><b>Backward</b>: ultima osservazione non successiva al satellite. <b>Nearest</b>: osservazione più vicina anche successiva, per diagnosi retrospettiva. Conteggi distinti per variabile; nessuna media tra stazioni o livelli.</p>'
    page+='<table><tr>'+''.join('<th>'+h+'</th>' for h in ['Fonte','Rete','Variabile','Metodo','Stazioni abbinate','Stazioni nell’area','Con misure successive','Scarto massimo (s)','Contesto'])+'</tr>'+body+'</table>'
    page+='<h2>Dati mancanti e limiti</h2><p>Variabili senza osservazioni nella finestra: '+html.escape(', '.join(missing_variables))+'</p><p>Le quantità meteorologiche descrivono l’aria; non sono la verità di riferimento della LST satellitare. Mancano flag di qualità e, per alcune stazioni, quota o altezza di misura.</p>'
    page+='<p>Le tabelle CSV conservano timestamp, scarti con segno, metadati di contesto e valori mancanti. Il JSON di snapshot permette di ripetere l’abbinamento senza accedere al database.</p></html>'
    (output/'index.html').write_text(page)
    report['outputs_sha256'] = {p.name:digest(p) for p in output.iterdir() if p.is_file()}
    (output/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False)+'\n')
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    inputs=parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument('--run',type=Path)
    inputs.add_argument('--snapshot',type=Path)
    parser.add_argument('--env-file',type=Path)
    parser.add_argument('--window-minutes',type=int,default=60)
    parser.add_argument('--tolerances',type=int,nargs='+',default=[120,300,900])
    parser.add_argument('--primary-tolerance',type=int,default=300)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists():
        parser.error('Output must be a new directory')
    try:
        if args.window_minutes <= 0:
            raise ValueError('Extraction window must be positive')
        snapshot=json.loads(args.snapshot.read_text()) if args.snapshot else capture_snapshot(
            scene_definition(args.run),args.window_minutes,args.env_file)
        report=export(snapshot,args.output,args.tolerances,args.primary_tolerance)
    except Exception as exc:
        # Database exceptions may disclose connection details. Never echo a DSN or credentials.
        detail=str(exc) if isinstance(exc,(ValueError,FileNotFoundError,FileExistsError)) else type(exc).__name__
        print(json.dumps({'status':'blocked','error':detail}),file=sys.stderr)
        return 2
    print(json.dumps({k:report[k] for k in ['status','stations_in_scope','snapshot_observations',
        'primary_matches','variables_without_observations_in_window']},indent=2))
    return 0


if __name__=='__main__':
    sys.exit(main())
